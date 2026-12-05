from app.shared.config import ServiceSettings


class ResultsSettings(ServiceSettings):
    redis_url: str


class ResultsWorkerSettings(ResultsSettings):
    department_url: str
    department_secret: str
