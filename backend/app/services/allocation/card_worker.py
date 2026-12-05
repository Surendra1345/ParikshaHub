"""Admit card worker. Run several copies; each takes whole batches from the queue."""

import asyncio
import logging
import os
from uuid import UUID

import aio_pika
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.services.allocation.cards import make_batch_handler
from app.services.allocation.config import CardSettings
from app.shared.broker import ADMIT_CARDS
from app.shared.consumer import consume
from app.shared.database import Database
from app.shared.logs import configure_logging
from app.shared.storage import S3Storage

log = logging.getLogger("parikshahub.admit-card-worker")


def crash_switch(redis: Redis):
    """Fault switch for the scenario runner: really kills this process halfway through a batch."""

    async def before_card(run_id: UUID, position: int, size: int) -> None:
        if position != size // 2:
            return
        key = f"fault:admitcard:{run_id}"
        if await redis.exists(key) and await redis.decr(key) >= 0:
            log.error("injected fault: killing the worker after %d of %d cards", position, size)
            os._exit(137)

    return before_card


async def main() -> None:
    configure_logging()
    settings = CardSettings()
    sessions = async_sessionmaker(Database(settings.database_url).engine, expire_on_commit=False)
    handler = make_batch_handler(
        S3Storage(settings.storage_url, "admit-cards"),
        settings.public_url,
        settings.card_secret,
        crash_switch(Redis.from_url(settings.redis_url)) if settings.faults_enabled else None,
    )
    connection = await aio_pika.connect_robust(settings.rabbitmq_url)
    async with connection:
        await consume(await connection.channel(), ADMIT_CARDS, sessions, handler, prefetch=2)
        log.info("admit card worker started")
        await asyncio.Future()


if __name__ == "__main__":
    asyncio.run(main())
