import hashlib
import io
import json
from contextlib import contextmanager
from datetime import timedelta

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from apps.api.main import create_app
from bot.core.buffer_worker import tick_buffer
from bot.core.db import connect
from bot.core.owner import set_password
from bot.providers.connection import BufferConfig
from bot.providers.errors import ProviderError
from bot.providers.linkedin import LinkedInAdapter, LinkedInConfig, callback

P = "/api/v1"
PAGE = "urn:li:organization:42"
PERSON = "urn:li:person:one"
UPLOAD = "https://www.linkedin.com/dms-uploads/test/"
MEDIA = "urn:li:image:example"


def test_exact_callback_and_wrong_member():
    redirect = "https://127.0.0.1:9832/linkedin/callback"
    params = "?code=example&state=test"
    assert callback(redirect + params, redirect, "test") == "example"
    for invalid in [
        redirect + "/other" + params,
        redirect + params + "&state=test",
        redirect + "?state=wrong&code=example",
        redirect + params + "#bad",
    ]:
        with pytest.raises(ProviderError, match="invalid_callback"):
            callback(invalid, redirect, "test")
    c = LinkedInConfig(PERSON, "Member", "app")

    def transport(req):
        if req.url.path.endswith("introspectToken"):
            return httpx.Response(
                200, json={"active": True, "client_id": "app", "scope": ",".join(c.scopes)}
            )
        return httpx.Response(200, json={"sub": "someone-else"})

    with httpx.Client(transport=httpx.MockTransport(transport)) as http:
        adapter = LinkedInAdapter(c, http, "mock", "mock")
        with pytest.raises(ProviderError, match="approval_changed"):
            adapter.discover()
        with pytest.raises(ProviderError, match="invalid_upload_location"):
            adapter.put("https://example.org/dms-uploads/test", b"data")
        with pytest.raises(ProviderError, match="lookup_unsupported"):
            adapter.lookup("urn:li:share:1", PERSON)


def test_multipart_video_uses_exact_ranges(tmp_path):
    c = LinkedInConfig(PAGE, "Example Page")
    path = tmp_path / "render"
    path.write_bytes(b"abcdef")
    parts = []

    def transport(req):
        if req.method == "PUT":
            assert "authorization" not in req.headers
            parts.append(req.content)
            return httpx.Response(200, headers={"ETag": f'"part{len(parts)}"'})
        assert req.headers["LinkedIn-Version"] == "202611"
        body = json.loads(req.content)
        if req.url.params["action"] == "initializeUpload":
            assert body["initializeUploadRequest"]["owner"] == PAGE
            return httpx.Response(
                200,
                json={
                    "value": {
                        "video": "urn:li:video:one",
                        "uploadToken": "",
                        "uploadInstructions": [
                            {"firstByte": 0, "lastByte": 3, "uploadUrl": UPLOAD + "first"},
                            {"firstByte": 4, "lastByte": 5, "uploadUrl": UPLOAD + "second"},
                        ],
                    }
                },
            )
        assert body["finalizeUploadRequest"] == {
            "video": "urn:li:video:one",
            "uploadToken": "",
            "uploadedPartIds": ["part1", "part2"],
        }
        return httpx.Response(200)

    with httpx.Client(transport=httpx.MockTransport(transport)) as http:
        adapter = LinkedInAdapter(c, http, "mock", "mock")
        asset = adapter.upload(
            path,
            {
                "bytes": 6,
                "mime": "video/mp4",
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            },
            lambda: None,
        )
        assert asset == "urn:li:video:one" and parts == [b"abcd", b"ef"]


@pytest.mark.parametrize("scenario", ["denied", "revoked", "published", "lost"])
def test_page_delivery(tmp_path, moment, monkeypatch, scenario):
    author = LinkedInConfig(PAGE, "Example Page", "app", read=True)
    config = BufferConfig("", "", (), author)
    submissions = []
    uploads = []
    denied = scenario == "denied"

    def transport(req):
        url = req.url.path
        if url.endswith("introspectToken"):
            return httpx.Response(
                200, json={"active": True, "client_id": "app", "scope": ",".join(author.scopes)}
            )
        if url.endswith("userinfo"):
            return httpx.Response(200, json={"sub": "one"})
        if "organizationAuthorizations" in url:
            assert "ORGANIC_SHARE_CREATE" in url and PAGE in url
            if denied:
                return httpx.Response(403)
            return httpx.Response(
                200,
                json={
                    "organization": PAGE,
                    "impersonator": PERSON,
                    "status": {"com.linkedin.organization.Approved": {}},
                },
            )
        if url == "/rest/images":
            assert json.loads(req.content)["initializeUploadRequest"]["owner"] == PAGE
            return httpx.Response(
                200, json={"value": {"image": MEDIA, "uploadUrl": UPLOAD + "image"}}
            )
        if req.method == "PUT":
            uploads.append(req.content)
            return httpx.Response(201)
        if url.startswith("/rest/images/"):
            return httpx.Response(200, json={"id": MEDIA, "owner": PAGE, "status": "AVAILABLE"})
        if req.method == "POST" and url == "/rest/posts":
            submissions.append(json.loads(req.content))
            if scenario == "lost":
                raise httpx.ReadTimeout("simulated")
            return httpx.Response(201, headers={"x-restli-id": "urn:li:share:123"})
        assert url == "/rest/posts/urn:li:share:123"
        return httpx.Response(
            200, json={"id": "urn:li:share:123", "author": PAGE, "lifecycleState": "PUBLISHED"}
        )

    @contextmanager
    def mocked(self):
        with httpx.Client(transport=httpx.MockTransport(transport)) as http:
            yield LinkedInAdapter(self, http, "mock", "mock")

    monkeypatch.setattr(LinkedInConfig, "adapter", mocked)

    def clock():
        return moment[0]

    with TestClient(create_app(tmp_path, clock, config), base_url="http://localhost") as client:
        with connect(tmp_path, write=True) as db:
            set_password(db, "local-fixture-password")
        client.headers["origin"] = "http://localhost"
        client.headers["x-csrf-token"] = client.post(
            P + "/session/login", json={"password": "local-fixture-password"}
        ).json()["csrf"]
        (account,) = client.post(P + "/accounts/refresh", json={"account_ids": []}).json()
        ids = [account["id"]]
        stream = io.BytesIO()
        Image.new("RGB", (80, 120)).save(stream, "PNG")
        asset = client.post(
            P + "/assets", files={"file": ("demo.png", stream.getvalue(), "image/png")}
        ).json()
        draft = client.post(
            P + "/drafts", json={"asset_id": asset["id"], "account_ids": ids, "brief": "Demo"}
        ).json()
        path = P + "/drafts/" + draft["id"]
        client.post(path + "/prepare", json={"version": 1, "account_ids": ids})
        approved = client.post(
            path + "/approve",
            json={
                "version": 2,
                "account_ids": ids,
                "scheduled_at": None,
                "allow_manual_export": ids if denied else [],
            },
            headers={"Idempotency-Key": "demo"},
        ).json()
        denied = denied or scenario == "revoked"
        client.post(P + "/settings/pause", json={"paused": False})
        tick_buffer(tmp_path, config, clock)
        result = P + "/revisions/" + approved["revision_id"]
        if denied:
            assert not submissions and not uploads
            assert client.get(result).json()["state"] == "needs_action"
            delivery = P + "/deliveries/" + approved["delivery_ids"][0]
            if scenario == "revoked":
                assert client.post(delivery + "/manual").is_success
            assert client.get(delivery + "/export").status_code == 200
            return
        assert client.get(result).json()["state"] == (
            "uncertain" if scenario == "lost" else "submitted"
        )
        moment[0] += timedelta(minutes=2)
        tick_buffer(tmp_path, config, clock)
        assert len(submissions) == len(uploads) == 1
        assert (
            submissions[0]["author"] == PAGE and submissions[0]["content"]["media"]["id"] == MEDIA
        )
        assert client.get(result).json()["state"] == (
            "uncertain" if scenario == "lost" else "published"
        )
