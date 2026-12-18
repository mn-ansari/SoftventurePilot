"""Only a separate, explicit upload can reuse a verified campaign's fixed copy."""

import json
import sqlite3
from datetime import timedelta
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from apps.api.composer import targets
from apps.api.publishing import Approval, Key, approve_revision, once, revision
from bot.core.db import Clock, connect, save_setting, setting, stamp, uid
from bot.media.pipeline import metadata


class Enable(BaseModel, extra="forbid"):
    revision_id: str
    account_ids: list[str] = Field(min_length=1, max_length=4)
    delay_minutes: int = Field(ge=0, le=1440)
    verified: Literal[True]


class Invoke(BaseModel, extra="forbid"):
    profile_id: str
    asset_id: str
    rights_and_content_checked: Literal[True]


def eligible(db: sqlite3.Connection, account: sqlite3.Row, target: dict[str, Any]) -> None:
    cap = json.loads(account["capabilities_json"])
    if (
        account["platform"] == "TikTok"
        or cap["route"] != "automatic"
        or target["route"] != "automatic"
        or any(account[k] != v for k, v in target["identity"].items())
        or cap.get("org") != target["organization_id"]
        or cap.get("service_id") != target["service_id"]
        or db.execute(
            "SELECT 1 FROM deliveries WHERE account_id=? AND state IN ('uncertain','submitted')",
            (account["id"],),
        ).fetchone()
    ):
        raise HTTPException(409, "Review the destination, permissions and outstanding posts first.")


def profiles(root: Path, clock: Clock, mode: str) -> APIRouter:
    router = APIRouter(prefix="/api/v1")

    @router.get("/settings/profile")
    def read() -> dict[str, Any]:
        with connect(root) as db:
            return {
                "profile": setting(db, "profile"),
                "limits": setting(db, "buffer_limits"),
                "heartbeat": setting(db, "heartbeat"),
                "restore_review": bool(setting(db, "restore_review")),
            }

    @router.delete("/settings/profile")
    def disable() -> dict[str, bool]:
        with connect(root, write=True) as db:
            save_setting(db, "profile", None)
            return {"enabled": False}

    @router.post("/settings/profile")
    def enable(body: Enable) -> dict[str, Any]:
        with connect(root, write=True) as db:
            result = revision(db, body.revision_id)
            row = db.execute("SELECT * FROM revisions WHERE id=?", (body.revision_id,)).fetchone()
            snapshot = json.loads(row["snapshot_json"])
            successes = {d["account_id"] for d in result["deliveries"] if d["state"] == "published"}
            if (
                result["mode"] != mode
                or snapshot.get("profile_id")
                or set(body.account_ids) - successes
            ):
                raise HTTPException(
                    409, "Verify a reviewed, successfully published sample for every selection."
                )
            selected = {}
            for account in targets(db, body.account_ids):
                aid = account["id"]
                target = snapshot["targets"][aid]
                eligible(db, account, target)
                media = target["media"]
                if not media or media["variant"] != "original":
                    raise HTTPException(422, "Use a sample in original proportions.")
                selected[aid] = target
            profile = {
                "id": uid(),
                "accounts": selected,
                "mime": media["mime"],
                "delay_minutes": body.delay_minutes,
                "revision_id": body.revision_id,
                "approved_at": stamp(clock()),
            }
            save_setting(db, "profile", profile)
            return profile

    @router.post("/profile/publish", status_code=202)
    def publish(body: Invoke, key: Key) -> dict[str, Any]:
        moment = clock()
        with connect(root, write=True) as db:

            def action() -> dict[str, Any]:
                profile = setting(db, "profile")
                if (
                    not isinstance(profile, dict)
                    or profile["id"] != body.profile_id
                    or setting(db, "paused") is not False
                ):
                    raise HTTPException(409, "Dispatch paused or profile changed. Review settings.")
                selected = profile["accounts"]
                ids = list(selected)
                for account in targets(db, ids):
                    eligible(db, account, selected[account["id"]])
                asset = db.execute(
                    "SELECT * FROM assets WHERE original_id=? AND variant='original'",
                    (body.asset_id,),
                ).fetchone()
                if not asset or asset["mime"] != profile["mime"]:
                    raise HTTPException(422, "Upload the approved media type or use Composer.")
                original = db.execute(
                    "SELECT language FROM drafts WHERE id=(SELECT draft_id FROM revisions WHERE id=?)",
                    (profile["revision_id"],),
                ).fetchone()
                draft_id = uid()
                data = {
                    "account_ids": ids,
                    "caption": "",
                    "link": "",
                    "captions": {i: selected[i]["caption"] for i in ids},
                    "choices": {},
                    "media": metadata(asset),
                    "prepared": ids,
                    "upscaled": False,
                }
                db.execute(
                    "INSERT INTO drafts VALUES (?,?,?,?,1,?,?)",
                    (
                        draft_id,
                        "Profile upload",
                        original["language"],
                        body.asset_id,
                        stamp(moment),
                        json.dumps(data),
                    ),
                )
                due = moment + timedelta(minutes=profile["delay_minutes"])
                approval = Approval(
                    version=1, account_ids=ids, scheduled_at=due if due > moment else None
                )
                return approve_revision(db, root, mode, draft_id, approval, moment, profile["id"])

            return once(db, key, "profile/publish", body, moment, action)

    return router
