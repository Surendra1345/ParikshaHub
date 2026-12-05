"""Results worker: stores prepared results and announces them at their release time."""

import asyncio
import logging
from collections.abc import Awaitable, Callable

import aio_pika
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.services.results.config import ResultsWorkerSettings
from app.services.results.department_client import HttpDepartments
from app.services.results.departments import deliver_due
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
    settings = ResultsWorkerSettings()
    sessions = async_sessionmaker(Database(settings.database_url).engine, expire_on_commit=False)
    clock = SharedClock(Redis.from_url(settings.redis_url))
    connection = await aio_pika.connect_robust(settings.rabbitmq_url)
    async with connection:
        await consume(await connection.channel(), RESULTS_INTAKE, sessions, store_rows, prefetch=4)
        log.info("results worker started")
        departments = HttpDepartments(settings.department_url, settings.department_secret)

        async def announce() -> None:
            await announce_due(sessions, clock)

        async def tell_departments() -> None:
            await deliver_due(sessions, clock, departments)

        # Side by side, so a slow department never delays a release.
        await asyncio.gather(every_second(announce), every_second(tell_departments))


async def every_second(one_pass: Callable[[], Awaitable[None]]) -> None:
    while True:
        try:
            use_trace_id()
            await one_pass()
        except Exception:
            log.exception("a results pass failed; retrying")
        await asyncio.sleep(1)


if __name__ == "__main__":
    asyncio.run(main())
