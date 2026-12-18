import math
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

import httpx


class ProviderError(Exception):
    def __init__(self, code: str, retry_after: int = 0, *, detail: str | None = None) -> None:
        self.code = code
        self.detail = detail
        self.retry_after = retry_after
        super().__init__(code)


def retry_after(response: httpx.Response) -> int:
    value = response.headers.get("Retry-After", "").strip()
    if value.isdecimal() and len(value) < 10:
        return int(value)
    try:
        ref = response.headers.get("Date")
        base = parsedate_to_datetime(ref) if ref else datetime.now(UTC)
        return max(0, math.ceil((parsedate_to_datetime(value) - base).total_seconds()))
    except (ValueError, TypeError, OverflowError):
        return 60
