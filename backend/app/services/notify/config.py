from app.shared.config import ServiceSettings
from app.shared.mail import MailSettings


class NotifySettings(ServiceSettings, MailSettings):
    redis_url: str
    vendor_url: str
    # Messages a second sent to each vendor; 0 is no limit. A little under what the SMS vendor accepts.
    sms_per_second: int = 95
    whatsapp_per_second: int = 0
    alert_email: str = "scanning@parikshahub.test"
