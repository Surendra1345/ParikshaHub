import asyncio
import contextlib

from fastapi import FastAPI
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.shared.app import create_app
from app.shared.broker import Publisher
from app.shared.config import ServiceSettings
from app.shared.database import Database
from app.shared.outbox import run_relay


def create_service(name: str) -> FastAPI:
    """A service with its own database and a relay that publishes its outbox."""
    settings = ServiceSettings()
    database = Database(settings.database_url, settings.db_pool_size, settings.db_max_overflow)
    sessions = async_sessionmaker(database.engine, expire_on_commit=False)
    publisher = Publisher(settings.rabbitmq_url)
    tasks: list[asyncio.Task] = []

    async def start() -> None:
        tasks.append(asyncio.create_task(run_relay(sessions, publisher.publish)))

    async def stop() -> None:
        for task in tasks:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        await publisher.close()
        await database.close()

    app = create_app(name, checks={"database": database.check}, on_start=start, on_stop=stop)
    app.state.sessions = sessions
    return app
