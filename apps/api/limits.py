from fastapi import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from bot.media.pipeline import MAX_BYTES


class BodyLimit:
    """Count streamed bytes, including multipart framing, before spooling to disk."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit = MAX_BYTES + 65536 if scope["path"] == "/api/v1/assets" else 1024**2
        total = 0

        async def limited_receive() -> Message:
            nonlocal total
            message = await receive()
            total += len(message.get("body", b""))
            if total > limit:
                raise HTTPException(413, "Request exceeds the local size limit.")
            return message

        await self.app(scope, limited_receive, send)
