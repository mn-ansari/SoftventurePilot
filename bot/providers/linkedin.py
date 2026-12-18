"""Direct, explicitly selected LinkedIn author. No default or fallback author."""

import argparse
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from getpass import getpass
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, urlencode, urlsplit
from uuid import NAMESPACE_URL, uuid5

import httpx
import keyring
from dotenv import load_dotenv
from keyring.errors import KeyringError, PasswordDeleteError

from bot.core.db import ROOT
from bot.providers.errors import ProviderError, retry_after

AUTH = "https://www.linkedin.com/oauth/v2/"
API = "https://api.linkedin.com/"
SERVICE = "softventures-linkedin"
POST = r"urn:li:(?:share|ugcPost):[0-9]+"


@dataclass(frozen=True)
class LinkedInConfig:
    urn: str
    name: str
    client_id: str = ""
    reference: str = ""
    redirect: str = ""
    version: str = "202611"
    read: bool = False

    @classmethod
    def configured(cls) -> "LinkedInConfig | None":
        urn = os.getenv("LINKEDIN_AUTHOR_URN", "").strip()
        if not urn:
            return None
        value = cls(
            urn,
            os.getenv("LINKEDIN_AUTHOR_NAME", "").strip(),
            os.getenv("LINKEDIN_CLIENT_ID", ""),
            os.getenv("LINKEDIN_SECRET_REF", ""),
            os.getenv("LINKEDIN_REDIRECT_URI", ""),
            os.getenv("LINKEDIN_VERSION", "202611"),
            os.getenv("LINKEDIN_READ_POSTS", "false").lower() == "true",
        )
        if (
            not value.name
            or not re.fullmatch(r"urn:li:(organization:[0-9]+|person:[a-zA-Z0-9_-]+)", urn)
            or not re.fullmatch(r"20\d{4}", value.version)
        ):
            raise RuntimeError(
                "Select one valid LinkedIn author URN, display name and API version."
            )
        return value

    @property
    def page(self) -> bool:
        return self.urn.startswith("urn:li:organization:")

    @property
    def scopes(self) -> list[str]:
        scopes = ["openid", "profile"]
        scopes += (
            ["w_organization_social", "rw_organization_admin"] if self.page else ["w_member_social"]
        )
        if self.read:
            scopes.append("r_organization_social" if self.page else "r_member_social")
        return scopes

    @property
    def token_ref(self) -> str:
        return f"{self.client_id}/{self.urn}"

    @contextmanager
    def adapter(self) -> Iterator["LinkedInAdapter"]:
        try:
            secret = keyring.get_password(SERVICE, self.reference) if self.reference else None
            token = (
                keyring.get_password(SERVICE + "-grant", self.token_ref) if self.client_id else None
            )
        except KeyringError:
            raise ProviderError("missing_keyring_entry") from None
        if not token or not secret:
            raise ProviderError("missing_keyring_entry")
        with httpx.Client(timeout=45, trust_env=False, follow_redirects=False) as client:
            yield LinkedInAdapter(self, client, token, secret)


def request(client: httpx.Client, method: str, url: str, **kwargs: Any) -> httpx.Response:
    try:
        result = client.request(method, url, follow_redirects=False, **kwargs)
    except (httpx.HTTPError, httpx.InvalidURL, ValueError):
        raise ProviderError("connection_interrupted") from None
    if result.status_code == 429:
        raise ProviderError("quota_wait", retry_after(result))
    if result.status_code in (401, 403):
        raise ProviderError("permission_denied")
    if result.status_code in (400, 422):
        raise ProviderError("safe_rejection")
    if not result.is_success:
        raise ProviderError(
            "provider_unavailable" if result.status_code >= 500 else "unexpected_response"
        )
    return result


def payload(response: httpx.Response) -> dict[str, Any]:
    try:
        data = response.json()
        if isinstance(data, dict):
            return data
    except ValueError:
        pass
    raise ProviderError("unexpected_response")


class LinkedInAdapter:
    def __init__(self, config: LinkedInConfig, client: httpx.Client, token: str, secret: str):
        self.config = config
        self.client = client
        self.token = token
        self.secret = secret
        self.auth = {"Authorization": f"Bearer {token}"}

    def rest(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        headers = {
            **self.auth,
            "LinkedIn-Version": self.config.version,
            "X-Restli-Protocol-Version": "2.0.0",
        }
        return request(self.client, method, API + "rest/" + path, headers=headers, **kwargs)

    def discover(self) -> None:
        c = self.config
        grant = payload(
            request(
                self.client,
                "POST",
                AUTH + "introspectToken",
                data={"token": self.token, "client_id": c.client_id, "client_secret": self.secret},
            )
        )
        scopes = set(re.split(r"[,\s]+", str(grant.get("scope", ""))))
        if (
            grant.get("active") is not True
            or grant.get("client_id") != c.client_id
            or not set(c.scopes) <= scopes
        ):
            raise ProviderError("permission_denied")
        user = payload(request(self.client, "GET", API + "v2/userinfo", headers=self.auth))
        sub = user.get("sub")
        if not isinstance(sub, str) or not re.fullmatch(r"[\w-]+", sub):
            raise ProviderError("permission_denied")
        person = "urn:li:person:" + sub
        if not c.page:
            if person != c.urn:
                raise ProviderError("approval_changed")
            return
        access = payload(
            self.rest(
                "GET",
                f"organizationAuthorizations/(impersonator:{quote(person, safe='')},"
                f"organization:{quote(c.urn, safe='')},action:(organizationContentAuthorizationAction:(actionType:ORGANIC_SHARE_CREATE)))",
            )
        )
        if (
            access.get("organization") != c.urn
            or access.get("impersonator") != person
            or access.get("status") != {"com.linkedin.organization.Approved": {}}
        ):
            raise ProviderError("permission_denied")

    def put(self, url: str, chunk: bytes) -> httpx.Response:
        parsed = urlsplit(url)
        if (
            parsed.scheme != "https"
            or parsed.netloc != "www.linkedin.com"
            or not parsed.path.startswith(("/dms-uploads/", "/dms-mpf-uploads/"))
            or parsed.fragment
        ):
            raise ProviderError("invalid_upload_location")
        return request(
            self.client,
            "PUT",
            url,
            headers={"Content-Type": "application/octet-stream"},
            content=chunk,
        )

    def upload(self, path: Path, media: dict[str, Any], active: Callable[[], None]) -> str:
        video = media["mime"] == "video/mp4"
        kind = "video" if video else "image"
        params: dict[str, Any] = {"owner": self.config.urn}
        size = media["bytes"]
        if video:
            params.update(fileSizeBytes=size, uploadCaptions=False, uploadThumbnail=False)
        with path.open("rb") as stream:
            if (
                hashlib.file_digest(stream, "sha256").hexdigest() != media["sha256"]
                or path.stat().st_size != size
            ):
                raise ProviderError("approval_changed")
            stream.seek(0)
            active()
            value = payload(
                self.rest(
                    "POST",
                    kind + "s?action=initializeUpload",
                    json={"initializeUploadRequest": params},
                )
            ).get("value")
            if not isinstance(value, dict) or not re.fullmatch(
                "urn:li:" + kind + r":[\w-]+", str(value.get(kind))
            ):
                raise ProviderError("unexpected_response")
            urn = str(value[kind])
            try:
                if not video:
                    active()
                    self.put(value["uploadUrl"], stream.read())
                    return urn
                parts = []
                for part in value["uploadInstructions"]:
                    active()
                    first, last = part["firstByte"], part["lastByte"]
                    if first != stream.tell() or not first <= last or first >= size:
                        raise ProviderError("check_upload")
                    chunk = stream.read(min(last + 1, size) - first)
                    etag = self.put(part["uploadUrl"], chunk).headers.get("etag", "").strip('"')
                    if not etag:
                        raise ProviderError("check_upload")
                    parts.append(etag)
                if not parts or stream.tell() != size:
                    raise ProviderError("check_upload")
                active()
                self.rest(
                    "POST",
                    "videos?action=finalizeUpload",
                    json={
                        "finalizeUploadRequest": {
                            "video": urn,
                            "uploadToken": value["uploadToken"],
                            "uploadedPartIds": parts,
                        }
                    },
                )
                return urn
            except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
                raise ProviderError("unexpected_response") from None

    def ready(self, urn: str) -> None:
        kind = "videos" if urn.startswith("urn:li:video:") else "images"
        data = payload(self.rest("GET", kind + "/" + quote(urn, safe="")))
        if data.get("id") != urn or data.get("owner") != self.config.urn:
            raise ProviderError("approval_changed")
        if data.get("status") in {"PROCESSING", "WAITING_UPLOAD"}:
            raise ProviderError("media_processing")
        if data.get("status") != "AVAILABLE":
            raise ProviderError("asset_unavailable")

    def submit(self, target: dict[str, Any], asset: str | None) -> str:
        if (
            target["identity"]["external_id"] != self.config.urn
            or target["route"] != "automatic"
            or bool(target["media"]) != bool(asset)
        ):
            raise ProviderError("approval_changed")
        body: dict[str, Any] = {
            "author": self.config.urn,
            # The Posts API interprets reserved little-text characters as markup.
            "commentary": "".join(
                ("\\" if char in r"|{}@[]()<>#\*_~" else "") + char for char in target["caption"]
            ),
            "visibility": "PUBLIC",
            "distribution": {
                "feedDistribution": "MAIN_FEED",
                "targetEntities": [],
                "thirdPartyDistributionChannels": [],
            },
            "lifecycleState": "PUBLISHED",
            "isReshareDisabledByAuthor": False,
        }
        if asset:
            body["content"] = {"media": {"id": asset}}
        response = self.rest("POST", "posts", json=body)
        remote = response.headers.get("x-restli-id", "")
        if response.status_code != 201 or not re.fullmatch(POST, remote):
            raise ProviderError("check_publication")
        return remote

    def lookup(self, remote: str, author: str) -> str:
        if author != self.config.urn or not re.fullmatch(POST, remote):
            raise ProviderError("check_publication")
        if not self.config.read:
            raise ProviderError("lookup_unsupported")
        data = payload(self.rest("GET", "posts/" + quote(remote, safe="")))
        if data.get("id") != remote or data.get("author") != author:
            raise ProviderError("check_publication")
        return "published" if data.get("lifecycleState") == "PUBLISHED" else "submitted"


def sync_author(
    db: sqlite3.Connection, c: LinkedInConfig | None, at: str, error: str | None = None
) -> None:
    for row in db.execute("SELECT * FROM accounts WHERE provider='linkedin'").fetchall():
        if not c or row["external_id"] != c.urn:
            cap = json.loads(row["capabilities_json"])
            cap.update(route="blocked", reason="This author is no longer selected.")
            db.execute(
                "UPDATE accounts SET capabilities_json=?,checked_at=? WHERE id=?",
                (json.dumps(cap), at, row["id"]),
            )
    if not c:
        return
    cap = {
        "caption_limit": 3000,
        "route": "manual" if error else "automatic",
        "reason": f"Verify LinkedIn access ({error}). Export for this author only."
        if error
        else "Public post."
        + ("" if c.read else " Check publication manually. Post lookup is unavailable."),
        "read": c.read,
    }
    db.execute(
        "INSERT INTO accounts VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(provider,external_id) DO UPDATE SET "
        "display_name=excluded.display_name,secret_ref=excluded.secret_ref,capabilities_json=excluded.capabilities_json,checked_at=excluded.checked_at",
        (
            str(uuid5(NAMESPACE_URL, c.urn)),
            "linkedin",
            "LinkedIn",
            c.urn,
            "organization" if c.page else "person",
            c.name,
            c.reference,
            json.dumps(cap),
            at,
        ),
    )


def callback(url: str, redirect: str, state: str) -> str:
    parsed = urlsplit(url)
    fields = parse_qs(parsed.query, keep_blank_values=True)
    if (
        parsed.fragment
        or parsed._replace(query="", fragment="").geturl() != redirect
        or "error" in fields
        or len(fields.get("state", [])) != 1
        or not hmac.compare_digest(fields["state"][0].encode(), state.encode())
        or len(fields.get("code", [])) != 1
        or not fields["code"][0]
    ):
        raise ProviderError("invalid_callback")
    return fields["code"][0]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["store-secret", "authorize", "disconnect"])
    action = parser.parse_args().action
    load_dotenv(ROOT / ".env")
    c = LinkedInConfig.configured()
    if not c or not c.reference or not c.client_id:
        parser.exit(1, "Configure the LinkedIn app and exact author first.\n")
    try:
        if action == "disconnect":
            try:
                keyring.delete_password(SERVICE + "-grant", c.token_ref)
            except PasswordDeleteError:
                pass
            print("Local grant removed. Also revoke the app in LinkedIn settings.")
            return
        if action == "store-secret":
            secret = getpass("LinkedIn client secret: ").strip()
            if not secret:
                parser.exit(1, "A secret is required.\n")
            keyring.set_password(SERVICE, c.reference, secret)
            return
        secret = keyring.get_password(SERVICE, c.reference) or ""
        if not secret or not re.fullmatch(
            r"https://127\.0\.0\.1:\d{4,5}/linkedin/callback", c.redirect
        ):
            parser.exit(1, "Store the secret and register an exact HTTPS loopback redirect.\n")
        state = secrets.token_urlsafe(32)
        start = time.monotonic()
        print("Open in your browser for", c.name, c.urn)
        print(
            AUTH
            + "authorization?"
            + urlencode(
                {
                    "response_type": "code",
                    "client_id": c.client_id,
                    "redirect_uri": c.redirect,
                    "state": state,
                    "scope": " ".join(c.scopes),
                }
            )
        )
        code = callback(
            getpass("Paste the full loopback redirect URL (hidden): ").strip(), c.redirect, state
        )
        if time.monotonic() - start > 600:
            raise ProviderError("expired_state")
        with httpx.Client(timeout=30, trust_env=False) as client:
            token = payload(
                request(
                    client,
                    "POST",
                    AUTH + "accessToken",
                    data={
                        "grant_type": "authorization_code",
                        "code": code,
                        "client_id": c.client_id,
                        "client_secret": secret,
                        "redirect_uri": c.redirect,
                    },
                )
            ).get("access_token")
            if not isinstance(token, str) or not token:
                raise ProviderError("permission_denied")
            LinkedInAdapter(c, client, token, secret).discover()
            keyring.set_password(SERVICE + "-grant", c.token_ref, token)
        print("Verified grant for", c.urn)
    except (KeyringError, ProviderError, ValueError) as exc:
        parser.exit(
            1,
            "Connection stopped. "
            + (exc.code if isinstance(exc, ProviderError) else "Check the keyring and redirect.")
            + "\n",
        )


if __name__ == "__main__":
    main()
