"""Results worker: stores prepared results and announces them at their release time."""

import asyncio
import logging

import aio_pika
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.services.results.config import ResultsSettings
from app.services.results.publication import announce_due, store_rows
from app.shared.broker import RESULTS_INTAKE
from app.shared.clock import SharedClock
from app.shared.consumer import consume
from app.shared.database import Database
from app.shared.logs import configure_logging
from app.shared.trace import use_trace_id

log = logging.getLogger("parikshahub.results-worker")


async def main() -> None:
    configure_logging()
    settings = ResultsSettings()
    sessions = async_sessionmaker(Database(settings.database_url).engine, expire_on_commit=False)
    clock = SharedClock(Redis.from_url(settings.redis_url))
    connection = await aio_pika.connect_robust(settings.rabbitmq_url)
    async with connection:
        await consume(await connection.channel(), RESULTS_INTAKE, sessions, store_rows, prefetch=4)
        log.info("results worker started")
        while True:
            try:
                use_trace_id()
                await announce_due(sessions, clock)
            except Exception:
                log.exception("could not announce; retrying")
            await asyncio.sleep(1)


if __name__ == "__main__":
    asyncio.run(main())
