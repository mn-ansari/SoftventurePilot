import socket

import pytest
from fastapi.testclient import TestClient

from apps.api.main import create_app
from bot.core.db import connect, data_dir, migrate

P = "/api/v1"


def test_fresh_offline_and_migration(tmp_path, monkeypatch):
    original = socket.socket.connect
    def local_only(sock, address):
        if address[0] not in {"127.0.0.1", "::1"}:
            pytest.fail("outbound connection")
        return original(sock, address)
    monkeypatch.setattr(socket.socket, "connect", local_only)
    with TestClient(create_app(tmp_path), base_url="http://localhost") as client:
        assert client.get(P + "/accounts").status_code == 401
        with connect(tmp_path) as db:
            assert (
                db.execute("select value_json from settings where key='paused'").fetchone()[0]
                == "true"
            )
            assert (
                db.execute("select count(*) from accounts where provider='fake'").fetchone()[0] == 4
            )
            assert db.execute("pragma foreign_keys").fetchone()[0] == 1
    migrate(tmp_path)
    monkeypatch.setenv("DRY_RUN", "false")
    with pytest.raises(RuntimeError):
        data_dir()


def test_owner_boundary(owner, tmp_path, moment):
    assert owner.get(P + "/session").json()["paused"]
    accounts = owner.get(P + "/accounts").json()
    assert len(accounts) == 4 and accounts[-1]["capabilities"]["route"] == "manual"
    assert (
        owner.post(
            P + "/settings/pause",
            json={"paused": False},
            headers={"origin": "http://outside.invalid"},
        ).status_code
        == 403
    )
    assert (
        owner.post(
            P + "/settings/pause", json={"paused": False}, headers={"x-csrf-token": ""}
        ).status_code
        == 403
    )
    assert owner.post(P + "/settings/pause", json={"paused": False}).json() == {"paused": False}
    assert owner.get(P + "/session", headers={"host": "untrusted.invalid"}).status_code == 400
    assert owner.post(P + "/session/logout").is_success
    assert owner.get(P + "/accounts").status_code == 401
