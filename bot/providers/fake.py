"""Deterministic local discovery and simulated delivery. No network client."""

import json
import sqlite3
from typing import NamedTuple
from uuid import NAMESPACE_URL, uuid5


class Destination(NamedTuple):
    platform: str
    kind: str
    label: str
    route: str
    reason: str
    limit: int


DESTINATIONS = (
    Destination("Facebook", "page", "SoftVentures", "automatic", "", 63000),
    Destination(
        "Instagram", "business", "@softventures", "automatic", "Requires an image or video", 2200
    ),
    Destination(
        "TikTok", "business", "@softventures", "automatic", "Video only in this simulation", 2200
    ),
    Destination(
        "LinkedIn",
        "organization",
        "SoftVentures",
        "manual",
        "Simulated Page permission unavailable",
        3000,
    ),
)


class FakeAdapter:
    def discover(
        self, db: sqlite3.Connection, checked_at: str, selected: set[str] | None = None
    ) -> None:
        for dest in DESTINATIONS:
            external = f"demo-{dest.platform.lower()}-{dest.kind}"
            account = str(uuid5(NAMESPACE_URL, external))
            if selected is not None and account not in selected:
                continue
            capabilities = {"route": dest.route, "reason": dest.reason, "caption_limit": dest.limit}
            db.execute(
                "INSERT INTO accounts VALUES (?,?,?,?,?,?,NULL,?,?) ON CONFLICT(provider,external_id) "
                "DO UPDATE SET capabilities_json=excluded.capabilities_json, checked_at=excluded.checked_at",
                (
                    account,
                    "fake",
                    dest.platform,
                    external,
                    dest.kind,
                    dest.label,
                    json.dumps(capabilities),
                    checked_at,
                ),
            )

    def validate(self, account: sqlite3.Row, mime: str | None) -> tuple[str, str]:
        cap = json.loads(account["capabilities_json"])
        if account["platform"] == "Instagram" and not mime:
            return "blocked", "Instagram requires media."
        if account["platform"] == "TikTok" and mime != "video/mp4":
            return (
                ("manual", "Simulated TikTok supports video only.")
                if mime
                else ("blocked", "TikTok requires media.")
            )
        return cap["route"], cap["reason"]

    def upload(self, digest: str) -> str:
        return f"simulation-asset-{digest}"

    def submit(self, delivery_id: str) -> str:
        return f"simulation-post-{delivery_id}"

    def lookup(self, remote_id: str) -> bool:
        return remote_id.startswith("simulation-post-")
