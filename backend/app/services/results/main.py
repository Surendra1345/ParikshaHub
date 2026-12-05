from redis.asyncio import Redis

from app.services.results.api import build_router
from app.services.results.config import ResultsSettings
from app.shared.clock import SharedClock
from app.shared.service import create_service

settings = ResultsSettings()
app = create_service("results")
app.include_router(build_router(app.state.sessions, SharedClock(Redis.from_url(settings.redis_url))))
