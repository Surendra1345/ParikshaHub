from pydantic_settings import BaseSettings


class ServiceSettings(BaseSettings):
    """Read from the environment. The service refuses to start if a value is missing."""

    database_url: str
    rabbitmq_url: str
    db_pool_size: int = 2
    db_max_overflow: int = 10
