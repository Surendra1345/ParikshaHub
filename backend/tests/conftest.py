import os
import uuid

import aio_pika
import pytest
from redis.asyncio import Redis
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.services.allocation.models import AllocationBase
from app.services.exam.models import ExamBase
from app.services.notify.models import NotifyBase
from app.services.registration.models import RegistrationBase
from app.services.results.models import ResultsBase
from app.shared.models import Base


def required(name: str) -> str:
    value = os.environ.get(name)
    if value:
        return value
    if os.environ.get("REQUIRE_INTEGRATION"):
        pytest.fail(f"{name} is not set")
    pytest.skip("needs the Docker services: docker compose run --rm --build tests")


@pytest.fixture
async def sessions():
    """A throwaway database for each test."""
    admin_url = make_url(required("TEST_ADMIN_DATABASE_URL"))
    name = f"test_{uuid.uuid4().hex}"
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f"CREATE DATABASE {name}"))
    engine = create_async_engine(admin_url.set(database=name))
    try:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
            await connection.run_sync(RegistrationBase.metadata.create_all)
            await connection.run_sync(AllocationBase.metadata.create_all)
            await connection.run_sync(ExamBase.metadata.create_all)
            await connection.run_sync(ResultsBase.metadata.create_all)
            await connection.run_sync(NotifyBase.metadata.create_all)
        yield async_sessionmaker(engine, expire_on_commit=False)
    finally:
        await engine.dispose()
        with admin.connect() as connection:
            connection.execute(text(f"DROP DATABASE {name} WITH (FORCE)"))
        admin.dispose()


@pytest.fixture
def rabbitmq_url() -> str:
    return required("TEST_RABBITMQ_URL")


@pytest.fixture
async def channel(rabbitmq_url):
    connection = await aio_pika.connect(rabbitmq_url)
    try:
        yield await connection.channel()
    finally:
        await connection.close()


@pytest.fixture
async def redis():
    client = Redis.from_url(required("TEST_REDIS_URL"))
    try:
        yield client
    finally:
        await client.aclose()
