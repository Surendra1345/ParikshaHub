"""Scoring worker: scores batches and builds merit lists. Run as many copies as needed."""

import asyncio
import logging
import os

import aio_pika
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.services.exam.config import ExamSettings
from app.services.exam.scoring import build_revision, make_batch_scorer, record_candidate
from app.shared.broker import EXAM_INTAKE, MERIT, SCORING
from app.shared.consumer import consume
from app.shared.database import Database
from app.shared.logs import configure_logging

log = logging.getLogger("parikshahub.scoring-worker")


def crash_switch(redis: Redis):
    """Fault switch for the scenario runner: kills this process with a batch scored but not saved."""

    async def before_save(version: int) -> None:
        key = f"fault:scoring:{version}"
        if await redis.exists(key) and await redis.decr(key) >= 0:
            log.error("injected fault: killing the scoring worker before it saves")
            os._exit(137)

    return before_save


async def main() -> None:
    configure_logging()
    settings = ExamSettings()
    sessions = async_sessionmaker(Database(settings.database_url).engine, expire_on_commit=False)
    switch = crash_switch(Redis.from_url(settings.redis_url)) if settings.faults_enabled else None
    connection = await aio_pika.connect_robust(settings.rabbitmq_url)
    async with connection:
        await consume(await connection.channel(), EXAM_INTAKE, sessions, record_candidate, prefetch=50)
        await consume(await connection.channel(), SCORING, sessions, make_batch_scorer(switch), prefetch=2)
        await consume(await connection.channel(), MERIT, sessions, build_revision, prefetch=1)
        log.info("scoring worker started")
        await asyncio.Future()


if __name__ == "__main__":
    asyncio.run(main())
