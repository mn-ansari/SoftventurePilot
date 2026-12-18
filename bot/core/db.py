from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from dotenv import load_dotenv
from filelock import FileLock
from sqlalchemy import create_engine
from sqlalchemy.engine import URL
from sqlalchemy.pool import NullPool

ROOT = Path(__file__).resolve().parents[2]
Clock = Callable[[], datetime]


def now() -> datetime:
    return datetime.now(UTC)


def stamp(value: datetime) -> str:
    return value.astimezone(UTC).isoformat(timespec="microseconds")


def uid() -> str:
    return str(uuid4())


def base_dir() -> Path:
    load_dotenv(ROOT / ".env")
    path = Path(os.getenv("DATA_DIR", str(ROOT / "private-data"))).resolve()
    if path.is_relative_to(ROOT / "apps" / "web"):
        raise RuntimeError("Choose a private data directory outside the dashboard.")
    return path


def data_dir() -> Path:
    from bot.providers.connection import runtime_config

    path = base_dir()
    return path / "buffer-live" if runtime_config() else path


def database_file(root: Path) -> Path:
    legacy = root / "simulation.sqlite3"
    return legacy if legacy.exists() else root / "publishing.sqlite3"


@contextmanager
def connect(root: Path, *, write: bool = False) -> Iterator[sqlite3.Connection]:
    db = sqlite3.connect(database_file(root), timeout=5, isolation_level=None)
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        if write:
            db.execute("BEGIN IMMEDIATE")
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def migrate(root: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    with FileLock(root / "migration.lock", timeout=30):
        _migrate(root)


def _migrate(root: Path) -> None:
    db_path = database_file(root)
    config = Config()
    config.set_main_option("script_location", str(ROOT / "migrations").replace("%", "%%"))
    head = ScriptDirectory.from_config(config).get_current_head()
    with connect(root) as db:
        db.execute("PRAGMA journal_mode=WAL")
        tables = db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        if tables:
            current = db.execute("SELECT version_num FROM alembic_version").fetchone()
            if current and current[0] == head:
                return
            from contextlib import closing

            with closing(sqlite3.connect(root / f"before-migration-{uid()}.sqlite3")) as backup:
                db.backup(backup)
    engine = create_engine(URL.create("sqlite", database=str(db_path)), poolclass=NullPool)
    try:
        config.attributes["engine"] = engine
        command.upgrade(config, "head")
    finally:
        engine.dispose()


def setting(db: sqlite3.Connection, key: str) -> object:
    row = db.execute("SELECT value_json FROM settings WHERE key=?", (key,)).fetchone()
    return json.loads(row[0]) if row else None


def save_setting(db: sqlite3.Connection, key: str, value: object) -> None:
    db.execute(
        "INSERT INTO settings VALUES (?,?) ON CONFLICT(key) DO UPDATE "
        "SET value_json=excluded.value_json",
        (key, json.dumps(value)),
    )
