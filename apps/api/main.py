import hmac
import json
import secrets
import sqlite3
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

from apps.api.composer import composer
from apps.api.connections import connections
from apps.api.limits import BodyLimit
from apps.api.profiles import profiles
from apps.api.publishing import publishing
from bot.core.db import (
    ROOT,
    Clock,
    base_dir,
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
from bot.providers.buffer import BufferError
from bot.providers.connection import BufferConfig, bind, desk_config, runtime_config, sync_channels
from bot.providers.fake import FakeAdapter
from bot.providers.linkedin import sync_author
from bot.providers.quota import monitor

PREFIX = "/api/v1"


class Login(BaseModel):
    password: str = Field(max_length=1024)


class Pause(BaseModel):
    paused: bool
    generation: str | None = None


class Targets(BaseModel):
    account_ids: list[str] = Field(max_length=100)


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


def create_app(
    root: Path | None = None,
    clock: Clock = now,
    config: BufferConfig | None = None,
    *,
    connected: bool = False,
) -> FastAPI:
    if root is None and not connected:
        config = runtime_config()
    auth = root if root is not None else base_dir() if connected else data_dir()
    storage = auth / "connected-live" if connected else auth
    dry = not connected and config is None
    cookie = "desk_owner" if connected else "local_owner"

    def digest_session(token: str) -> str:
        return session_digest("connected/" + token if connected else token)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if connected:
            migrate(auth)
        migrate(storage)
        with connect(storage, write=True) as db:
            if not connected:
                bind(db, config)
            if dry:
                FakeAdapter().discover(db, stamp(clock()))
        yield

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.root = storage
    app.add_middleware(BodyLimit)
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
                token = request.cookies.get(cookie, "")
                with connect(auth) as db:
                    session = db.execute(
                        "SELECT csrf FROM sessions WHERE digest=? AND expires_at>?",
                        (digest_session(token), stamp(clock())),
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
        with connect(auth, write=True) as db:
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
                    (digest_session(token), csrf, stamp(moment + timedelta(hours=8))),
                )
        if not accepted:
            raise HTTPException(401, "Invalid local owner credentials.")
        response.set_cookie(
            cookie,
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
            return {
                "csrf": request.state.csrf,
                "dry_run": dry,
                "connected_desk": connected,
                "paused": setting(db, "paused"),
            }

    @router.post("/session/logout")
    def logout(request: Request, response: Response) -> dict[str, bool]:
        with connect(auth, write=True) as db:
            db.execute(
                "DELETE FROM sessions WHERE digest=?",
                (digest_session(request.cookies[cookie]),),
            )
        response.delete_cookie(cookie, path=PREFIX)
        return {"signed_out": True}

    @router.get("/accounts")
    def accounts() -> list[dict[str, Any]]:
        with connect(storage) as db:
            selected = connected_ids(db) if connected else None
            return [
                {
                    **dict(row),
                    "capabilities": json.loads(row["capabilities_json"]),
                    "health": "simulated" if dry else "discovered",
                }
                for row in db.execute(
                    "SELECT id,platform,provider,display_name,author_kind,"
                    "capabilities_json,checked_at FROM accounts ORDER BY rowid"
                )
                if selected is None or row["id"] in selected
            ]

    def connected_ids(db: sqlite3.Connection) -> set[str]:
        selected = desk_config(db)
        if not selected:
            return set()
        return {
            r["id"]
            for r in db.execute("SELECT id,external_id FROM accounts WHERE provider='buffer'")
            if r["external_id"] in selected.channels
        }

    @router.post("/accounts/refresh")
    def refresh(body: Targets) -> list[dict[str, Any]]:
        config = app.state.provider
        if connected:
            with connect(storage) as db:
                config = desk_config(db)
            if not config:
                raise HTTPException(409, "Connect a page first.")
        if config and config.channels:
            try:
                with config.adapter() as adapter:
                    monitor(adapter, storage, clock)
                    discovered = adapter.discover()
            except BufferError as exc:
                raise HTTPException(
                    429 if exc.code == "quota_wait" else 503,
                    f"Buffer discovery stopped ({exc.code}).",
                    headers={"Retry-After": str(exc.retry_after)} if exc.retry_after else None,
                ) from None
            try:
                with connect(storage, write=True) as db:
                    sync_channels(db, config, discovered, stamp(clock()))
            except BufferError:
                raise HTTPException(409, "Reload the changed connection.") from None
        if config:
            failure = None
            if config.linkedin:
                try:
                    with config.linkedin.adapter() as linkedin:
                        linkedin.discover()
                except BufferError as exc:
                    failure = exc.code
            with connect(storage, write=True) as db:
                sync_author(db, config.linkedin, stamp(clock()), failure)
            return accounts()
        if set(body.account_ids) - {a["id"] for a in accounts()}:
            raise HTTPException(422, "Choose an existing destination.")
        with connect(storage, write=True) as db:
            FakeAdapter().discover(db, stamp(clock()), set(body.account_ids))
        return accounts()

    @router.post("/settings/pause")
    def pause(body: Pause) -> dict[str, bool]:
        with connect(storage, write=True) as db:
            if connected and not body.paused:
                selected = desk_config(db)
                if not selected or selected.generation != body.generation:
                    raise HTTPException(409, "Review the current pages before enabling dispatch.")
                if not any(
                    json.loads(row["capabilities_json"])["route"] in {"automatic", "reminder"}
                    for row in db.execute(
                        "SELECT external_id,capabilities_json FROM accounts WHERE provider='buffer'"
                    )
                    if row["external_id"] in selected.channels
                ):
                    raise HTTPException(
                        409, "No page is eligible for automatic publishing or reminders."
                    )
            if not body.paused and setting(db, "restore_review"):
                if db.execute(
                    "SELECT 1 FROM deliveries WHERE state IN ('submitted','uncertain')"
                ).fetchone():
                    raise HTTPException(
                        409, "Reconcile restored submissions and uncertain deliveries first."
                    )
                save_setting(db, "restore_review", False)
            save_setting(db, "paused", body.paused)
        return {"paused": body.paused}

    app.state.provider = config
    if connected:
        app.include_router(connections(storage, clock))
    app.include_router(router)
    app.include_router(composer(storage, clock))
    app.include_router(publishing(storage, clock, "simulation" if dry else "buffer"))
    app.include_router(profiles(storage, clock, "simulation" if dry else "buffer"))
    dashboard = ROOT / "apps" / "web" / "out"
    if dashboard.is_dir():
        app.mount("/", StaticFiles(directory=dashboard, html=True), name="dashboard")
    return app
