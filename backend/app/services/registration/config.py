from app.shared.config import ServiceSettings
from app.shared.mail import MailSettings


class RegistrationSettings(ServiceSettings):
    redis_url: str
    payment_gateway_url: str
    payment_gateway_secret: str


class WebSettings(RegistrationSettings, MailSettings):
    """Only the web service signs candidates in; the payment worker does not hold the secret."""

    candidate_key_secret: str
