from fastapi import APIRouter, Depends

from app.services.notify.delivery import counts, unreached
from app.shared.service import create_service
from app.shared.staff import require_staff, staff_token

app = create_service("notify")
router = APIRouter(dependencies=[Depends(require_staff(staff_token(), "controller"))])


@router.get("/counts")
async def notification_counts():
    return await counts(app.state.sessions)


@router.get("/unreached")
async def unreached_candidates():
    return await unreached(app.state.sessions)


app.include_router(router)
