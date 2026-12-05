from app.shared.config import ServiceSettings


class RegistrationSettings(ServiceSettings):
    redis_url: str
    payment_gateway_url: str
    payment_gateway_secret: str


class WebSettings(RegistrationSettings):
    """Only the web service signs candidates in; the payment worker does not hold the secret."""

    candidate_key_secret: str
    smtp_host: str = "mail"  # the test mail server in Docker
    smtp_port: int = 1025
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_starttls: bool = False
    mail_from: str = "ParikshaHub <no-reply@parikshahub.test>"
