from app.shared.config import ServiceSettings
from app.shared.mail import MailSettings


class NotifySettings(ServiceSettings, MailSettings):
    redis_url: str
    vendor_url: str
    # Messages a second sent to each vendor; 0 is no limit. A little under what the SMS vendor accepts.
    sms_per_second: int = 95
    whatsapp_per_second: int = 0
    alert_email: str = "scanning@parikshahub.test"
    # Real WhatsApp through Twilio, only for the numbers listed. Empty means the simulator for everyone.
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_whatsapp_from: str = "whatsapp:+14155238886"  # Twilio's shared sandbox number
    whatsapp_real_numbers: str = ""
