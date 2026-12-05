from app.services.allocation.api import build_router
from app.shared.service import create_service
from app.shared.staff import staff_token

app = create_service("allocation")
app.include_router(build_router(app.state.sessions, staff_token()))
