from app.shared.config import ServiceSettings


class NotifySettings(ServiceSettings):
    redis_url: str
    vendor_url: str
