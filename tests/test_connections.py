import json
import os
import secrets
import socket
import threading
import time
from contextlib import contextmanager
from datetime import timedelta

import httpx
import keyring
import pytest
import uvicorn
from fastapi.testclient import TestClient
from playwright.sync_api import expect, sync_playwright

from apps.api.main import create_app
from bot.core.db import connect, migrate, setting
from bot.core.owner import set_password
from bot.desk import poll
from bot.providers.buffer import BufferAdapter
from bot.providers.connection import BufferConfig

P = "/api/v1"
C = P + "/connections"


@pytest.fixture
def setup(tmp_path, monkeypatch, moment):
    migrate(tmp_path)
    with connect(tmp_path, write=True) as db:
        set_password(db, "local-fixture-password")
    token = secrets.token_urlsafe()
    keys = {}
    sends = []
    monkeypatch.setattr(keyring, "get_password", lambda service, ref: keys.get(ref))
    monkeypatch.setattr(
        keyring, "set_password", lambda service, ref, value: keys.update({ref: value})
    )
    monkeypatch.setattr(keyring, "delete_password", lambda service, ref: keys.pop(ref))
    channels = [
        {
            "id": service,
            "organizationId": "org",
            "serviceId": "page-" + service,
            "service": service,
            "type": kind,
            "name": "Studio " + service,
            "isLocked": False,
            "isDisconnected": False,
            "isQueuePaused": False,
            "hasActiveMemberDevice": True,
            "allowedActions": ["scheduleUpdates"],
        }
        for service, kind in [
            ("facebook", "page"),
            ("linkedin", "page"),
            ("instagram", "business"),
            ("tiktok", "business"),
        ]
    ]

    def transport(req):
        if req.headers["Authorization"] != "Bearer " + token:
            return httpx.Response(401)
        body = json.loads(req.content)
        query = body["query"]
        if "query Organizations" in query:
            return httpx.Response(
                200,
                json={"data": {"account": {"organizations": [{"id": "org", "name": "Studio"}]}}},
            )
        if "query Channels" in query:
            assert body["variables"]["input"]["organizationId"] == "org"
            return httpx.Response(200, json={"data": {"channels": channels}})
        if "mutation Submit" in query:
            sends.append(body["variables"]["input"])
            return httpx.Response(
                200,
                json={
                    "data": {
                        "createPost": {
                            "__typename": "PostActionSuccess",
                            "post": {"id": "remote", "channelId": "linkedin"},
                        }
                    }
                },
            )
        assert "query Lookup" in query
        return httpx.Response(
            200,
            json={
                "data": {
                    "post": {
                        "id": "remote",
                        "channelId": "linkedin",
                        "schedulingType": "automatic",
                        "status": "sent",
                    }
                }
            },
        )

    @contextmanager
    def mock(self, key):
        with httpx.Client(
            transport=httpx.MockTransport(transport), headers={"Authorization": "Bearer " + key}
        ) as client:
            yield BufferAdapter(client, self.org)

    monkeypatch.setattr(BufferConfig, "authorized", mock)
    return create_app(tmp_path, lambda: moment[0], connected=True), token, keys, channels, sends


@pytest.mark.parametrize("kind", ["page", "profile"])
def test_connect_review_isolated_send_and_revoke(setup, tmp_path, moment, kind):
    app, token, keys, channels, sends = setup
    channels[1]["type"] = kind
    other_kind = "profile" if kind == "page" else "page"
    root = tmp_path / "connected-live"
    with TestClient(app, base_url="http://localhost") as client:
        client.headers["Origin"] = "http://localhost"
        assert client.get(C).status_code == 401
        csrf = client.post(
            P + "/session/login", json={"password": "local-fixture-password"}
        ).json()["csrf"]
        assert client.post(C + "/buffer", json={"key": token}).status_code == 403
        client.headers["X-CSRF-Token"] = csrf
        assert client.get(P + "/accounts").json() == []
        assert client.post(P + "/settings/pause", json={"paused": False}).status_code == 409
        assert client.post(C + "/buffer", json={"key": "invalid"}).status_code == 403
        assert not keys
        result = client.post(C + "/buffer", json={"key": token})
        assert result.is_success and token not in result.text and len(keys) == 1
        org = {"org": "org", "generation": result.json()["generation"]}
        assert client.post(C + "/discover", json={**org, "org": "other"}).status_code == 422
        found = client.post(C + "/discover", json=org).json()
        assert found["channels"][-1]["route"] == "manual"
        choice = {**org, "channels": ["linkedin"], "consent": True, "review": found["review"]}
        assert client.post(C + "/select", json={**choice, "consent": False}).status_code == 422
        assert (
            client.post(
                C + "/select", json={**choice, "channels": [c["id"] for c in channels]}
            ).status_code
            == 422
        )
        channels[1]["name"] = "Changed Page"
        assert client.post(C + "/select", json=choice).status_code == 409
        channels[1]["name"] = "Studio linkedin"
        channels[1]["type"] = other_kind
        assert client.post(C + "/select", json=choice).status_code == 409
        channels[1]["type"] = kind
        linked = client.post(C + "/select", json=choice)
        assert linked.is_success
        generation = linked.json()["generation"]
        remove = C + "/buffer?generation=" + generation
        assert client.post(C + "/select", json=choice).status_code == 409
        (account,) = client.get(P + "/accounts").json()
        assert account["platform"] == "LinkedIn" and account["author_kind"] == kind
        assert account["capabilities"]["route"] == "automatic"
        with connect(root) as db:
            assert setting(db, "paused") and token not in "".join(db.iterdump())
        with connect(tmp_path) as db:
            assert not db.execute("SELECT 1 FROM accounts").fetchone()
        ids = [account["id"]]
        path = (
            P
            + "/drafts/"
            + client.post(P + "/drafts", json={"account_ids": ids, "brief": "Test copy"}).json()[
                "id"
            ]
        )
        client.post(path + "/prepare", json={"account_ids": ids, "version": 1})
        assert client.post(
            path + "/approve",
            json={"account_ids": ids, "version": 2, "scheduled_at": None},
            headers={"Idempotency-Key": "review"},
        ).is_success
        poll(root, lambda: moment[0])
        assert not sends
        assert (
            client.post(
                P + "/settings/pause", json={"paused": False, "generation": org["generation"]}
            ).status_code
            == 409
        )
        assert client.post(
            P + "/settings/pause", json={"paused": False, "generation": generation}
        ).is_success
        assert client.delete(remove).status_code == 409
        poll(root, lambda: moment[0])
        assert len(sends) == 1 and sends[0]["channelId"] == "linkedin"
        moment[0] += timedelta(minutes=2)
        poll(root, lambda: moment[0])
        assert client.get(P + "/revisions").json()[0]["state"] == "published"
        channels[1]["type"] = other_kind
        refreshed = client.post(P + "/accounts/refresh", json={"account_ids": ids})
        assert refreshed.json()[0]["capabilities"]["route"] == "blocked"
        client.post(P + "/settings/pause", json={"paused": True})
        assert client.delete(remove).is_success
        assert not keys and client.get(P + "/accounts").json() == []
        assert client.get(P + "/revisions").json()[0]["state"] == "published"


def test_dry_run_has_no_connection_actions(owner):
    assert owner.get(C).status_code == 404
    assert owner.post(C + "/buffer", json={"key": "ignored"}).status_code in (404, 405)
    assert owner.get(P + "/session").json()["dry_run"]


def test_connection_page(setup, tmp_path):
    app, token, keys, _, sends = setup
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
        server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.05)
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(
                    channel=os.getenv("PLAYWRIGHT_CHANNEL") or None
                )
                page = browser.new_page()
                page.set_default_timeout(6000)
                page.route(
                    "**/*",
                    lambda route: (
                        route.continue_()
                        if route.request.url.startswith(origin + "/")
                        else route.abort()
                    ),
                )
                page.goto(origin)
                page.get_by_label("Local password").fill("local-fixture-password")
                page.get_by_role("button", name="Sign in").click()
                panel = page.locator("#connections")
                expect(panel.get_by_text("Connect your pages")).to_be_visible()
                panel.get_by_label("Buffer API key").fill(token)
                panel.get_by_role("button", name="Verify and connect").click()
                panel.get_by_role("button", name="Find pages").click()
                panel.get_by_label("Studio facebook").check()
                expect(panel.get_by_role("button", name="Save pages")).to_be_disabled()
                panel.get_by_label("Allow automatic publishing").check()
                panel.get_by_role("button", name="Save pages").click()
                expect(panel.get_by_text("Connected pages")).to_be_visible()
                page.set_viewport_size({"width": 375, "height": 812})
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                panel.get_by_role("button", name="Enable publishing").click()
                panel.get_by_role("button", name="Enable live dispatch").click()
                panel.get_by_role("button", name="Pause publishing").click()
                panel.get_by_role("button", name="Disconnect Buffer").click()
                panel.get_by_role("button", name="Remove saved key").click()
                expect(panel.get_by_role("button", name="Verify and connect")).to_be_visible()
                assert not keys and not sends
                browser.close()
        finally:
            server.should_exit = True
            thread.join(timeout=5)
