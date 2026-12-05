"""Ingest worker: reads uploaded sheet images. Safe to run in several copies."""

import asyncio
import logging

import aio_pika
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.services.exam.config import ExamSettings
from app.services.exam.ingest import make_reader
from app.shared.broker import SHEET_INGEST
from app.shared.consumer import consume
from app.shared.database import Database
from app.shared.logs import configure_logging
from app.shared.storage import S3Storage

log = logging.getLogger("parikshahub.ingest-worker")


async def main() -> None:
    configure_logging()
    settings = ExamSettings()
    sessions = async_sessionmaker(Database(settings.database_url).engine, expire_on_commit=False)
    connection = await aio_pika.connect_robust(settings.rabbitmq_url)
    async with connection:
        reader = make_reader(S3Storage(settings.storage_url, "sheets"))
        await consume(await connection.channel(), SHEET_INGEST, sessions, reader, prefetch=10)
        log.info("ingest worker started")
        await asyncio.Future()


if __name__ == "__main__":
    asyncio.run(main())
