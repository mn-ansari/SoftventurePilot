from functools import partial

from apscheduler.schedulers.blocking import BlockingScheduler  # type: ignore[import-untyped]

from bot.core.buffer_worker import tick_buffer
from bot.core.db import data_dir, migrate
from bot.core.queue import tick
from bot.providers.connection import runtime_config


def main() -> None:
    root = data_dir()
    migrate(root)
    scheduler = BlockingScheduler(timezone="UTC")
    config = runtime_config()
    poll = partial(tick_buffer, root, config) if config else partial(tick, root)
    scheduler.add_job(poll, "interval", seconds=15, max_instances=1, coalesce=True)
    poll()
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        pass


if __name__ == "__main__":
    main()
