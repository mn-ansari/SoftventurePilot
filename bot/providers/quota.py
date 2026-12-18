"""Remember Buffer's reported windows without storing raw responses or URLs."""

import math
import re
from datetime import datetime, timedelta
from pathlib import Path

import httpx

from bot.core.db import Clock, connect, save_setting, setting, stamp
from bot.providers.buffer import BufferAdapter, BufferError


def monitor(adapter: BufferAdapter, root: Path, clock: Clock) -> None:
    def check() -> None:
        with connect(root) as db:
            limits = setting(db, "buffer_limits")
        if isinstance(limits, dict):
            for window in limits.values():
                if window["remaining"] == 0:
                    wait = (datetime.fromisoformat(window["reset"]) - clock()).total_seconds()
                    if wait > 0:
                        raise BufferError("quota_wait", math.ceil(wait))

    def record(response: httpx.Response) -> None:
        limits = {}
        for name, count, delay in re.findall(
            r'"(15m|24h|30d)"\s*;\s*r=(\d{1,9})\s*;\s*t=(\d{1,9})',
            response.headers.get("RateLimit", ""),
        ):
            limits[name] = {
                "remaining": int(count),
                "reset": stamp(clock() + timedelta(seconds=int(delay))),
            }
        if limits:
            with connect(root, write=True) as db:
                save_setting(db, "buffer_limits", limits)

    adapter.check_quota = check
    adapter.record_limits = record
