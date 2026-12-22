"""Worker entry point: ``python -m apps.worker.main``. Stops cleanly on SIGTERM."""

import asyncio
import signal

from evalops.core.config import get_settings
from evalops.core.logging import configure_logging
from evalops.infrastructure.database.session import Database
from evalops.worker.loop import Worker


async def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    database = Database(settings.database_url)
    worker = Worker(database, settings)
    loop = asyncio.get_running_loop()
    for stop_signal in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(stop_signal, worker.stop)
    try:
        await worker.run_forever()
    finally:
        await database.dispose()


if __name__ == "__main__":
    asyncio.run(main())
