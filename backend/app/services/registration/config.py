from app.shared.config import ServiceSettings


class RegistrationSettings(ServiceSettings):
    redis_url: str
    payment_gateway_url: str
    payment_gateway_secret: str


class WebSettings(RegistrationSettings):
    """Only the web service signs candidates in; the payment worker does not hold the secret."""

    candidate_key_secret: str
    demo_otp_on_screen: bool = False  # shows the code to whoever asked for it
    password_reset_enabled: bool = True
