from app.shared.config import ServiceSettings


class RegistrationSettings(ServiceSettings):
    redis_url: str
    payment_gateway_url: str
    payment_gateway_secret: str
