import hashlib
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from app.services.notify.delivery import counts, own_messages, statuses, unreached
from app.shared.service import create_service
from app.shared.staff import require_staff, staff_token

app = create_service("notify")
router = APIRouter(dependencies=[Depends(require_staff(staff_token(), "controller"))])
candidate = APIRouter()


class Applicants(BaseModel):
    applicant_ids: list[UUID] = Field(max_length=100)


@router.get("/counts")
async def notification_counts():
    return await counts(app.state.sessions)


@router.get("/unreached")
async def unreached_candidates():
    return await unreached(app.state.sessions)


@router.post("/notices/status")
async def notice_status(body: Applicants):
    return await statuses(app.state.sessions, body.applicant_ids)


@candidate.get("/messages/mine/{applicant_id}")
async def my_messages(applicant_id: UUID, x_applicant_token: str | None = Header(None)):
    given = hashlib.sha256((x_applicant_token or "").encode()).hexdigest()
    messages = await own_messages(app.state.sessions, applicant_id, given)
    # The same answer for "unknown" and "not yours" (invariant 10).
    if messages is None:
        raise HTTPException(404, "no messages found")
    return messages


app.include_router(router)
app.include_router(candidate)
