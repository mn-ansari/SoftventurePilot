import io
import json
from datetime import timedelta

import httpx
import pytest
from PIL import Image

from bot.core.backup import backup, restore
from bot.core.db import connect, save_setting, setting
from bot.core.queue import tick
from bot.providers.buffer import BufferAdapter, BufferError
from bot.providers.fake import FakeAdapter
from bot.providers.quota import monitor

P = "/api/v1"


def photo(owner, color="red"):
    f = io.BytesIO()
    Image.new("RGB", (36, 60), color).save(f, "PNG")
    return owner.post(
        P + "/assets", files={"file": ("photo.png", f.getvalue(), "image/png")}
    ).json()["id"]


def sample(owner, key="first"):
    account = owner.get(P + "/accounts").json()[0]["id"]
    ids = [account]
    draft = owner.post(
        P + "/drafts",
        json={"asset_id": photo(owner), "account_ids": ids, "caption": "Approved copy"},
    ).json()
    path = P + "/drafts/" + draft["id"]
    owner.post(path + "/prepare", json={"account_ids": ids, "version": 1})
    result = owner.post(
        path + "/approve",
        json={"version": 2, "account_ids": ids, "scheduled_at": None},
        headers={"Idempotency-Key": key},
    )
    assert result.status_code == 202, result.text
    return result.json(), account


def test_encrypted_restore_pauses_and_reconciles(owner, tmp_path, moment):
    owner.post(P + "/settings/pause", json={"paused": False})
    approved, _ = sample(owner)
    archive = tmp_path / "snapshot"
    password = "test passphrase for temporary data"
    with pytest.raises(ValueError, match="Pause"):
        backup(tmp_path, archive, password)

    class Pending(FakeAdapter):
        def lookup(self, remote_id):
            return False

    tick(tmp_path, lambda: moment[0], Pending())
    owner.post(P + "/settings/pause", json={"paused": True})
    queued, _ = sample(owner, "pending")
    backup(tmp_path, archive, password)
    assert b"Approved copy" not in archive.read_bytes()
    dest = tmp_path / "new"
    with pytest.raises(ValueError, match="passphrase"):
        restore(archive, dest, "incorrect password")
    assert not dest.exists()
    restore(archive, dest, password)
    with pytest.raises(ValueError, match="new directory"):
        restore(archive, dest, password)
    with connect(dest) as db:
        assert setting(db, "paused") and setting(db, "owner") is None
        assert not db.execute("SELECT 1 FROM sessions").fetchone()
        assert not db.execute("SELECT 1 FROM uploads").fetchone()
        assert all(
            (dest / "media" / row[0]).exists() for row in db.execute("SELECT sha256 FROM assets")
        )
    moment[0] += timedelta(minutes=1)
    tick(dest, lambda: moment[0])
    with connect(dest) as db:
        states = dict(db.execute("SELECT revision_id,state FROM deliveries"))
        assert states == {approved["revision_id"]: "published", queued["revision_id"]: "uncertain"}


def test_profile_requires_test_and_explicit_action(owner, tmp_path, moment):
    sample_post, aid = sample(owner)
    enable = {
        "revision_id": sample_post["revision_id"],
        "account_ids": [aid],
        "delay_minutes": 10,
        "verified": True,
    }
    settings = P + "/settings/profile"
    assert owner.post(settings, json=enable).status_code == 409
    owner.post(P + "/settings/pause", json={"paused": False})
    tick(tmp_path, lambda: moment[0])
    profile = owner.post(settings, json=enable).json()
    asset = photo(owner, "green")
    draft = owner.post(
        P + "/drafts", json={"asset_id": asset, "account_ids": [aid], "brief": "Ordinary upload"}
    ).json()
    assert draft["status"] == "draft" and len(owner.get(P + "/revisions").json()) == 1
    body = {"asset_id": asset, "profile_id": profile["id"], "rights_and_content_checked": True}

    def invoke(key="run", **changes):
        return owner.post(
            P + "/profile/publish", json={**body, **changes}, headers={"Idempotency-Key": key}
        )

    assert invoke(caption="substitution").status_code == 422
    assert invoke(profile_id="stale").status_code == 409
    first = invoke()
    assert first.status_code == 202 and invoke().json() == first.json()
    rev = owner.get(P + "/revisions/" + first.json()["revision_id"]).json()
    assert rev["deliveries"][0]["caption"] == "Approved copy"
    assert rev["due_at"].startswith("2027-01-15T13:10")
    owner.post(P + "/settings/pause", json={"paused": True})
    assert invoke("paused").status_code == 409
    with connect(tmp_path, write=True) as db:
        db.execute("UPDATE accounts SET display_name='Changed' WHERE id=?", (aid,))
    assert owner.get(settings).json()["profile"] is None
    owner.post(P + "/settings/pause", json={"paused": False})
    assert invoke("stale").status_code == 409


def test_review_after_lost_response(owner, tmp_path, moment):
    approved, _ = sample(owner)
    path = P + "/deliveries/" + approved["delivery_ids"][0]

    class Lost(FakeAdapter):
        def submit(self, delivery_id):
            raise TimeoutError()

    owner.post(P + "/settings/pause", json={"paused": False})
    tick(tmp_path, lambda: moment[0], Lost())
    with connect(tmp_path, write=True) as db:
        save_setting(db, "paused", True)
        save_setting(db, "restore_review", True)
    assert owner.post(P + "/settings/pause", json={"paused": False}).status_code == 409
    assert owner.post(path + "/manual").status_code == 409
    assert owner.post(path + "/reconcile", json={"outcome": "found"}).status_code == 422
    done = owner.post(
        path + "/reconcile", json={"outcome": "found", "permalink": "https://example.org/post"}
    )
    assert done.json()["state"] == "confirmed_manual"
    assert owner.post(P + "/settings/pause", json={"paused": False}).status_code == 200


def test_local_suggestions_and_fallback(owner, monkeypatch):
    monkeypatch.setenv("CAPTION_PROVIDER", "ollama")
    monkeypatch.setenv("OLLAMA_MODEL", "test-local")
    account = owner.get(P + "/accounts").json()[0]["id"]
    ids = [account]
    draft = owner.post(P + "/drafts", json={"brief": "Book a visit", "account_ids": ids}).json()
    path = P + "/drafts/" + draft["id"] + "/prepare"

    def predict(self, url, json):
        assert url == "http://127.0.0.1:11434/api/generate"
        assert "authorization" not in self.headers and "tools" not in json
        return httpx.Response(200, request=httpx.Request("POST", url), json={"response": answer})

    monkeypatch.setattr(httpx.Client, "post", predict)
    answer = json.dumps({account: {"caption": "Book a visit", "hashtags": ["#Visit"]}})
    for version, expected in [(1, "Book a visit #Visit"), (2, "Book a visit"), (3, "Book a visit")]:
        result = owner.post(path, json={"version": version, "account_ids": ids}).json()
        assert result["previews"][0]["caption"] == expected
        answer = "invalid" if version == 1 else '{"wrong":{}}'


def test_buffer_windows_prevent_overage(client, tmp_path, moment):
    calls = []

    def transport(request):
        calls.append(request)
        return httpx.Response(
            200, headers={"RateLimit": '"15m"; r=0; t=600'}, json={"data": {"channels": []}}
        )

    with httpx.Client(transport=httpx.MockTransport(transport)) as http:
        adapter = BufferAdapter(http, "org")
        monitor(adapter, tmp_path, lambda: moment[0])
        adapter.discover()
        with pytest.raises(BufferError, match="quota_wait"):
            adapter.discover()
        assert len(calls) == 1
        moment[0] += timedelta(seconds=600)
        adapter.discover()
        assert len(calls) == 2
