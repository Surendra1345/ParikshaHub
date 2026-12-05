from app.shared.config import ServiceSettings
from app.shared.mail import MailSettings


class NotifySettings(ServiceSettings, MailSettings):
    redis_url: str
    vendor_url: str
