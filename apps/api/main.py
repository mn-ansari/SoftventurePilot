import hmac
import json
import secrets
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from fastapi import APIRouter, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteError

from bot.core.db import (
    ROOT,
    Clock,
    connect,
    data_dir,
    migrate,
    now,
    save_setting,
    setting,
    stamp,
    uid,
)
from bot.core.owner import session_digest, verify
from bot.providers.fake import FakeAdapter

PREFIX = "/api/v1"


class Login(BaseModel):
    password: str = Field(max_length=1024)


class Pause(BaseModel):
    paused: bool


class Targets(BaseModel):
    account_ids: list[str] = Field(min_length=1, max_length=4)


def error(
    request: Request, status: int, message: str, headers: dict[str, str] | None = None
) -> JSONResponse:
    return JSONResponse(
        {
            "code": f"http_{status}",
            "message": message,
            "target": None,
            "request_id": request.state.request_id,
        },
        status_code=status,
        headers=headers,
    )


def create_app(root: Path | None = None, clock: Clock = now) -> FastAPI:
    storage = root if root is not None else data_dir()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        migrate(storage)
        with connect(storage, write=True) as db:
            FakeAdapter().discover(db, stamp(clock()))
        yield

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.root = storage
    app.state.clock = clock
    router = APIRouter(prefix=PREFIX)

    @app.middleware("http")
    async def protect(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request.state.request_id = uid()
        if request.url.hostname not in {"127.0.0.1", "localhost", "::1"}:
            return error(request, 400, "Use the local dashboard address.")
        if request.url.path.startswith(PREFIX):
            mutation = request.method not in {"GET", "HEAD"}
            origin = urlsplit(request.headers.get("origin", ""))
            if mutation and (
                origin.scheme != request.url.scheme or origin.netloc != request.url.netloc
            ):
                return error(request, 403, "Open the dashboard on this origin.")
            if request.url.path != PREFIX + "/session/login":
                token = request.cookies.get("local_owner", "")
                with connect(storage) as db:
                    session = db.execute(
                        "SELECT csrf FROM sessions WHERE digest=? AND expires_at>?",
                        (session_digest(token), stamp(clock())),
                    ).fetchone()
                if not session:
                    return error(request, 401, "Sign in to the local owner account.")
                if mutation and not hmac.compare_digest(
                    session["csrf"].encode(), request.headers.get("x-csrf-token", "").encode()
                ):
                    return error(request, 403, "Refresh the session and try again.")
                request.state.csrf = session["csrf"]
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    @app.exception_handler(StarletteError)
    async def http_error(request: Request, exc: StarletteError) -> JSONResponse:
        return error(request, exc.status_code, str(exc.detail), dict(exc.headers or {}))

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        return error(request, 422, "Check the supplied fields and try again.")

    @router.post("/session/login")
    def login(body: Login, response: Response, request: Request) -> dict[str, str]:
        moment = clock()
        with connect(storage, write=True) as db:
            failures = setting(db, "failed_logins")
            recent = (
                [t for t in failures if t > stamp(moment - timedelta(minutes=1))]
                if isinstance(failures, list)
                else []
            )
            if len(recent) >= 8:
                raise HTTPException(
                    429, "Wait one minute before trying again.", headers={"Retry-After": "60"}
                )
            accepted = verify(db, body.password)
            save_setting(db, "failed_logins", [] if accepted else recent + [stamp(moment)])
            if accepted:
                token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
                db.execute("DELETE FROM sessions WHERE expires_at<=?", (stamp(moment),))
                db.execute(
                    "INSERT INTO sessions VALUES (?,?,?)",
                    (session_digest(token), csrf, stamp(moment + timedelta(hours=8))),
                )
        if not accepted:
            raise HTTPException(401, "Invalid local owner credentials.")
        response.set_cookie(
            "local_owner",
            token,
            httponly=True,
            samesite="strict",
            secure=request.url.scheme == "https",
            max_age=28800,
            path=PREFIX,
        )
        return {"csrf": csrf}

    @router.get("/session")
    def session(request: Request) -> dict[str, Any]:
        with connect(storage) as db:
            return {"csrf": request.state.csrf, "dry_run": True, "paused": setting(db, "paused")}

    @router.post("/session/logout")
    def logout(request: Request, response: Response) -> dict[str, bool]:
        with connect(storage, write=True) as db:
            db.execute(
                "DELETE FROM sessions WHERE digest=?",
                (session_digest(request.cookies["local_owner"]),),
            )
        response.delete_cookie("local_owner", path=PREFIX)
        return {"signed_out": True}

    @router.get("/accounts")
    def accounts() -> list[dict[str, Any]]:
        with connect(storage) as db:
            return [
                {
                    **dict(row),
                    "capabilities": json.loads(row["capabilities_json"]),
                    "health": "simulated",
                }
                for row in db.execute(
                    "SELECT id,platform,provider,display_name,author_kind,"
                    "capabilities_json,checked_at FROM accounts ORDER BY rowid"
                )
            ]

    @router.post("/accounts/refresh")
    def refresh(body: Targets) -> list[dict[str, Any]]:
        if set(body.account_ids) - {a["id"] for a in accounts()}:
            raise HTTPException(422, "Choose an existing destination.")
        with connect(storage, write=True) as db:
            FakeAdapter().discover(db, stamp(clock()), set(body.account_ids))
        return accounts()

    @router.post("/settings/pause")
    def pause(body: Pause) -> dict[str, bool]:
        with connect(storage, write=True) as db:
            save_setting(db, "paused", body.paused)
        return {"paused": body.paused}

    app.include_router(router)
    dashboard = ROOT / "apps" / "web" / "out"
    if dashboard.is_dir():
        app.mount("/", StaticFiles(directory=dashboard, html=True), name="dashboard")
    return app
