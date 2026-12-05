from app.shared.config import ServiceSettings


class CardSettings(ServiceSettings):
    storage_url: str
    card_secret: str
    public_url: str = "http://127.0.0.1:5173"
    redis_url: str = "redis://redis:6379/0"
    faults_enabled: bool = False
