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
from bot.core.db import connect, save_setting
from bot.core.owner import set_password
from bot.providers.buffer import BufferAdapter, BufferError, Channel, media_issue
from bot.providers.connection import BufferConfig

P = "/api/v1"


def test_media_constraints():
    photo = {"width": 1080, "height": 1920, "bytes": 500000, "mime": "image/jpeg"}
    assert media_issue("Instagram", photo)
    assert not media_issue("Instagram", {**photo, "height": 1350})
    clip = {**photo, "mime": "video/mp4", "duration_ms": 2999}
    assert media_issue("Instagram", clip)
    assert media_issue("Facebook", clip)
    assert not media_issue("Instagram", {**clip, "duration_ms": 3000})


def channel(**kwargs):
    return {
        "id": "channel",
        "organizationId": "org",
        "serviceId": "page",
        "service": "facebook",
        "type": "page",
        "name": "Demo Page",
        "displayName": "Demo Page",
        "isLocked": False,
        "isDisconnected": False,
        "isQueuePaused": False,
        "allowedActions": ["scheduleUpdates"],
        "hasActiveMemberDevice": True,
        "metadata": None,
        **kwargs,
    }


@pytest.mark.parametrize(
    ("fields", "route"),
    [
        ({"service": "instagram", "type": "business"}, "automatic"),
        ({"service": "linkedin", "type": "profile"}, "automatic"),
        ({"service": "linkedin", "type": "profile", "allowedActions": []}, "blocked"),
        ({"service": "linkedin", "type": "profile", "isDisconnected": True}, "blocked"),
        ({"service": "instagram", "type": "profile"}, "reminder"),
        ({"service": "instagram", "type": "profile", "hasActiveMemberDevice": False}, "manual"),
        ({"service": "tiktok"}, "manual"),
        ({"isDisconnected": True}, "blocked"),
    ],
)
def test_channel_policy(fields, route):
    assert Channel.model_validate(channel(**fields)).capability()[0] == route


@pytest.mark.parametrize(
    "scenario", ["success", "limit", "lost_response", "changed_file", "pause", "rejected"]
)
def test_isolated_buffer_workflow(tmp_path, moment, monkeypatch, scenario):
    config = BufferConfig("org", "test", ("channel",))
    submitted = []
    uploaded = []

    def transport(request):
        if request.url.host == "uploads.buffer.com":
            if request.method == "POST":
                return httpx.Response(201, headers={"Location": "/uploads/session"})
            if request.method == "HEAD":
                return httpx.Response(200, headers={"Upload-Offset": "0"})
            uploaded.append(request.content)
            if scenario == "pause":
                with connect(tmp_path, write=True) as db:
                    save_setting(db, "paused", True)
            return httpx.Response(200, json={"id": "asset", "status": "ready", "type": "image"})
        assert request.url.host == "api.buffer.com"
        body = json.loads(request.content)
        if "query Channels" in body["query"]:
            return httpx.Response(200, json={"data": {"channels": [channel()]}})
        if "mutation Submit" in body["query"]:
            submitted.append(body["variables"]["input"])
            if scenario == "rejected" and len(submitted) == 1:
                return httpx.Response(
                    200,
                    json={
                        "data": {
                            "createPost": {
                                "__typename": "InvalidInputError",
                                "message": "Facebook post type missing: private raw text",
                            }
                        }
                    },
                )
            if scenario == "limit" and len(submitted) == 1:
                return httpx.Response(429, headers={"Retry-After": "720"})
            if scenario == "lost_response":
                raise httpx.ReadTimeout("simulated lost response")
            return httpx.Response(
                200,
                json={
                    "data": {
                        "createPost": {
                            "__typename": "PostActionSuccess",
                            "post": {"id": "post", "channelId": "channel"},
                        }
                    }
                },
            )
        assert "query Lookup" in body["query"]
        return httpx.Response(
            200,
            json={
                "data": {
                    "post": {
                        "id": "post",
                        "channelId": "channel",
                        "schedulingType": "automatic",
                        "status": "sent",
                        "externalLink": "https://example.org/post",
                    }
                }
            },
        )

    @contextmanager
    def mocked(self):
        with httpx.Client(transport=httpx.MockTransport(transport)) as c:
            yield BufferAdapter(c, self.org)

    monkeypatch.setattr(BufferConfig, "adapter", mocked)
    with TestClient(
        create_app(tmp_path, lambda: moment[0], config), base_url="http://localhost"
    ) as client:
        with connect(tmp_path, write=True) as db:
            set_password(db, "local-fixture-password")
        client.headers["origin"] = "http://localhost"
        client.headers["x-csrf-token"] = client.post(
            P + "/session/login", json={"password": "local-fixture-password"}
        ).json()["csrf"]
        session = client.get(P + "/session").json()
        assert session["paused"] and not session["dry_run"]
        ids = [
            a["id"] for a in client.post(P + "/accounts/refresh", json={"account_ids": []}).json()
        ]
        stream = io.BytesIO()
        Image.new("RGB", (32, 32), "orange").save(stream, "PNG")
        media = client.post(
            P + "/assets", files={"file": ("sample.png", stream.getvalue(), "image/png")}
        ).json()
        draft = client.post(
            P + "/drafts", json={"account_ids": ids, "asset_id": media["id"], "caption": "Sample"}
        ).json()
        path = P + "/drafts/" + draft["id"]
        client.post(path + "/prepare", json={"account_ids": ids, "version": 1})
        approved = client.post(
            path + "/approve",
            json={"account_ids": ids, "version": 2, "scheduled_at": None},
            headers={"Idempotency-Key": "sample"},
        ).json()
        assert not submitted and not uploaded
        tick_buffer(tmp_path, config, lambda: moment[0])
        assert not submitted and not uploaded
        client.post(P + "/settings/pause", json={"paused": False})
        if scenario == "changed_file":
            (tmp_path / "media" / draft["media"]["sha256"]).write_bytes(b"changed")
        tick_buffer(tmp_path, config, lambda: moment[0])
        read = P + "/revisions/" + approved["revision_id"]
        if scenario == "rejected":
            failed = client.get(read)
            delivery = failed.json()["deliveries"][0]
            assert delivery["retryable"] and delivery["attempts"][0]["safe_detail"] == "post_format"
            assert "private raw text" not in failed.text
            tick_buffer(tmp_path, config, lambda: moment[0])
            assert len(submitted) == 1
            for _ in range(2):
                assert client.post(
                    P + "/deliveries/" + delivery["id"] + "/retry",
                    json={"reason": "Corrected format"},
                    headers={"Idempotency-Key": "retry-fb"},
                ).is_success
            tick_buffer(tmp_path, config, lambda: moment[0])
            assert len(submitted) == 2 and len(uploaded) == 1
        if scenario == "changed_file":
            assert client.get(read).json()["deliveries"][0]["error_code"] == "approval_changed"
            assert not uploaded and not submitted
            return
        if scenario == "lost_response":
            moment[0] += timedelta(hours=1)
            tick_buffer(tmp_path, config, lambda: moment[0])
            assert client.get(read).json()["state"] == "uncertain" and len(submitted) == 1
            return
        if scenario == "pause":
            assert client.get(read).json()["state"] == "queued"
            assert len(uploaded) == 1 and not submitted
            tick_buffer(tmp_path, config, lambda: moment[0])
            assert not submitted
            client.post(P + "/settings/pause", json={"paused": False})
            tick_buffer(tmp_path, config, lambda: moment[0])
        if scenario == "limit":
            assert client.get(read).json()["state"] == "retry_wait"
            moment[0] += timedelta(seconds=719)
            tick_buffer(tmp_path, config, lambda: moment[0])
            assert len(submitted) == 1
            moment[0] += timedelta(seconds=1)
            tick_buffer(tmp_path, config, lambda: moment[0])
            assert submitted == [submitted[0], submitted[0]]
        assert client.get(read).json()["state"] == "submitted"
        moment[0] += timedelta(minutes=2)
        tick_buffer(tmp_path, config, lambda: moment[0])
        result = client.get(read).json()
        assert result["state"] == "published" and result["mode"] == "buffer"
        assert submitted[-1] == {
            "channelId": "channel",
            "text": "Sample",
            "mode": "shareNow",
            "schedulingType": "automatic",
            "metadata": {"facebook": {"type": "post"}},
            "assets": [{"image": {"id": "asset"}}],
        }
        assert (
            len(uploaded) == 1
            and hashlib.sha256(uploaded[0]).hexdigest() == draft["media"]["sha256"]
        )
    # A simulation runtime must not attach to the same database.
    with pytest.raises(RuntimeError), TestClient(create_app(tmp_path)):
        pass


def test_upload_resumes_at_server_offset_and_rejects_foreign_location(tmp_path):
    source = tmp_path / "media"
    source.write_bytes(b"abcdef")
    media = {"bytes": 6, "mime": "image/jpeg", "sha256": hashlib.sha256(b"abcdef").hexdigest()}

    def transport(req):
        if req.method == "HEAD":
            return httpx.Response(200, headers={"Upload-Offset": "3"})
        assert (
            req.method == "PATCH" and req.content == b"def" and req.headers["Upload-Offset"] == "3"
        )
        return httpx.Response(200, json={"status": "ready", "id": "asset", "type": "image"})

    with httpx.Client(transport=httpx.MockTransport(transport)) as c:
        adapter = BufferAdapter(c, "org")
        assert (
            adapter.upload(
                source,
                media,
                "https://uploads.buffer.com/uploads/abc",
                lambda _: None,
                lambda: None,
            )
            == "asset"
        )
        with pytest.raises(BufferError, match="invalid_upload_location"):
            adapter.upload(
                source, media, "https://elsewhere.invalid/uploads/abc", lambda _: None, lambda: None
            )


def test_typed_mutation_error_and_notification_evidence():
    def transport(req):
        body = json.loads(req.content)
        if "mutation" in body["query"]:
            assert body["variables"]["input"]["metadata"] == {"facebook": {"type": "post"}}
            return httpx.Response(
                200,
                json={
                    "data": {
                        "createPost": {
                            "__typename": "InvalidInputError",
                            "message": "private raw text",
                        }
                    }
                },
            )
        return httpx.Response(
            200,
            json={
                "data": {
                    "post": {
                        "id": "post",
                        "channelId": "channel",
                        "status": "sent",
                        "schedulingType": "notification",
                    }
                }
            },
        )

    with httpx.Client(transport=httpx.MockTransport(transport)) as c:
        adapter = BufferAdapter(c, "org")
        with pytest.raises(BufferError, match="^safe_rejection$"):
            adapter.submit(
                Channel.model_validate(channel()),
                {
                    "identity": {"external_id": "channel"},
                    "route": "automatic",
                    "media": None,
                    "caption": "demo",
                },
                None,
            )
        assert adapter.lookup("post", "channel") == ("needs_action", None)
