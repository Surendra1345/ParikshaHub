from app.services.exam.api import build_router
from app.services.exam.config import ExamSettings
from app.shared.service import create_service
from app.shared.staff import staff_token
from app.shared.storage import S3Storage

settings = ExamSettings()
app = create_service("exam")
app.include_router(build_router(app.state.sessions, S3Storage(settings.storage_url, "sheets"), staff_token()))
