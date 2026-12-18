import json
import sqlite3
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, HttpUrl

from bot.core.captions import generate, units
from bot.core.db import Clock, connect, stamp, uid
from bot.media.pipeline import prepare_variant, receive
from bot.providers.buffer import media_issue
from bot.providers.fake import FakeAdapter


class DraftInput(BaseModel):
    brief: str = Field(default="", max_length=8000)
    caption: str = Field(default="", max_length=8000)
    language: Literal["en", "ur-Latn"] = "en"
    link: HttpUrl | None = None
    asset_id: str | None = None
    account_ids: list[str] = Field(min_length=1, max_length=4)
    variant: Literal["original", "square", "portrait", "vertical"] = "original"


class Prepare(BaseModel):
    version: int
    account_ids: list[str] = Field(min_length=1, max_length=4)


class TikTokChoices(BaseModel):
    privacy: Literal["private", "public", "friends"]
    comments: bool
    duet: bool
    stitch: bool
    commercial: bool


class Edit(BaseModel):
    version: int
    captions: dict[str, str] = Field(default_factory=dict)
    choices: dict[str, TikTokChoices] = Field(default_factory=dict)


def draft_row(db: sqlite3.Connection, draft_id: str, version: int | None = None) -> sqlite3.Row:
    row = db.execute("SELECT * FROM drafts WHERE id=?", (draft_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Draft unavailable.")
    if version is not None and version != row["version"]:
        raise HTTPException(409, "Draft changed. Reload the current version.")
    return row


def targets(db: sqlite3.Connection, ids: list[str]) -> list[sqlite3.Row]:
    rows = [db.execute("SELECT * FROM accounts WHERE id=?", (i,)).fetchone() for i in ids]
    if len(set(ids)) != len(ids) or not all(rows):
        raise HTTPException(422, "Choose distinct available destinations.")
    return rows


def template(row: sqlite3.Row, data: dict[str, Any], platform: str) -> str:
    caption = data["caption"].strip()
    if caption:
        return caption
    brief = row["brief"].strip()
    if not brief:
        return ""
    result = brief
    if data["link"]:
        call = (
            "Mazeed maloomat"
            if row["language"] == "ur-Latn"
            else "Project details"
            if platform == "LinkedIn"
            else "Learn more"
        )
        result += f"\n{call}: {data['link']}"
    return result


def describe(db: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
    data = json.loads(row["content_json"])
    previews = []
    for account in targets(db, data["account_ids"]):
        key = account["id"]
        media = data["media"]
        if account["provider"] in {"buffer", "linkedin"}:
            capabilities = json.loads(account["capabilities_json"])
            route, reason = capabilities["route"], capabilities["reason"]
            if account["platform"] in {"Instagram", "TikTok"} and not media:
                route, reason = "blocked", "This destination requires media."
            elif account["provider"] == "linkedin" and media and route == "automatic":
                if media["mime"] == "video/mp4":
                    if media["bytes"] < 75 * 1024 or media["duration_ms"] < 3000:
                        route, reason = (
                            "manual",
                            "LinkedIn requires a video of at least 3 seconds and 75 KB.",
                        )
                elif account["author_kind"] == "person":
                    route, reason = (
                        "manual",
                        "Member image readiness cannot be checked with this grant.",
                    )
                elif media["width"] * media["height"] >= 36152320:
                    route, reason = "manual", "This image exceeds LinkedIn's pixel limit."
            elif account["provider"] == "buffer" and media and route != "blocked":
                reason_for_export = media_issue(account["platform"], media)
                if reason_for_export:
                    route, reason = "manual", reason_for_export
        else:
            route, reason = FakeAdapter().validate(account, media["mime"] if media else None)
        text = data["captions"].get(key, "")
        limit = json.loads(account["capabilities_json"])["caption_limit"]
        blockers = []
        if key not in data["prepared"]:
            blockers.append("Prepare this destination.")
        if not text.strip():
            blockers.append("Supply a brief or caption.")
        count = units(text, account["platform"])
        if count > limit:
            blockers.append("Shorten the caption.")
        if route == "blocked":
            blockers.append(reason)
        if account["platform"] == "TikTok" and route == "automatic" and key not in data["choices"]:
            blockers.append("Select audience, interactions and commercial disclosure.")
        previews.append(
            {
                "account_id": key,
                "platform": account["platform"],
                "name": account["display_name"],
                "author_kind": account["author_kind"],
                "caption": text,
                "remaining": limit - count,
                "route": route,
                "reason": reason,
                "blockers": blockers,
                "choices": data["choices"].get(key),
            }
        )
    return {
        "id": row["id"],
        "brief": row["brief"],
        "language": row["language"],
        "version": row["version"],
        "media": data["media"],
        "upscaled": data["upscaled"],
        "caption_source": data.get("caption_source", "template"),
        "previews": previews,
        "preparation_id": data.get("preparation_id"),
        "status": "prepared" if data["prepared"] else "draft",
    }


def save(
    db: sqlite3.Connection, row: sqlite3.Row, data: dict[str, Any], clock: Clock
) -> dict[str, Any]:
    db.execute(
        "UPDATE drafts SET content_json=?, version=version+1, updated_at=? WHERE id=?",
        (json.dumps(data), stamp(clock()), row["id"]),
    )
    return describe(db, draft_row(db, row["id"]))


def composer(root: Path, clock: Clock) -> APIRouter:
    router = APIRouter(prefix="/api/v1")

    @router.post("/assets", status_code=201)
    def upload(file: UploadFile) -> dict[str, Any]:
        return receive(root, file.file)

    @router.get("/assets/{asset_id}/preview")
    def preview(asset_id: str) -> FileResponse:
        with connect(root) as db:
            row = db.execute(
                "SELECT * FROM assets WHERE id=? AND original_id IS NOT NULL", (asset_id,)
            ).fetchone()
            if not row:
                raise HTTPException(404, "Preview unavailable.")
            return FileResponse(root / "media" / row["private_path"], media_type=row["mime"])

    @router.post("/drafts", status_code=201)
    def create(body: DraftInput) -> dict[str, Any]:
        with connect(root) as db:
            targets(db, body.account_ids)
        media = prepare_variant(root, body.asset_id, body.variant) if body.asset_id else None
        draft_id = uid()
        with connect(root, write=True) as db:
            upscaled = False
            if media and media["variant"] != "original":
                original = db.execute(
                    "SELECT width,height FROM assets WHERE id=?", (body.asset_id,)
                ).fetchone()
                upscaled = (
                    min(media["width"] / original["width"], media["height"] / original["height"])
                    > 1
                )
            data = {
                "account_ids": body.account_ids,
                "caption": body.caption,
                "link": str(body.link or ""),
                "captions": {},
                "choices": {},
                "media": media,
                "prepared": [],
                "upscaled": upscaled,
            }
            db.execute(
                "INSERT INTO drafts VALUES (?,?,?,?,1,?,?)",
                (
                    draft_id,
                    body.brief,
                    body.language,
                    body.asset_id,
                    stamp(clock()),
                    json.dumps(data),
                ),
            )
            return describe(db, draft_row(db, draft_id))

    @router.get("/drafts")
    def list_drafts() -> list[dict[str, Any]]:
        with connect(root) as db:
            return [
                dict(row)
                for row in db.execute(
                    "SELECT id,brief,version,updated_at FROM drafts ORDER BY updated_at DESC"
                )
            ]

    @router.get("/drafts/{draft_id}")
    def read(draft_id: str) -> dict[str, Any]:
        with connect(root) as db:
            return describe(db, draft_row(db, draft_id))

    @router.post("/drafts/{draft_id}/prepare", status_code=202)
    def prepare(draft_id: str, body: Prepare) -> dict[str, Any]:
        with connect(root) as db:
            row = draft_row(db, draft_id, body.version)
            data = json.loads(row["content_json"])
            if set(body.account_ids) - set(data["account_ids"]):
                raise HTTPException(422, "Choose destinations in this draft.")
            selected = targets(db, body.account_ids)
        generated = (
            generate(row["brief"], row["language"], data["link"], selected)
            if not data["caption"].strip()
            else {}
        )
        data["caption_source"] = (
            "ollama" if generated else "owner" if data["caption"].strip() else "template"
        )
        with connect(root, write=True) as db:
            row = draft_row(db, draft_id, body.version)
            for account in selected:
                key = account["id"]
                data["captions"][key] = generated.get(key, template(row, data, account["platform"]))
                if key not in data["prepared"]:
                    data["prepared"].append(key)
            data["preparation_id"] = uid()
            return save(db, row, data, clock)

    @router.patch("/drafts/{draft_id}")
    def edit(draft_id: str, body: Edit) -> dict[str, Any]:
        with connect(root, write=True) as db:
            row = draft_row(db, draft_id, body.version)
            data = json.loads(row["content_json"])
            if (body.captions.keys() | body.choices.keys()) - set(data["account_ids"]):
                raise HTTPException(422, "Choose destinations in this draft.")
            if any(len(t) > 65000 for t in body.captions.values()):
                raise HTTPException(422, "Caption exceeds the local limit.")
            for account in targets(db, list(body.choices)):
                if account["platform"] != "TikTok":
                    raise HTTPException(422, "These choices apply only to TikTok.")
            data["choices"].update({key: value.model_dump() for key, value in body.choices.items()})
            data["captions"].update(body.captions)
            return save(db, row, data, clock)

    return router
