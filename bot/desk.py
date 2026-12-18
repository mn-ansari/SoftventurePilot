"""Explicit live entry point. Keep the demo worker offline and the desk local."""

from multiprocessing import Event, Process
from multiprocessing.synchronize import Event as Stop
from pathlib import Path
from socket import socket

import uvicorn
from filelock import FileLock, Timeout

from apps.api.main import create_app
from bot.core.buffer_worker import tick_buffer
from bot.core.db import Clock, base_dir, connect, migrate, now, save_setting, setting, stamp
from bot.providers.connection import desk_config


def poll(root: Path, clock: Clock = now) -> None:
    with connect(root, write=True) as db:
        config = desk_config(db)
        save_setting(db, "heartbeat", stamp(clock()))
    if config:
        tick_buffer(root, config, clock)


def work(root: Path, stop: Stop) -> None:
    while not stop.is_set():
        try:
            poll(root)
        except Exception:  # noqa: BLE001 - pause on any unexpected worker failure
            # Never include HTTP request details or private paths in worker output.
            with connect(root, write=True) as db:
                save_setting(db, "paused", True)
            print("Worker paused after an error. Check delivery history.", flush=True)
        stop.wait(15)


def main() -> None:
    base = base_dir()
    migrate(base)
    with connect(base) as db:
        if not setting(db, "owner"):
            raise SystemExit("Run uv run python -m bot.manage owner in dry-run mode first.")
    root = base / "connected-live"
    migrate(root)
    try:
        with FileLock(root / "desk.lock", timeout=0), socket() as listener:
            listener.bind(("127.0.0.1", 8002))
            with connect(root, write=True) as db:
                save_setting(db, "paused", True)
            stop = Event()
            worker = Process(target=work, args=(root, stop), daemon=True)
            server = uvicorn.Server(
                uvicorn.Config(
                    create_app(base, connected=True),
                    host="127.0.0.1",
                    port=8002,
                    proxy_headers=False,
                    access_log=False,
                )
            )
            worker.start()
            try:
                print(
                    "Connected desk at http://127.0.0.1:8002 · Dispatch starts paused.", flush=True
                )
                server.run(sockets=[listener])
            finally:
                stop.set()
                worker.join(5)
    except Timeout:
        raise SystemExit("This desk is already running. Open http://127.0.0.1:8002.") from None


if __name__ == "__main__":
    main()
