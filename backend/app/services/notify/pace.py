"""Keeps all copies of the notify worker together under a vendor's limit."""

import asyncio

from redis.asyncio import Redis

# Hands out the next free moment for one message. Redis's own clock, so copies agree.
_RESERVE = """
local t = redis.call('TIME')
local now = t[1] + t[2] / 1000000
local slot = math.max(tonumber(redis.call('GET', KEYS[1]) or '0'), now)
redis.call('SET', KEYS[1], string.format('%.6f', slot + tonumber(ARGV[1])), 'EX', 600)
return tostring(slot - now)
"""


class RedisPace:
    def __init__(self, redis: Redis, per_second: dict[str, int]) -> None:
        self.redis = redis
        self.per_second = per_second  # a channel without a limit is not held back

    async def wait(self, channel: str) -> None:
        limit = self.per_second.get(channel, 0)
        if limit > 0:
            delay = float(await self.redis.eval(_RESERVE, 1, f"pace:{channel}", 1 / limit))
            if delay > 0:
                await asyncio.sleep(delay)
