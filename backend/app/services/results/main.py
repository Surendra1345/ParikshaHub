from redis.asyncio import Redis

from app.services.results.api import build_router
from app.services.results.config import ResultsSettings
from app.shared.clock import SharedClock
from app.shared.service import create_service
from app.shared.staff import staff_token

settings = ResultsSettings()
app = create_service("results")
clock = SharedClock(Redis.from_url(settings.redis_url))
app.include_router(build_router(app.state.sessions, clock, staff_token()))
