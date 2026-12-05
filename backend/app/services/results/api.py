from uuid import UUID

from fastapi import APIRouter, Header, HTTPException

from app.services.results import publication
from app.shared.clock import Clock


def build_router(sessions: publication.Sessions, clock: Clock) -> APIRouter:
    router = APIRouter()

    @router.get("/results/{applicant_id}")
    async def result(applicant_id: UUID, x_applicant_token: str = Header("")):
        found = await publication.lookup(sessions, clock, applicant_id, x_applicant_token)
        if found is None:
            raise HTTPException(404, "no result found")
        return found

    return router
