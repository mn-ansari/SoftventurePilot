"""Live worker for both providers. Existing live revisions use the historical 'buffer' mode."""

import json
import secrets
from collections.abc import Callable
from contextlib import ExitStack
from datetime import timedelta
from pathlib import Path
from typing import Any

from bot.core.db import Clock, connect, now, save_setting, setting, stamp
from bot.core.queue import checked_file, claim, details, finish
from bot.providers.connection import PLATFORMS, BufferConfig, bind, ensure_current, sync_channels
from bot.providers.errors import ProviderError
from bot.providers.linkedin import LinkedInConfig
from bot.providers.quota import monitor


def prepare_buffer(
    stack: ExitStack,
    root: Path,
    delivery: str,
    config: BufferConfig,
    target: dict[str, Any],
    active: Callable[[], None],
    clock: Clock,
) -> Callable[[], str]:
    if not config.channels:
        raise ProviderError("approval_changed")

    adapter = stack.enter_context(config.adapter())
    monitor(adapter, root, clock)
    active()
    channels = adapter.discover()
    identity = target["identity"]
    channel = next(
        (c for c in channels if c.id == identity["external_id"] and c.id in config.channels),
        None,
    )
    with connect(root, write=True) as db:
        ensure_current(db, config)
        sync_channels(db, config, channels, stamp(clock()))
        current = db.execute(
            "SELECT capabilities_json FROM accounts WHERE id=?", (identity["id"],)
        ).fetchone()
    if not current or json.loads(current[0])["route"] != target["route"]:
        raise ProviderError("approval_changed")
    if channel is None:
        raise ProviderError("approval_changed")
    if (
        channel.organizationId != target["organization_id"]
        or channel.serviceId != target["service_id"]
        or PLATFORMS[channel.service] != identity["platform"]
        or channel.type != identity["author_kind"]
        or (channel.displayName or channel.name) != identity["display_name"]
        or channel.capability()[0] != target["route"]
    ):
        raise ProviderError("approval_changed")
    media = target["media"]
    asset = None
    if media:
        path = checked_file(root, media)
        if not path:
            raise ProviderError("approval_changed")
        # Unfinished transfers are private to the delivery. Ready references expire
        # with Buffer's retention policy, so cross-delivery reuse requires lookup.
        with connect(root, write=True) as db:
            uploaded = db.execute(
                "SELECT * FROM uploads WHERE id=? AND provider='buffer' AND owner_id=? AND asset_id=?",
                (delivery, config.org, media["id"]),
            ).fetchone()
        if uploaded and uploaded["state"] == "ready":
            asset = uploaded["remote_asset_id"]
        else:

            def checkpoint(url: str) -> None:
                active()
                with connect(root, write=True) as db:
                    db.execute(
                        "INSERT INTO uploads VALUES (?,'buffer',?,?,?,'transferring',NULL) ON CONFLICT(id) DO UPDATE SET remote_asset_id=excluded.remote_asset_id,state='transferring'",
                        (delivery, config.org, media["id"], url),
                    )

            asset = adapter.upload(
                path,
                media,
                uploaded["remote_asset_id"] if uploaded else None,
                checkpoint,
                active,
            )
            with connect(root, write=True) as db:
                db.execute(
                    "UPDATE uploads SET remote_asset_id=?,state='ready' WHERE id=?",
                    (asset, delivery),
                )

    return lambda: adapter.submit(channel, target, asset)


def prepare_linkedin(
    stack: ExitStack,
    root: Path,
    delivery: str,
    config: LinkedInConfig | None,
    target: dict[str, Any],
    active: Callable[[], None],
) -> Callable[[], str]:
    who = target["identity"]
    if (
        not config
        or config.urn != who["external_id"]
        or config.name != who["display_name"]
        or target["route"] != "automatic"
    ):
        raise ProviderError("approval_changed")
    asset: str | None = None
    adapter = stack.enter_context(config.adapter())
    active()
    adapter.discover()
    media = target["media"]
    if media:
        path = checked_file(root, media)
        if not path:
            raise ProviderError("approval_changed")
        with connect(root) as db:
            previous = db.execute(
                "SELECT remote_asset_id FROM uploads WHERE id=? AND provider='linkedin' AND owner_id=? AND asset_id=?",
                (delivery, config.urn, media["id"]),
            ).fetchone()
        if previous:
            asset = previous[0]
        else:
            asset = adapter.upload(path, media, active)
            active()
            with connect(root, write=True) as db:
                db.execute(
                    "INSERT INTO uploads VALUES (?,'linkedin',?,?,?,'processing',NULL)",
                    (delivery, config.urn, media["id"], asset),
                )
        if not asset:
            raise ProviderError("asset_unavailable")
        adapter.ready(asset)
        with connect(root, write=True) as db:
            db.execute("UPDATE uploads SET state='ready' WHERE id=?", (delivery,))

    return lambda: adapter.submit(target, asset)


def send(
    root: Path,
    delivery: str,
    attempt: str,
    config: BufferConfig,
    clock: Clock,
) -> None:
    def active() -> None:
        with connect(root, write=True) as db:
            ensure_current(db, config)
            held = db.execute(
                "SELECT 1 FROM attempts WHERE id=? AND ended_at IS NULL", (attempt,)
            ).fetchone()
            if not held or setting(db, "paused") is not False:
                raise ProviderError("paused")
            db.execute(
                "UPDATE deliveries SET lease_until=? WHERE id=? AND state='uploading'",
                (stamp(clock() + timedelta(minutes=5)), delivery),
            )

    with connect(root) as db:
        _, target = details(db, delivery)
    try:
        with ExitStack() as stack:
            active()

            who = target["identity"]
            if who["provider"] == "linkedin":
                submit = prepare_linkedin(stack, root, delivery, config.linkedin, target, active)
            elif who["provider"] == "buffer":
                submit = prepare_buffer(stack, root, delivery, config, target, active, clock)
            else:
                raise ProviderError("approval_changed")
            active()
            with connect(root, write=True) as db:
                ensure_current(db, config)
                if (
                    setting(db, "paused") is not False
                    or not db.execute(
                        "SELECT 1 FROM attempts WHERE id=? AND ended_at IS NULL", (attempt,)
                    ).fetchone()
                ):
                    raise ProviderError("paused")
                account = db.execute("SELECT * FROM accounts WHERE id=?", (who["id"],)).fetchone()
                if (
                    not account
                    or any(account[k] != v for k, v in who.items())
                    or json.loads(account["capabilities_json"])["route"] != target["route"]
                ):
                    raise ProviderError("approval_changed")
                db.execute(
                    "UPDATE deliveries SET state='submitting',updated_at=? WHERE id=?",
                    (stamp(clock()), delivery),
                )
                db.execute("UPDATE attempts SET phase='submitting' WHERE id=?", (attempt,))
            remote = submit()
            with connect(root, write=True) as db:
                if not db.execute(
                    "SELECT 1 FROM attempts WHERE id=? AND ended_at IS NULL", (attempt,)
                ).fetchone():
                    return
                db.execute(
                    "UPDATE deliveries SET remote_id=?,next_run_at=? WHERE id=?",
                    (remote, stamp(clock() + timedelta(seconds=60)), delivery),
                )
                finish(db, delivery, attempt, "submitted", stamp(clock()))
    except (ProviderError, OSError) as error:
        exc = error if isinstance(error, ProviderError) else ProviderError("media_unavailable")
        with connect(root, write=True) as db:
            attempt_row = db.execute(
                "SELECT phase,ended_at FROM attempts WHERE id=?", (attempt,)
            ).fetchone()
            if attempt_row["ended_at"]:
                return
            state = "needs_action"
            if exc.code == "paused":
                state = "queued"
            elif exc.code == "safe_rejection":
                state = "failed"
            elif exc.code == "quota_wait" or (
                attempt_row["phase"] == "uploading"
                and exc.code
                in {"connection_interrupted", "provider_unavailable", "media_processing"}
            ):
                retries = db.execute(
                    "SELECT count(*) FROM attempts WHERE delivery_id=? AND outcome='retry_wait'",
                    (delivery,),
                ).fetchone()[0]
                if retries < 3:
                    state = "retry_wait"
                    delay = max((60, 300, 900)[retries] + secrets.randbelow(11), exc.retry_after)
                    db.execute(
                        "UPDATE deliveries SET next_run_at=? WHERE id=?",
                        (stamp(clock() + timedelta(seconds=delay)), delivery),
                    )
            elif attempt_row["phase"] == "submitting" and exc.code not in {
                "permission_denied",
                "quota_exhausted",
                "missing_keyring_entry",
            }:
                state = "uncertain"
            if state in {"uncertain", "needs_action"}:
                profile = setting(db, "profile")
                if isinstance(profile, dict) and target["identity"]["id"] in profile["accounts"]:
                    save_setting(db, "profile", None)
            finish(db, delivery, attempt, state, stamp(clock()), exc.code, detail=exc.detail)


def tick_buffer(root: Path, config: BufferConfig, clock: Clock = now) -> None:
    with connect(root, write=True) as db:
        bind(db, config)
    for _ in range(12):
        work = claim(root, clock, mode="buffer")
        if not work:
            break
        if work[1]:
            send(root, *work, config, clock)
    with connect(root) as db:
        rows = db.execute(
            "SELECT id,remote_id FROM deliveries WHERE state='submitted' AND next_run_at<=? ORDER BY next_run_at LIMIT 12",
            (stamp(clock()),),
        ).fetchall()
    for row in rows:
        with connect(root) as db:
            _, target = details(db, row["id"])
        identity = target["identity"]
        delay = 300
        link = None
        try:
            if identity["provider"] == "linkedin" and config.linkedin:
                with config.linkedin.adapter() as linkedin:
                    state = linkedin.lookup(row["remote_id"], identity["external_id"])
            elif identity["provider"] == "buffer" and config.channels:
                with config.adapter() as buffer:
                    monitor(buffer, root, clock)
                    state, link = buffer.lookup(row["remote_id"], identity["external_id"])
            else:
                raise ProviderError("check_publication")
            code = {"needs_action": "finish_on_phone", "failed": "provider_rejected"}.get(state)
        except ProviderError as exc:
            state, code = "submitted", exc.code
            delay = max(delay, exc.retry_after)
            if code in {"lookup_unsupported", "permission_denied", "missing_keyring_entry"}:
                delay = 86400
        with connect(root, write=True) as db:
            db.execute(
                "UPDATE deliveries SET state=?,updated_at=?,error_code=?,permalink=?,next_run_at=? WHERE id=? AND state='submitted'",
                (
                    state,
                    stamp(clock()),
                    code,
                    link,
                    stamp(clock() + timedelta(seconds=delay)),
                    row["id"],
                ),
            )
