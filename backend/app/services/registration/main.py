from redis.asyncio import Redis

from app.services.registration.accounts import build_account_router
from app.services.registration.api import build_router
from app.services.registration.config import WebSettings
from app.services.registration.finance import build_finance_router
from app.services.registration.gateway_client import HttpPaymentGateway
from app.shared.clock import SharedClock
from app.shared.mail import SmtpMailer
from app.shared.service import create_service
from app.shared.staff import staff_token

settings = WebSettings()
clock = SharedClock(Redis.from_url(settings.redis_url))
app = create_service("registration")
app.include_router(
    build_router(
        app.state.sessions,
        clock,
        HttpPaymentGateway(settings.payment_gateway_url),
        settings.payment_gateway_secret,
        staff_token(),
    )
)
app.include_router(build_finance_router(app.state.sessions, staff_token()))
app.include_router(
    build_account_router(
        app.state.sessions,
        clock,
        settings.candidate_key_secret,
        SmtpMailer(
            settings.smtp_host,
            settings.smtp_port,
            settings.mail_from,
            settings.smtp_user,
            settings.smtp_password,
            settings.smtp_starttls,
        ),
    )
)
