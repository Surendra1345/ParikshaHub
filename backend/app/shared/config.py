from pydantic_settings import BaseSettings


class ServiceSettings(BaseSettings):
    """Read from the environment. The service refuses to start if a value is missing."""

    database_url: str
    rabbitmq_url: str
