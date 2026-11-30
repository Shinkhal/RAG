"""Always-on email worker: python -m app.workers.email."""
import asyncio

from app.clients.redis_cache import redis_cache
from app.db.database import engine
from app.services.email_outbox import consume_outbox
from app.services.email_queue import consume_emails
from app.utils.logger import configure_logging


async def main():
    configure_logging()
    try:
        async with asyncio.TaskGroup() as group:
            group.create_task(consume_outbox())
            group.create_task(consume_emails())
    finally:
        await redis_cache.close()
        await engine.dispose()


if __name__ == '__main__':
    asyncio.run(main())
