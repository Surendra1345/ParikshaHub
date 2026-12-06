from fastapi import Request, Response
from redis.asyncio import Redis

from app.services.exam.api import build_router
from app.services.exam.config import ExamSettings
from app.shared.faults import EXAM_DOWN
from app.shared.service import create_service
from app.shared.staff import staff_token
from app.shared.storage import S3Storage

settings = ExamSettings()
app = create_service("exam")
app.include_router(build_router(app.state.sessions, S3Storage(settings.storage_url, "sheets"), staff_token()))

if settings.faults_enabled:
    switches = Redis.from_url(settings.redis_url)

    @app.middleware("http")
    async def switched_off(request: Request, call_next):
        """Fault switch: shows what keeps working while this service is down."""
        if request.url.path not in ("/health", "/ready") and await switches.exists(EXAM_DOWN):
            return Response('{"detail":"service unavailable"}', 503, media_type="application/json")
        return await call_next(request)
