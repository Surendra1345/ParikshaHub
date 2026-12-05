"""Allocation worker: learns who has paid and runs allocations. Safe to run in several copies."""

import asyncio
import logging

import aio_pika
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.services.allocation.runs import execute_run, record_candidate
from app.shared.broker import ALLOCATION_INTAKE, ALLOCATION_RUN
from app.shared.config import ServiceSettings
from app.shared.consumer import consume
from app.shared.database import Database
from app.shared.logs import configure_logging

log = logging.getLogger("parikshahub.allocation-worker")


async def main() -> None:
    configure_logging()
    settings = ServiceSettings()
    sessions = async_sessionmaker(Database(settings.database_url).engine, expire_on_commit=False)
    connection = await aio_pika.connect_robust(settings.rabbitmq_url)
    async with connection:
        await consume(await connection.channel(), ALLOCATION_INTAKE, sessions, record_candidate, prefetch=50)
        await consume(await connection.channel(), ALLOCATION_RUN, sessions, execute_run, prefetch=1)
        log.info("allocation worker started")
        await asyncio.Future()


if __name__ == "__main__":
    asyncio.run(main())
