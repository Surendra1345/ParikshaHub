from app.shared.config import ServiceSettings


class ExamSettings(ServiceSettings):
    storage_url: str
    redis_url: str = "redis://redis:6379/0"
    faults_enabled: bool = False
