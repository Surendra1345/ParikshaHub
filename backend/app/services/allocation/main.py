from app.services.allocation.api import build_router
from app.services.allocation.card_api import build_card_router
from app.services.allocation.config import CardSettings
from app.shared.service import create_service
from app.shared.staff import staff_token
from app.shared.storage import S3Storage

settings = CardSettings()
app = create_service("allocation")
app.include_router(build_router(app.state.sessions, staff_token()))
app.include_router(
    build_card_router(
        app.state.sessions, S3Storage(settings.storage_url, "admit-cards"), settings.card_secret
    )
)
