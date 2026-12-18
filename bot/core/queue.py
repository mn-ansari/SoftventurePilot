import json
import sqlite3
from datetime import timedelta
from pathlib import Path
from typing import Any

from bot.core.db import Clock, connect, now, save_setting, setting, stamp, uid
from bot.media.pipeline import digest
from bot.providers.fake import FakeAdapter


def details(db: sqlite3.Connection, delivery_id: str) -> tuple[sqlite3.Row, dict[str, Any]]:
    row = db.execute(
        "SELECT d.*, r.snapshot_json,r.mode,r.due_at FROM deliveries d "
        "JOIN revisions r ON r.id=d.revision_id WHERE d.id=?",
        (delivery_id,),
    ).fetchone()
    if not row:
        raise KeyError(delivery_id)
    return row, json.loads(row["snapshot_json"])["targets"][row["account_id"]]


def checked_file(root: Path, media: dict[str, Any]) -> Path | None:
    path = root / "media" / media["sha256"]
    if not path.is_file() or digest(path) != media["sha256"]:
        return None
    return path


def transition(
    db: sqlite3.Connection, delivery_id: str, state: str, at: str, error: str | None = None
) -> None:
    db.execute(
        "UPDATE deliveries SET state=?,error_code=?,updated_at=?,lease_until=NULL WHERE id=?",
        (state, error, at, delivery_id),
    )


def claim(root: Path, clock: Clock, mode: str = "simulation") -> tuple[str, str] | None:
    moment = clock()
    at = stamp(moment)
    with connect(root, write=True) as db:
        save_setting(db, "heartbeat", at)
        for stale in db.execute(
            "SELECT id,state FROM deliveries WHERE state IN ('uploading','submitting') AND lease_until<=?",
            (at,),
        ).fetchall():
            state = "uncertain" if stale["state"] == "submitting" else "queued"
            transition(
                db, stale["id"], state, at, "check_publication" if state == "uncertain" else None
            )
            db.execute(
                "UPDATE attempts SET ended_at=?,outcome=? WHERE delivery_id=? AND ended_at IS NULL",
                (at, state, stale["id"]),
            )
        if setting(db, "paused") is not False:
            return None
        row = db.execute(
            "SELECT d.id,r.due_at FROM deliveries d JOIN revisions r ON r.id=d.revision_id "
            "WHERE d.state IN ('queued','retry_wait') AND d.next_run_at<=? AND r.mode=? "
            "ORDER BY d.next_run_at,d.rowid LIMIT 1",
            (at, mode),
        ).fetchone()
        if not row:
            return None
        delivery_id = row["id"]
        attempted = db.execute(
            "SELECT 1 FROM attempts WHERE delivery_id=? LIMIT 1", (delivery_id,)
        ).fetchone()
        attempt = uid()
        if not attempted and row["due_at"] < stamp(moment - timedelta(minutes=15)):
            transition(db, delivery_id, "needs_action", at, "missed_schedule")
            return delivery_id, ""
        db.execute(
            "UPDATE deliveries SET state='uploading',lease_until=?,updated_at=? WHERE id=? AND state IN ('queued','retry_wait')",
            (stamp(moment + timedelta(minutes=5)), at, delivery_id),
        )
        db.execute(
            "INSERT INTO attempts(id,delivery_id,phase,started_at) VALUES (?,?,'uploading',?)",
            (attempt, delivery_id, at),
        )
        return delivery_id, attempt


def finish(
    db: sqlite3.Connection,
    delivery_id: str,
    attempt: str,
    state: str,
    at: str,
    error: str | None = None,
    *,
    detail: str | None = None,
) -> None:
    transition(db, delivery_id, state, at, error)
    db.execute(
        "UPDATE attempts SET ended_at=?,outcome=?,safe_detail=? WHERE id=?",
        (at, state, detail or error, attempt),
    )


def dispatch(
    root: Path, delivery_id: str, attempt: str, clock: Clock, adapter: FakeAdapter
) -> None:
    with connect(root) as db:
        row, target = details(db, delivery_id)
    media = target["media"]
    intact = not media or checked_file(root, media) is not None
    with connect(root, write=True) as db:
        row, target = details(db, delivery_id)
        held = db.execute(
            "SELECT 1 FROM attempts WHERE id=? AND ended_at IS NULL", (attempt,)
        ).fetchone()
        if row["state"] != "uploading" or not held:
            return
        at = stamp(clock())
        if setting(db, "paused") is not False:
            finish(db, delivery_id, attempt, "queued", at)
            return
        account = db.execute("SELECT * FROM accounts WHERE id=?", (row["account_id"],)).fetchone()
        identity = target["identity"]
        if (
            not intact
            or not account
            or any(account[key] != value for key, value in identity.items())
        ):
            finish(db, delivery_id, attempt, "needs_action", at, "approval_changed")
            return
        route, _ = adapter.validate(account, media["mime"] if media else None)
        if route != target["route"] or route != "automatic":
            finish(db, delivery_id, attempt, "needs_action", at, "permission_changed")
            return
        if media:
            # This adapter creates a deterministic local reference and performs no I/O.
            remote_asset = adapter.upload(media["sha256"])
            db.execute(
                "INSERT INTO uploads VALUES (?,?,?,?,?,'ready',NULL)",
                (uid(), "fake", identity["external_id"], media["id"], remote_asset),
            )
        db.execute(
            "UPDATE deliveries SET state='submitting',updated_at=? WHERE id=?", (at, delivery_id)
        )
        db.execute("UPDATE attempts SET phase='submitting' WHERE id=?", (attempt,))
    try:
        remote = adapter.submit(delivery_id)
    except (TimeoutError, ConnectionError):
        with connect(root, write=True) as db:
            finish(db, delivery_id, attempt, "uncertain", stamp(clock()), "check_publication")
        return
    with connect(root, write=True) as db:
        db.execute("UPDATE deliveries SET remote_id=? WHERE id=?", (remote, delivery_id))
        finish(db, delivery_id, attempt, "submitted", stamp(clock()))


def tick(root: Path, clock: Clock = now, adapter: FakeAdapter | None = None) -> None:
    provider = adapter or FakeAdapter()
    for _ in range(32):
        work = claim(root, clock)
        if not work:
            break
        if work[1]:
            dispatch(root, *work, clock, provider)
    with connect(root) as db:
        submitted = db.execute(
            "SELECT d.id,d.remote_id FROM deliveries d JOIN revisions r ON r.id=d.revision_id "
            "WHERE d.state='submitted' AND r.mode='simulation'"
        ).fetchall()
    for row in submitted:
        if provider.lookup(row["remote_id"]):
            with connect(root, write=True) as db:
                db.execute(
                    "UPDATE deliveries SET state='published',updated_at=? WHERE id=? AND state='submitted'",
                    (stamp(clock()), row["id"]),
                )
