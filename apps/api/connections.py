"""Owner-managed connections. Only references and reviewed identities enter SQLite."""

import json
import sqlite3
from pathlib import Path
from typing import Any

import keyring
from fastapi import APIRouter, HTTPException
from keyring.errors import KeyringError, PasswordDeleteError
from pydantic import BaseModel, Field, SecretStr

from bot.core.db import Clock, connect, save_setting, setting, stamp, uid
from bot.providers.buffer import BufferError, Channel
from bot.providers.connection import PLATFORMS, SERVICE, BufferConfig, bind, sync_channels
from bot.providers.quota import monitor


class Access(BaseModel, extra="forbid"):
    key: SecretStr = Field(min_length=1, max_length=4096)


class Organization(BaseModel, extra="forbid"):
    org: str = Field(min_length=1, max_length=200)
    generation: str = Field(min_length=1)


class Selection(Organization):
    channels: list[str] = Field(min_length=1, max_length=3)
    consent: bool
    review: str


def paused(db: sqlite3.Connection) -> None:
    if setting(db, "paused") is not True:
        raise HTTPException(409, "Pause dispatch before changing connections.")


def saved(db: sqlite3.Connection, generation: str) -> dict[str, Any]:
    value = setting(db, "connection")
    if not isinstance(value, dict) or value["generation"] != generation:
        raise HTTPException(409, "Connection changed. Reload this page.")
    return value


def available_orgs(db: sqlite3.Connection, orgs: list[dict[str, str]]) -> list[dict[str, str]]:
    binding = setting(db, "binding")
    return [o for o in orgs if not isinstance(binding, dict) or binding["org"] == o["id"]]


def safe_failure(exc: BufferError) -> HTTPException:
    if exc.code == "quota_wait":
        return HTTPException(
            429,
            "Buffer request limit reached. Wait before trying again.",
            headers={"Retry-After": str(exc.retry_after)},
        )
    if exc.code in {"missing_keyring_entry", "permission_denied"}:
        return HTTPException(
            403, "Check the saved Buffer key, its permissions and your access to this organization."
        )
    return HTTPException(
        503, "Could not verify Buffer access. Check the key, scopes and connection."
    )


def public_channel(channel: Channel) -> dict[str, Any]:
    route, reason = channel.capability()
    return {
        "id": channel.id,
        "platform": PLATFORMS[channel.service],
        "name": channel.displayName or channel.name,
        "kind": channel.type,
        "service_id": channel.serviceId,
        "route": route,
        "reason": reason,
    }


def forget(ref: str) -> None:
    try:
        keyring.delete_password(SERVICE, ref)
    except PasswordDeleteError:
        if keyring.get_password(SERVICE, ref):
            raise


def connections(root: Path, clock: Clock) -> APIRouter:
    router = APIRouter(prefix="/api/v1/connections")

    @router.get("")
    def status() -> dict[str, Any]:
        with connect(root) as db:
            data = setting(db, "connection")
            result: dict[str, Any] = {
                "connected": isinstance(data, dict),
                "heartbeat": setting(db, "heartbeat"),
                "paused": setting(db, "paused"),
                "profile": bool(setting(db, "profile")),
            }
            if isinstance(data, dict):
                result.update({k: data[k] for k in ("org", "orgs", "channels", "generation")})
            return result

    @router.post("/buffer")
    def authorize(body: Access) -> dict[str, Any]:
        token = body.key.get_secret_value().strip()
        if not token or not token.isascii() or not token.isprintable() or " " in token:
            raise HTTPException(422, "Enter a Buffer API key.")
        with connect(root) as db:
            paused(db)
            if setting(db, "connection"):
                raise HTTPException(409, "Disconnect the current key before replacing it.")
        reference = "desk-" + uid()
        try:
            with BufferConfig("", reference, ()).authorized(token) as adapter:
                monitor(adapter, root, clock)
                discovered = adapter.organizations()
        except BufferError as exc:
            raise safe_failure(exc) from None
        with connect(root, write=True) as db:
            paused(db)
            if setting(db, "connection"):
                raise HTTPException(409, "Another tab connected a key. Refresh the page.")
            orgs = available_orgs(db, discovered)
            if not orgs:
                raise HTTPException(
                    409,
                    "This key has no eligible organization. Reconnect the original organization for an existing desk.",
                )
            try:
                keyring.set_password(SERVICE, reference, token)
            except KeyringError:
                raise HTTPException(503, "Unlock the operating system keyring and retry.") from None
            save_setting(
                db,
                "connection",
                {"ref": reference, "orgs": orgs, "org": "", "channels": [], "generation": uid()},
            )
        return status()

    def discover(body: Organization) -> tuple[dict[str, Any], list[Channel]]:
        with connect(root) as db:
            data = saved(db, body.generation)
            if body.org not in {o["id"] for o in data["orgs"]} or data["org"] not in ("", body.org):
                raise HTTPException(422, "Choose the connected Buffer organization.")
        config = BufferConfig(body.org, data["ref"], ())
        try:
            with config.adapter() as adapter:
                monitor(adapter, root, clock)
                channels = adapter.discover()
        except BufferError as exc:
            raise safe_failure(exc) from None
        return data, channels

    @router.post("/discover")
    def find(body: Organization) -> dict[str, Any]:
        _, channels = discover(body)
        choices = [public_channel(c) for c in channels]
        review = uid()
        with connect(root, write=True) as db:
            saved(db, body.generation)
            save_setting(db, "channel_review", {"id": review, "org": body.org, "choices": choices})
        return {"channels": choices, "review": review}

    @router.post("/select")
    def select(body: Selection) -> dict[str, Any]:
        with connect(root) as db:
            paused(db)
        data, channels = discover(body)
        wanted = set(body.channels)
        selected = {c.id: public_channel(c) for c in channels if c.id in wanted}
        if (
            len(wanted) != len(body.channels)
            or set(selected) != wanted
            or any(c["route"] == "blocked" for c in selected.values())
        ):
            raise HTTPException(422, "Choose up to three distinct available channels.")
        if not body.consent and any(c["route"] != "manual" for c in selected.values()):
            raise HTTPException(422, "Confirm permission for these deliveries first.")
        with connect(root, write=True) as db:
            paused(db)
            saved(db, body.generation)
            review = setting(db, "channel_review")
            if (
                not isinstance(review, dict)
                or review["id"] != body.review
                or review["org"] != body.org
                or any(c not in review["choices"] for c in selected.values())
            ):
                raise HTTPException(
                    409, "Pages changed. Discover them again and review the names and permissions."
                )
            config = BufferConfig(body.org, data["ref"], tuple(body.channels), generation=uid())
            bind(db, config)
            data.update(
                org=body.org, channels=body.channels, generation=config.generation, grants=selected
            )
            save_setting(db, "connection", data)
            save_setting(db, "channel_review", None)
            sync_channels(db, config, channels, stamp(clock()))
            for row in db.execute(
                "SELECT id,external_id FROM accounts WHERE provider='buffer'"
            ).fetchall():
                if row["external_id"] not in wanted:
                    hold(db, row["id"], stamp(clock()))
        return status()

    @router.delete("/buffer")
    def disconnect(generation: str) -> dict[str, Any]:
        with connect(root, write=True) as db:
            paused(db)
            data = saved(db, generation)
            try:
                forget(data["ref"])
            except KeyringError:
                raise HTTPException(
                    503, "Could not clear the saved key. Unlock the keyring and retry."
                ) from None
            at = stamp(clock())
            for row in db.execute("SELECT * FROM accounts WHERE provider='buffer'").fetchall():
                hold(db, row["id"], at)
                cap = json.loads(row["capabilities_json"])
                cap.update(route="blocked", reason="Buffer disconnected.")
                db.execute(
                    "UPDATE accounts SET secret_ref=NULL,capabilities_json=?,checked_at=? WHERE id=?",
                    (json.dumps(cap), at, row["id"]),
                )
            for key in ("connection", "channel_review", "profile", "buffer_limits"):
                save_setting(db, key, None)
        return status()

    return router


def hold(db: sqlite3.Connection, account_id: str, at: str) -> None:
    db.execute(
        "UPDATE attempts SET ended_at=?,outcome='needs_action' WHERE ended_at IS NULL AND delivery_id IN "
        "(SELECT id FROM deliveries WHERE account_id=? AND state='uploading')",
        (at, account_id),
    )
    db.execute(
        "UPDATE deliveries SET state='needs_action',error_code='permission_changed',lease_until=NULL,updated_at=? "
        "WHERE account_id=? AND state IN ('queued','uploading','retry_wait','failed') AND remote_id IS NULL",
        (at, account_id),
    )
