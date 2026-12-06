"""Payment worker: reconciles open orders and sends refunds. Safe to run in several copies."""

import asyncio
import logging

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.services.registration.config import RegistrationSettings
from app.services.registration.gateway_client import HttpPaymentGateway
from app.services.registration.payments import reconcile_once, refund_once
from app.shared.clock import SharedClock
from app.shared.database import Database
from app.shared.logs import configure_logging
from app.shared.trace import use_trace_id

log = logging.getLogger("parikshahub.payment-worker")


async def main() -> None:
    configure_logging()
    settings = RegistrationSettings()
    sessions = async_sessionmaker(Database(settings.database_url).engine, expire_on_commit=False)
    clock = SharedClock(Redis.from_url(settings.redis_url))
    gateway = HttpPaymentGateway(settings.payment_gateway_url)
    log.info("payment worker started")
    while True:
        try:
            use_trace_id()
            await reconcile_once(sessions, clock, gateway)
            await refund_once(sessions, clock, gateway)
        except Exception:
            log.exception("payment worker pass failed; retrying")
        await asyncio.sleep(1)


if __name__ == "__main__":
    asyncio.run(main())
