import argparse
import json
import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from getpass import getpass
from uuid import NAMESPACE_URL, uuid5

import httpx
import keyring
from dotenv import load_dotenv
from keyring.errors import KeyringError

from bot.core.db import ROOT, save_setting, setting
from bot.providers.buffer import LIMITS, BufferAdapter, BufferError, Channel
from bot.providers.linkedin import LinkedInConfig

SERVICE = "softventures-buffer"
PLATFORMS = {
    "facebook": "Facebook",
    "instagram": "Instagram",
    "tiktok": "TikTok",
    "linkedin": "LinkedIn",
}


def runtime_config() -> "BufferConfig | None":
    load_dotenv(ROOT / ".env")
    mode = os.getenv("DRY_RUN", "true").lower()
    if mode == "true":
        return None
    if mode != "false":
        raise RuntimeError("DRY_RUN must be true or false.")
    return BufferConfig.configured()


@dataclass(frozen=True)
class BufferConfig:
    org: str
    reference: str
    channels: tuple[str, ...]
    linkedin: LinkedInConfig | None = None
    generation: str | None = None

    @classmethod
    def configured(cls) -> "BufferConfig":
        load_dotenv(ROOT / ".env")
        config = cls(
            os.getenv("BUFFER_ORG_ID", ""),
            os.getenv("BUFFER_TOKEN_REF", ""),
            tuple(s.strip() for s in os.getenv("BUFFER_CHANNEL_IDS", "").split(",") if s.strip()),
            LinkedInConfig.configured(),
        )
        if config.linkedin and not (config.channels or config.reference or config.org):
            return config
        if (
            not config.org
            or not config.reference
            or not 1 <= len(set(config.channels)) == len(config.channels) <= 3
        ):
            raise RuntimeError(
                "Select one Buffer organization, a keyring reference and one to three distinct channel IDs."
            )
        return config

    @contextmanager
    def adapter(self) -> Iterator[BufferAdapter]:
        try:
            token = keyring.get_password(SERVICE, self.reference)
        except KeyringError:
            raise BufferError("missing_keyring_entry") from None
        if not token:
            raise BufferError("missing_keyring_entry")
        with self.authorized(token) as adapter:
            yield adapter

    @contextmanager
    def authorized(self, token: str) -> Iterator[BufferAdapter]:
        with httpx.Client(
            headers={"Authorization": f"Bearer {token}"},
            timeout=45,
            trust_env=False,
            follow_redirects=False,
        ) as client:
            yield BufferAdapter(client, self.org)


def desk_config(db: sqlite3.Connection) -> BufferConfig | None:
    saved = setting(db, "connection")
    if not isinstance(saved, dict) or not saved["channels"]:
        return None
    return BufferConfig(
        saved["org"], saved["ref"], tuple(saved["channels"]), generation=saved["generation"]
    )


def ensure_current(db: sqlite3.Connection, config: BufferConfig) -> None:
    if config.generation and desk_config(db) != config:
        raise BufferError("approval_changed")


def bind(db: sqlite3.Connection, config: BufferConfig | None) -> None:
    binding = {"mode": "buffer", "org": config.org} if config else {"mode": "simulation"}
    old = setting(db, "binding")
    if old != binding and (
        old is not None or (config and db.execute("SELECT 1 FROM accounts LIMIT 1").fetchone())
    ):
        raise RuntimeError(
            "Choose a separate data directory for this organization and publishing mode."
        )
    save_setting(db, "binding", binding)


def sync_channels(
    db: sqlite3.Connection, config: BufferConfig, channels: list[Channel], at: str
) -> None:
    ensure_current(db, config)
    saved = setting(db, "connection") if config.generation else None
    selected = {c.id: c for c in channels if c.id in config.channels}
    for row in db.execute("SELECT * FROM accounts WHERE provider='buffer'").fetchall():
        if row["external_id"] not in selected:
            cap = json.loads(row["capabilities_json"])
            cap.update(route="blocked", reason="Channel is outside the current connection.")
            db.execute(
                "UPDATE accounts SET capabilities_json=?,checked_at=? WHERE id=?",
                (json.dumps(cap), at, row["id"]),
            )
    for channel in selected.values():
        route, reason = channel.capability()
        if isinstance(saved, dict):
            approved = saved["grants"].get(channel.id)
            if not approved or any(
                approved[k] != v
                for k, v in {
                    "name": channel.displayName or channel.name,
                    "platform": PLATFORMS[channel.service],
                    "kind": channel.type,
                    "service_id": channel.serviceId,
                    "route": route,
                }.items()
            ):
                route, reason = "blocked", "Connection changed. Review this page again."
        cap = {
            "route": route,
            "reason": reason,
            "caption_limit": LIMITS[channel.service],
            "service_id": channel.serviceId,
            "org": config.org,
            "device": channel.hasActiveMemberDevice,
        }
        db.execute(
            "INSERT INTO accounts VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(provider,external_id) DO UPDATE SET "
            "platform=excluded.platform,author_kind=excluded.author_kind,display_name=excluded.display_name,"
            "secret_ref=excluded.secret_ref,capabilities_json=excluded.capabilities_json,checked_at=excluded.checked_at",
            (
                str(uuid5(NAMESPACE_URL, config.org + "/" + channel.id)),
                "buffer",
                PLATFORMS[channel.service],
                channel.id,
                channel.type,
                channel.displayName or channel.name,
                config.reference,
                json.dumps(cap),
                at,
            ),
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Connect the local owner to Buffer Free.")
    parser.add_argument("action", choices=["store-key", "organizations", "channels", "forget-key"])
    args = parser.parse_args()
    load_dotenv(ROOT / ".env")
    reference = os.getenv("BUFFER_TOKEN_REF") or "owner"
    if args.action == "store-key":
        token = getpass("Buffer Free API key: ").strip()
        if not token:
            parser.exit(1, "Enter a nonempty key.\n")
        keyring.set_password(SERVICE, reference, token)
        print("Saved under keyring reference", reference)
        return
    if args.action == "forget-key":
        keyring.delete_password(SERVICE, reference)
        print("Local reference cleared. Revoke the API key in Buffer settings.")
        return
    config = BufferConfig(os.getenv("BUFFER_ORG_ID", ""), reference, ())
    try:
        with config.adapter() as adapter:
            if args.action == "organizations":
                for org in adapter.organizations():
                    print(org["id"], org["name"])
            else:
                if not config.org:
                    parser.exit(1, "Set BUFFER_ORG_ID first.\n")
                for channel in adapter.discover():
                    print(
                        channel.id,
                        channel.service,
                        channel.type,
                        channel.displayName or channel.name,
                        *channel.capability(),
                    )
    except BufferError as exc:
        parser.exit(1, f"Buffer discovery stopped ({exc.code}).\n")


if __name__ == "__main__":
    main()
