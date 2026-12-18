from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from io import BytesIO
from zipfile import ZipFile

from bot.core.db import connect
from bot.core.queue import claim, tick
from bot.providers.fake import FakeAdapter

P = "/api/v1"


def prepare(owner, ids):
    row = owner.post(P + "/drafts", json={"account_ids": ids, "brief": "Book a visit"}).json()
    path = P + "/drafts/" + row["id"]
    prepared = owner.post(path + "/prepare", json={"version": 1, "account_ids": ids}).json()
    return path, {
        "version": prepared["version"],
        "account_ids": ids,
        "scheduled_at": "2027-01-15T19:00:00+05:00",
    }


def test_approval_claim_restart_and_export(owner, tmp_path, moment):
    accounts = owner.get(P + "/accounts").json()
    ids = [accounts[0]["id"], accounts[3]["id"]]
    path, body = prepare(owner, ids)
    headers = {"Idempotency-Key": "click"}

    def click():
        return owner.post(path + "/approve", json=body, headers=headers)

    assert click().status_code == 422
    body["allow_manual_export"] = [ids[1]]
    with ThreadPoolExecutor(2) as pool:
        responses = list(pool.map(lambda _: click(), range(2)))
    assert all(r.status_code == 202 for r in responses)
    approved = responses[0].json()
    assert responses[1].json() == approved
    assert (
        owner.post(
            path + "/approve", json={**body, "scheduled_at": None}, headers=headers
        ).status_code
        == 409
    )
    owner.post(P + "/settings/pause", json={"paused": False})
    assert claim(tmp_path, lambda: moment[0]) is None
    moment[0] += timedelta(hours=1)
    with ThreadPoolExecutor(2) as pool:
        claims = list(pool.map(lambda _: claim(tmp_path, lambda: moment[0]), range(2)))
    assert sum(c is not None for c in claims) == 1
    # The worker restarts after claiming, before persisting submission intent.
    moment[0] += timedelta(minutes=6)
    tick(tmp_path, lambda: moment[0])
    rev = P + "/revisions/" + approved["revision_id"]
    result = owner.get(rev).json()
    assert result["state"] == "partial" and [r["state"] for r in result["deliveries"]] == [
        "published",
        "needs_action",
    ]
    published, manual = [P + "/deliveries/" + i for i in approved["delivery_ids"]]
    assert owner.get(published + "/export").status_code == 409
    pack = ZipFile(BytesIO(owner.get(manual + "/export").content))
    assert "organization" in pack.read("destination.txt").decode()
    assert owner.post(manual + "/confirm", json={}).json()["state"] == "confirmed_manual"
    assert (
        owner.post(
            published + "/retry", json={"reason": "again"}, headers={"Idempotency-Key": "retry"}
        ).status_code
        == 409
    )
    assert owner.patch(path, json={"version": 2, "captions": {ids[0]: "Changed later"}}).is_success
    assert owner.get(rev).json()["deliveries"][0]["caption"] == "Book a visit"
    assert (
        owner.post(
            path + "/approve",
            json={**body, "version": 3, "scheduled_at": None},
            headers={"Idempotency-Key": "new"},
        ).status_code
        == 409
    )


def test_missed_and_uncertain(owner, tmp_path, moment):
    ids = [owner.get(P + "/accounts").json()[0]["id"]]
    owner.post(P + "/settings/pause", json={"paused": False})

    def approve(key):
        path, body = prepare(owner, ids)
        res = owner.post(
            path + "/approve", json={**body, "scheduled_at": None}, headers={"Idempotency-Key": key}
        )
        return res.json()["revision_id"]

    late = approve("late")
    moment[0] += timedelta(minutes=40)
    tick(tmp_path, lambda: moment[0])
    assert (
        owner.get(P + "/revisions/" + late).json()["deliveries"][0]["error_code"]
        == "missed_schedule"
    )

    class Lost(FakeAdapter):
        calls = 0

        def submit(self, delivery_id):
            self.calls += 1
            raise TimeoutError()

    adapter = Lost()
    rev = approve("lost")
    tick(tmp_path, lambda: moment[0], adapter)
    moment[0] += timedelta(hours=1)
    tick(tmp_path, lambda: moment[0], adapter)
    assert adapter.calls == 1 and owner.get(P + "/revisions/" + rev).json()["state"] == "uncertain"


def test_cancel_and_identity(owner, tmp_path, moment):
    ids = [owner.get(P + "/accounts").json()[0]["id"]]
    path, body = prepare(owner, ids)
    body["scheduled_at"] = None
    first = owner.post(path + "/approve", json=body, headers={"Idempotency-Key": "1"}).json()
    assert owner.post(P + "/deliveries/" + first["delivery_ids"][0] + "/cancel").is_success
    owner.patch(path, json={"version": 2, "captions": {ids[0]: "Changed"}})
    new = owner.post(
        path + "/approve", json={**body, "version": 3}, headers={"Idempotency-Key": "2"}
    ).json()
    with connect(tmp_path, write=True) as db:
        db.execute("UPDATE accounts SET external_id='changed' WHERE id=?", ids)
    tick(tmp_path, lambda: moment[0])
    assert owner.get(P + "/revisions/" + new["revision_id"]).json()["state"] == "queued"
    owner.post(P + "/settings/pause", json={"paused": False})
    tick(tmp_path, lambda: moment[0])
    assert (
        owner.get(P + "/revisions/" + new["revision_id"]).json()["deliveries"][0]["error_code"]
        == "approval_changed"
    )
