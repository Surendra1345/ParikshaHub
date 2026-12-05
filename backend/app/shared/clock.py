from datetime import UTC, datetime, timedelta
from typing import Protocol

from redis.asyncio import Redis

OFFSET_KEY = "clock:offset_seconds"


class Clock(Protocol):
    async def now(self) -> datetime: ...


class SystemClock:
    async def now(self) -> datetime:
        return datetime.now(UTC)


class SharedClock:
    """Real time plus an offset kept in Redis, so every service can be moved in time together."""

    def __init__(self, redis: Redis) -> None:
        self.redis = redis

    async def now(self) -> datetime:
        offset = await self.redis.get(OFFSET_KEY)
        return datetime.now(UTC) + timedelta(seconds=float(offset or 0))

    async def set(self, moment: datetime) -> None:
        if moment.tzinfo is None:
            raise ValueError("The clock needs a time with a time zone")
        await self.redis.set(OFFSET_KEY, (moment - datetime.now(UTC)).total_seconds())

    async def reset(self) -> None:
        await self.redis.delete(OFFSET_KEY)
