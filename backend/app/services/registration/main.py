from redis.asyncio import Redis

from app.services.registration.api import build_router
from app.services.registration.config import RegistrationSettings
from app.services.registration.finance import build_finance_router
from app.services.registration.gateway_client import HttpPaymentGateway
from app.shared.clock import SharedClock
from app.shared.service import create_service
from app.shared.staff import staff_token

settings = RegistrationSettings()
app = create_service("registration")
app.include_router(
    build_router(
        app.state.sessions,
        SharedClock(Redis.from_url(settings.redis_url)),
        HttpPaymentGateway(settings.payment_gateway_url),
        settings.payment_gateway_secret,
    )
)
app.include_router(build_finance_router(app.state.sessions, staff_token()))
