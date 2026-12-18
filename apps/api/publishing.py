import hashlib
import json
import sqlite3
import tempfile
import zipfile
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import FileResponse
from pydantic import AwareDatetime, BaseModel, Field, HttpUrl
from starlette.background import BackgroundTask

from apps.api.composer import describe, draft_row, targets
from bot.core.db import Clock, connect, stamp, uid
from bot.core.queue import checked_file, details, transition

Key = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)]


class Approval(BaseModel):
    version: int
    account_ids: list[str] = Field(min_length=1, max_length=4)
    scheduled_at: AwareDatetime | None
    timezone: Literal["Asia/Karachi"] = "Asia/Karachi"
    allow_manual_export: list[str] = Field(default_factory=list)


class Retry(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


class Confirm(BaseModel):
    permalink: HttpUrl | None = None


def once(
    db: sqlite3.Connection,
    key: str,
    operation: str,
    body: BaseModel,
    moment: datetime,
    action: Callable[[], dict[str, Any]],
) -> dict[str, Any]:
    encoded = json.dumps([operation, body.model_dump(mode="json")], sort_keys=True)
    fingerprint = hashlib.sha256(encoded.encode()).hexdigest()
    previous = db.execute("SELECT * FROM requests WHERE idempotency_key=?", (key,)).fetchone()
    if previous:
        if previous["body_hash"] != fingerprint:
            raise HTTPException(409, "This request key was already used for a different action.")
        return json.loads(previous["result_json"])
    result = action()
    db.execute(
        "INSERT INTO requests VALUES (?,?,?,?)",
        (key, fingerprint, json.dumps(result), stamp(moment)),
    )
    return result


def revision(db: sqlite3.Connection, revision_id: str) -> dict[str, Any]:
    row = db.execute("SELECT * FROM revisions WHERE id=?", (revision_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Revision unavailable.")
    snapshot = json.loads(row["snapshot_json"])
    deliveries = []
    for item in db.execute(
        "SELECT * FROM deliveries WHERE revision_id=? ORDER BY rowid", (revision_id,)
    ):
        target = snapshot["targets"][item["account_id"]]
        deliveries.append(
            {
                **{
                    k: item[k]
                    for k in ("id", "account_id", "state", "updated_at", "error_code", "permalink")
                },
                "identity": target["identity"],
                "caption": target["caption"],
                "route": target["route"],
                "profile_eligible": bool(
                    target["media"]
                    and target["media"]["variant"] == "original"
                    and target["identity"]["platform"] != "TikTok"
                    and item["state"] == "published"
                    and target["route"] == "automatic"
                ),
                "next_run_at": item["next_run_at"],
                "remote_id": item["remote_id"],
                "can_export": item["state"] == "needs_action"
                and not item["remote_id"]
                and item["error_code"]
                not in {"manual_export", "approval_changed", "permission_changed"},
                "exportable": item["state"] == "needs_action"
                and item["error_code"] == "manual_export",
                "retryable": item["state"] == "failed" and item["error_code"] == "safe_rejection",
                "cancellable": not item["remote_id"]
                and item["state"]
                in {"queued", "uploading", "failed", "retry_wait", "needs_action"},
                "attempts": [
                    dict(a)
                    for a in db.execute(
                        "SELECT phase,started_at,ended_at,outcome,safe_detail FROM attempts WHERE delivery_id=? ORDER BY started_at",
                        (item["id"],),
                    )
                ],
            }
        )
    states = {d["state"] for d in deliveries}
    return {
        "id": revision_id,
        "due_at": row["due_at"],
        "approved_at": row["approved_at"],
        "brief": snapshot["brief"],
        "draft_id": row["draft_id"],
        "profile_id": snapshot.get("profile_id"),
        "version": row["version"],
        "mode": row["mode"],
        "state": states.pop() if len(states) == 1 else "partial",
        "deliveries": deliveries,
    }


def approve_revision(
    db: sqlite3.Connection,
    root: Path,
    mode: str,
    draft_id: str,
    body: Approval,
    moment: datetime,
    profile_id: str | None = None,
) -> dict[str, Any]:
    row = draft_row(db, draft_id, body.version)
    if body.scheduled_at and body.scheduled_at <= moment:
        raise HTTPException(422, "Choose a future time.")
    due = stamp(body.scheduled_at or moment)
    draft = describe(db, row)
    previews = {p["account_id"]: p for p in draft["previews"]}
    if set(body.account_ids) - previews.keys() or set(body.allow_manual_export) - set(
        body.account_ids
    ):
        raise HTTPException(422, "Choose destinations in this draft.")
    media = draft["media"]
    if media and not checked_file(root, media):
        raise HTTPException(409, "Media changed. Prepare a new preview.")
    snapshot: dict[str, Any] = {
        "brief": row["brief"],
        "profile_id": profile_id,
        "due_at": due,
        "timezone": body.timezone,
        "targets": {},
    }
    for account in targets(db, body.account_ids):
        aid = account["id"]
        preview = previews[aid]
        if account["provider"] not in ({"buffer", "linkedin"} if mode == "buffer" else {"fake"}):
            raise HTTPException(409, "Destination belongs to a different publishing mode.")
        if preview["blockers"] or (
            preview["route"] == "manual" and aid not in body.allow_manual_export
        ):
            raise HTTPException(
                422, "Resolve preview blockers and explicitly approve manual exports."
            )
        overlap = db.execute(
            "SELECT 1 FROM deliveries d JOIN revisions r ON r.id=d.revision_id "
            "WHERE r.draft_id=? AND d.account_id=? AND d.state!='cancelled'",
            (draft_id, aid),
        ).fetchone()
        if overlap:
            raise HTTPException(
                409,
                "This destination already has an approved delivery. Cancel eligible work before reapproval.",
            )
        identity = {
            k: account[k]
            for k in (
                "id",
                "provider",
                "platform",
                "external_id",
                "author_kind",
                "display_name",
            )
        }
        snapshot["targets"][aid] = {
            "organization_id": json.loads(account["capabilities_json"]).get("org"),
            "service_id": json.loads(account["capabilities_json"]).get("service_id"),
            "identity": identity,
            "caption": preview["caption"],
            "media": media,
            "choices": preview["choices"],
            "route": preview["route"],
        }
    rev = uid()
    if db.execute(
        "SELECT 1 FROM revisions WHERE draft_id=? AND version=?",
        (draft_id, body.version),
    ).fetchone():
        raise HTTPException(409, "This version was already approved.")
    db.execute(
        "INSERT INTO revisions VALUES (?,?,?,?,?,?,?,?)",
        (
            rev,
            draft_id,
            body.version,
            json.dumps(snapshot),
            stamp(moment),
            due,
            body.timezone,
            mode,
        ),
    )
    ids = []
    for aid, target in snapshot["targets"].items():
        delivery = uid()
        ids.append(delivery)
        manual = target["route"] == "manual"
        db.execute(
            "INSERT INTO deliveries(id,revision_id,account_id,state,next_run_at,error_code,updated_at) VALUES (?,?,?,?,?,?,?)",
            (
                delivery,
                rev,
                aid,
                "needs_action" if manual else "queued",
                due,
                "manual_export" if manual else None,
                stamp(moment),
            ),
        )
    return {"revision_id": rev, "delivery_ids": ids}


class Reconcile(BaseModel):
    outcome: Literal["found", "absent"]
    permalink: HttpUrl | None = None


def publishing(root: Path, clock: Clock, mode: str) -> APIRouter:
    router = APIRouter(prefix="/api/v1")

    @router.post("/drafts/{draft_id}/approve", status_code=202)
    def approve(draft_id: str, body: Approval, key: Key) -> dict[str, Any]:
        moment = clock()
        with connect(root, write=True) as db:

            def action() -> dict[str, Any]:
                return approve_revision(db, root, mode, draft_id, body, moment)

            return once(db, key, "approve/" + draft_id, body, moment, action)

    @router.get("/revisions/{revision_id}")
    def get_revision(revision_id: str) -> dict[str, Any]:
        with connect(root) as db:
            return revision(db, revision_id)

    @router.get("/revisions")
    def history() -> list[dict[str, Any]]:
        with connect(root) as db:
            return [
                revision(db, row[0])
                for row in db.execute(
                    "SELECT id FROM revisions ORDER BY approved_at DESC,rowid DESC"
                )
            ]

    def get_delivery(
        db: sqlite3.Connection, delivery_id: str
    ) -> tuple[sqlite3.Row, dict[str, Any]]:
        try:
            return details(db, delivery_id)
        except KeyError:
            raise HTTPException(404, "Delivery unavailable.") from None

    @router.post("/deliveries/{delivery_id}/cancel")
    def cancel(delivery_id: str) -> dict[str, str]:
        with connect(root, write=True) as db:
            row, _ = get_delivery(db, delivery_id)
            if row["remote_id"] or row["state"] not in {
                "queued",
                "retry_wait",
                "needs_action",
                "failed",
                "uploading",
            }:
                raise HTTPException(409, "Only unsent work can be cancelled.")
            at = stamp(clock())
            transition(db, delivery_id, "cancelled", at)
            db.execute(
                "UPDATE attempts SET ended_at=?,outcome='cancelled' WHERE delivery_id=? AND ended_at IS NULL",
                (at, delivery_id),
            )
            db.execute(
                "UPDATE drafts SET version=version+1,updated_at=? WHERE id=(SELECT draft_id FROM revisions WHERE id=?)",
                (at, row["revision_id"]),
            )
            return {"state": "cancelled"}

    @router.post("/deliveries/{delivery_id}/retry")
    def retry(delivery_id: str, body: Retry, key: Key) -> dict[str, Any]:
        moment = clock()
        with connect(root, write=True) as db:

            def action() -> dict[str, Any]:
                row, _ = get_delivery(db, delivery_id)
                if row["state"] != "failed" or row["error_code"] != "safe_rejection":
                    raise HTTPException(409, "This delivery cannot be safely retried.")
                transition(db, delivery_id, "queued", stamp(moment))
                db.execute(
                    "UPDATE deliveries SET next_run_at=? WHERE id=?", (stamp(moment), delivery_id)
                )
                return {"state": "queued"}

            return once(db, key, "retry/" + delivery_id, body, moment, action)

    @router.get("/deliveries/{delivery_id}/export")
    def export(delivery_id: str) -> FileResponse:
        with connect(root) as db:
            row, target = get_delivery(db, delivery_id)
        if row["state"] != "needs_action" or row["error_code"] != "manual_export":
            raise HTTPException(409, "Export requires an approved manual destination.")
        media = target["media"]
        path = checked_file(root, media) if media else None
        if media and not path:
            raise HTTPException(409, "Approved media changed.")
        who = target["identity"]
        with tempfile.NamedTemporaryFile(suffix=".zip", dir=root, delete=False) as tmp:
            archive = Path(tmp.name)
        try:
            with zipfile.ZipFile(archive, "w") as bundle:
                bundle.writestr("caption.txt", target["caption"])
                bundle.writestr(
                    "destination.txt",
                    f"Mode: {row['mode']}. Manual destination: {who['platform']} / {who['display_name']} ({who['author_kind']}).\nAccount: {who['external_id']}\nScheduled UTC: {row['due_at']}\nVerify the destination before posting.",
                )
                if path:
                    bundle.write(path, "media.mp4" if media["mime"] == "video/mp4" else "media.jpg")
        except BaseException:
            archive.unlink(missing_ok=True)
            raise
        return FileResponse(
            archive,
            filename="manual-post.zip",
            media_type="application/zip",
            background=BackgroundTask(archive.unlink, missing_ok=True),
        )

    @router.post("/deliveries/{delivery_id}/confirm")
    def confirm(delivery_id: str, body: Confirm) -> dict[str, str]:
        with connect(root, write=True) as db:
            row, _ = get_delivery(db, delivery_id)
            if row["state"] != "needs_action" or row["error_code"] not in {
                "manual_export",
                "finish_on_phone",
            }:
                raise HTTPException(409, "Only a pending manual action can be confirmed.")
            transition(db, delivery_id, "confirmed_manual", stamp(clock()))
            db.execute(
                "UPDATE deliveries SET permalink=? WHERE id=?",
                (str(body.permalink) if body.permalink else None, delivery_id),
            )
            return {"state": "confirmed_manual"}

    @router.post("/deliveries/{delivery_id}/manual")
    def manual(delivery_id: str) -> dict[str, str]:
        with connect(root, write=True) as db:
            row, target = get_delivery(db, delivery_id)
            if (
                row["state"] != "needs_action"
                or row["remote_id"]
                or row["error_code"] in {"approval_changed", "permission_changed"}
            ):
                raise HTTPException(409, "Review and reapprove this destination.")
            if target["media"] and not checked_file(root, target["media"]):
                raise HTTPException(409, "Approved media changed.")
            transition(db, delivery_id, "needs_action", stamp(clock()), "manual_export")
            return {"state": "needs_action"}

    @router.post("/deliveries/{delivery_id}/reconcile")
    def reconcile(delivery_id: str, body: Reconcile) -> dict[str, str]:
        with connect(root, write=True) as db:
            row, _ = get_delivery(db, delivery_id)
            if row["state"] not in {"uncertain", "submitted"}:
                raise HTTPException(409, "This delivery is not awaiting verification.")
            at = stamp(clock())
            if body.outcome == "found":
                if not body.permalink:
                    raise HTTPException(422, "Record the matching publication link.")
                state = "confirmed_manual"
                db.execute(
                    "UPDATE deliveries SET permalink=? WHERE id=?",
                    (str(body.permalink), delivery_id),
                )
            else:
                if row["state"] == "submitted" or row["remote_id"]:
                    raise HTTPException(
                        409, "Check the provider queue before resolving an accepted post."
                    )
                state = "cancelled"
                db.execute(
                    "UPDATE drafts SET version=version+1,updated_at=? WHERE id=(SELECT draft_id FROM revisions WHERE id=?)",
                    (at, row["revision_id"]),
                )
            transition(db, delivery_id, state, at)
            db.execute(
                "INSERT INTO attempts(id,delivery_id,phase,started_at,ended_at,outcome) VALUES (?,?,'owner_review',?,?,?)",
                (uid(), delivery_id, at, at, body.outcome),
            )
            return {"state": state}

    return router
