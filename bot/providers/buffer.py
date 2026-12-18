"""Buffer GraphQL and tus contracts. All callers supply the selected organization."""

import base64
import hashlib
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx
from pydantic import BaseModel, Field, ValidationError

from bot.providers.errors import ProviderError as BufferError
from bot.providers.errors import retry_after

GRAPH = "https://api.buffer.com"
UPLOAD = "https://uploads.buffer.com/uploads"
CHANNELS = """query Channels($input: ChannelsInput!) { channels(input: $input) {
 id organizationId serviceId service type displayName name isLocked isDisconnected isQueuePaused
 allowedActions hasActiveMemberDevice metadata { ... on InstagramMetadata { defaultToReminders }
 ... on TiktokMetadata { defaultToReminders } } } }"""
CREATE = """mutation Submit($input: CreatePostInput!) { createPost(input: $input) { __typename
 ... on PostActionSuccess { post { id channelId } } ... on MutationError { message } } }"""
LOOKUP = """query Lookup($input: PostInput!) { post(input: $input) {
 id channelId status schedulingType externalLink } }"""
LIMITS = {"facebook": 5000, "instagram": 2196, "tiktok": 2200, "linkedin": 3000}


def media_issue(platform: str, media: dict[str, Any]) -> str | None:
    ratio = media["width"] / media["height"]
    if media["mime"] == "image/jpeg":
        if media["bytes"] > 40 * 1024**2:
            return "This image exceeds Buffer's 40 MB upload limit."
        if platform == "Instagram" and not 0.75 <= ratio <= 1.91:
            return "Use a square or portrait preview for automatic Instagram publishing."
    elif platform == "Instagram":
        if not 3000 <= media["duration_ms"] <= 900000 or not 0.01 <= ratio <= 10:
            return "Instagram Reels require 3 seconds to 15 minutes and a supported aspect ratio."
        if media["bytes"] * 8000 / media["duration_ms"] >= 25000000:
            return "Reduce the video bitrate below 25 Mbps for Instagram."
    elif (
        platform == "Facebook"
        and media["width"] * 16 == media["height"] * 9
        and (
            min(media["width"], media["height"]) < 100 or not 3000 <= media["duration_ms"] <= 90000
        )
    ):
        return "Vertical Facebook Reels require 3–90 seconds and at least 100 pixels per side."
    return None


def rejection_hint(message: object) -> str | None:
    """Classify validation errors without persisting provider text or request data."""
    if not isinstance(message, str):
        return None
    text = message.lower()
    if "post type" in text or "metadata" in text:
        return "post_format"
    if "duplicate" in text or "already posted" in text:
        return "duplicate_content"
    if "character" in text or "too long" in text:
        return "caption_length"
    if any(word in text for word in ("media", "video", "image", "asset", "aspect ratio")):
        return "media_format"
    if "permission" in text or "disconnected" in text or "scope" in text:
        return "channel_access"
    return None


class Channel(BaseModel):
    id: str
    organizationId: str
    serviceId: str
    service: str
    type: str
    name: str
    displayName: str | None = None
    isLocked: bool
    isDisconnected: bool
    isQueuePaused: bool
    hasActiveMemberDevice: bool
    allowedActions: list[str]
    metadata: dict[str, Any] | None = Field(default=None)

    def capability(self) -> tuple[str, str]:
        if (
            self.isLocked
            or self.isDisconnected
            or self.isQueuePaused
            or "scheduleUpdates" not in self.allowedActions
        ):
            return "blocked", "Check the connection, queue and channel permissions in Buffer."
        if self.service == "tiktok":
            return "manual", "TikTok audience and interaction choices require manual publishing."
        reminder = (self.metadata or {}).get("defaultToReminders") or (self.service, self.type) in {
            ("instagram", "profile"),
            ("facebook", "group"),
        }
        if reminder:
            if self.hasActiveMemberDevice:
                return "reminder", "Finish on your phone after Buffer sends the notification."
            return "manual", "No device is available for reminder publishing."
        if (self.service, self.type) == ("linkedin", "profile"):
            return "automatic", "Publishes as this personal LinkedIn profile."
        if (self.service, self.type) in {
            ("facebook", "page"),
            ("instagram", "business"),
            ("linkedin", "page"),
        }:
            return "automatic", ""
        return "blocked", "This channel type is unsupported."


class BufferAdapter:
    def __init__(self, client: httpx.Client, org: str) -> None:
        self.client = client
        self.org = org
        self.check_quota: Callable[[], None] = lambda: None
        self.record_limits: Callable[[httpx.Response], None] = lambda response: None

    def request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        if url == GRAPH:
            self.check_quota()
        try:
            response = self.client.request(method, url, follow_redirects=False, **kwargs)
        except httpx.HTTPError:
            raise BufferError("connection_interrupted") from None
        if url == GRAPH:
            self.record_limits(response)
        if response.status_code == 429:
            raise BufferError("quota_wait", retry_after(response))
        if response.status_code in {401, 403}:
            raise BufferError("permission_denied")
        if not response.is_success:
            raise BufferError(
                "provider_unavailable" if response.status_code >= 500 else "request_rejected"
            )
        return response

    def graph(self, query: str, variables: dict[str, Any] | None = None) -> dict[str, Any]:
        response = self.request("POST", GRAPH, json={"query": query, "variables": variables or {}})
        try:
            payload = response.json()
            if payload.get("errors") and not payload.get("data"):
                codes = {
                    e.get("extensions", {}).get("code")
                    for e in payload["errors"]
                    if isinstance(e, dict)
                }
                if codes and codes <= {"UNAUTHORIZED", "FORBIDDEN"}:
                    raise BufferError("permission_denied")
                if codes == {"RATE_LIMIT_EXCEEDED"}:
                    raise BufferError("quota_wait", 60)
            if payload.get("errors") or not isinstance(payload.get("data"), dict):
                raise BufferError("graphql_error")
            return payload["data"]
        except (ValueError, AttributeError):
            raise BufferError("unexpected_response") from None

    def organizations(self) -> list[dict[str, str]]:
        result = self.graph("query Organizations { account { organizations { id name } } }")
        try:
            return [{"id": o["id"], "name": o["name"]} for o in result["account"]["organizations"]]
        except (KeyError, TypeError):
            raise BufferError("unexpected_response") from None

    def discover(self) -> list[Channel]:
        data = self.graph(CHANNELS, {"input": {"organizationId": self.org}})
        try:
            channels = [Channel.model_validate(c) for c in data["channels"]]
        except (KeyError, TypeError, ValidationError):
            raise BufferError("unexpected_response") from None
        return [c for c in channels if c.organizationId == self.org and c.service in LIMITS]

    def upload(
        self,
        path: Path,
        media: dict[str, Any],
        resume: str | None,
        checkpoint: Callable[[str], None],
        check_active: Callable[[], None],
    ) -> str:
        size = media["bytes"]
        kind = "image" if media["mime"] == "image/jpeg" else "video"
        if size <= 0 or size > (40 if kind == "image" else 1024) * 1024**2:
            raise BufferError("media_size")
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != media["sha256"]:
                raise BufferError("approval_changed")
            stream.seek(0)
            headers = {"Tus-Resumable": "1.0.0"}
            check_active()
            if not resume:
                name = "upload.jpg" if kind == "image" else "upload.mp4"

                def encode(value: str) -> str:
                    return base64.b64encode(value.encode()).decode()

                created = self.request(
                    "POST",
                    UPLOAD,
                    headers={
                        **headers,
                        "Upload-Length": str(size),
                        "Upload-Metadata": f"filename {encode(name)},organizationId {encode(self.org)}",
                    },
                )
                resume = urljoin(UPLOAD, created.headers.get("Location", ""))
                if created.status_code != 201:
                    raise BufferError("unexpected_response")
            parsed = urlsplit(resume)
            if (
                parsed.scheme != "https"
                or parsed.netloc != "uploads.buffer.com"
                or not parsed.path.startswith("/uploads/")
                or parsed.fragment
            ):
                raise BufferError("invalid_upload_location")
            checkpoint(resume)
            check_active()
            head = self.request("HEAD", resume, headers=headers)
            raw = head.headers.get("Upload-Offset", "")
            if not raw.isdecimal() or len(raw) > 12 or not 0 <= int(raw) < size:
                raise BufferError("check_upload")
            offset = int(raw)
            stream.seek(offset)
            while offset < size:
                check_active()
                chunk = stream.read(min(8 * 1024**2, size - offset))
                if not chunk:
                    raise BufferError("approval_changed")
                result = self.request(
                    "PATCH",
                    resume,
                    headers={
                        **headers,
                        "Upload-Offset": str(offset),
                        "Content-Type": "application/offset+octet-stream",
                    },
                    content=chunk,
                )
                offset += len(chunk)
                if offset < size and (
                    result.status_code != 204 or result.headers.get("Upload-Offset") != str(offset)
                ):
                    raise BufferError("check_upload")
            try:
                asset = result.json()
                if (
                    result.status_code != 200
                    or asset["status"] != "ready"
                    or asset["type"] != kind
                    or not asset["id"]
                ):
                    raise BufferError("asset_unavailable")
                return str(asset["id"])
            except (ValueError, KeyError, TypeError):
                raise BufferError("unexpected_response") from None

    def submit(self, channel: Channel, target: dict[str, Any], remote_asset: str | None) -> str:
        route, _ = channel.capability()
        if (
            route != target["route"]
            or route not in {"automatic", "reminder"}
            or channel.id != target["identity"]["external_id"]
        ):
            raise BufferError("approval_changed")
        media = target["media"]
        if bool(media) != bool(remote_asset):
            raise BufferError("asset_unavailable")
        body: dict[str, Any] = {
            "channelId": channel.id,
            "text": target["caption"],
            "mode": "shareNow",
            "schedulingType": "notification" if route == "reminder" else "automatic",
            "assets": [],
        }
        if channel.service == "facebook":
            # The composer approves ordinary feed posts, including single photos.
            body["metadata"] = {"facebook": {"type": "post"}}
        if media:
            kind = "video" if media["mime"] == "video/mp4" else "image"
            body["assets"] = [{kind: {"id": remote_asset}}]
            if channel.service == "instagram":
                body["metadata"] = {
                    "instagram": {
                        "type": "reel" if kind == "video" else "post",
                        "shouldShareToFeed": True,
                    }
                }
        result = self.graph(CREATE, {"input": body}).get("createPost")
        if not isinstance(result, dict):
            raise BufferError("unexpected_response")
        if result.get("__typename") != "PostActionSuccess":
            if result.get("__typename") == "InvalidInputError":
                raise BufferError("safe_rejection", detail=rejection_hint(result.get("message")))
            if result.get("__typename") == "LimitReachedError":
                raise BufferError("quota_exhausted")
            raise BufferError("unexpected_response")
        post = result.get("post") or {}
        if post.get("channelId") != channel.id or not post.get("id"):
            raise BufferError("unexpected_response")
        return str(post["id"])

    def lookup(self, remote: str, channel_id: str) -> tuple[str, str | None]:
        post = self.graph(LOOKUP, {"input": {"id": remote}}).get("post")
        if (
            not isinstance(post, dict)
            or post.get("id") != remote
            or post.get("channelId") != channel_id
        ):
            raise BufferError("check_publication")
        if post.get("status") == "sent":
            if post.get("schedulingType") == "notification":
                return "needs_action", None
            if post.get("schedulingType") != "automatic":
                raise BufferError("check_publication")
            link = post.get("externalLink")
            return "published", link if isinstance(link, str) and link.startswith(
                "https://"
            ) else None
        if post.get("status") == "error":
            return "failed", None
        return "submitted", None
