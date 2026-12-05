"""Notification worker: queues notices for published results, sends them and follows receipts."""

import asyncio
import logging
from collections.abc import Awaitable, Callable

import aio_pika
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.services.notify.config import NotifySettings
from app.services.notify.delivery import (
    check_once,
    mail_once,
    queue_card_notices,
    queue_notices,
    record_contact,
    send_once,
)
from app.services.notify.vendor import HttpVendor
from app.shared.broker import NOTIFY_CARDS, NOTIFY_INTAKE, NOTIFY_RESULTS
from app.shared.clock import SharedClock
from app.shared.consumer import consume
from app.shared.database import Database
from app.shared.logs import configure_logging
from app.shared.trace import use_trace_id

log = logging.getLogger("parikshahub.notify-worker")


async def main() -> None:
    configure_logging()
    settings = NotifySettings()
    sessions = async_sessionmaker(Database(settings.database_url).engine, expire_on_commit=False)
    clock = SharedClock(Redis.from_url(settings.redis_url))
    vendor = HttpVendor(settings.vendor_url)
    connection = await aio_pika.connect_robust(settings.rabbitmq_url)
    async with connection:
        await consume(await connection.channel(), NOTIFY_INTAKE, sessions, record_contact, prefetch=50)
        await consume(await connection.channel(), NOTIFY_RESULTS, sessions, queue_notices, prefetch=4)
        await consume(await connection.channel(), NOTIFY_CARDS, sessions, queue_card_notices, prefetch=4)
        log.info("notify worker started")
        mailer = settings.mailer()

        async def phones() -> int:
            return await send_once(sessions, clock, vendor) + await check_once(sessions, clock, vendor)

        async def mail() -> int:
            return await mail_once(sessions, clock, mailer)

        # Side by side, so a slow mail server never holds up phone messages.
        await asyncio.gather(forever(phones), forever(mail))


async def forever(one_pass: Callable[[], Awaitable[int]]) -> None:
    while True:
        try:
            use_trace_id()
            busy = await one_pass()
        except Exception:
            log.exception("notification pass failed; retrying")
            busy = 0
        if not busy:
            await asyncio.sleep(1)


if __name__ == "__main__":
    asyncio.run(main())
