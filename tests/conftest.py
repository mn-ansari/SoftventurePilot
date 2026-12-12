from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from apps.api.main import create_app
from bot.core.db import connect
from bot.core.owner import set_password


@pytest.fixture
def moment():
    return [datetime(2027, 1, 15, 13, tzinfo=UTC)]


@pytest.fixture
def client(tmp_path: Path, moment):
    with TestClient(create_app(tmp_path, lambda: moment[0]), base_url="http://localhost") as c:
        c.headers["Origin"] = "http://localhost"
        with connect(tmp_path, write=True) as db:
            set_password(db, "local-fixture-password")
        yield c


@pytest.fixture
def owner(client):
    result = client.post("/api/v1/session/login", json={"password": "local-fixture-password"})
    client.headers["X-CSRF-Token"] = result.json()["csrf"]
    return client
