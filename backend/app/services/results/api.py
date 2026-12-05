from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException

from app.services.results import publication
from app.shared.clock import Clock
from app.shared.staff import require_staff


def build_router(sessions: publication.Sessions, clock: Clock, token: str) -> APIRouter:
    router = APIRouter()

    @router.get("/results/{applicant_id}")
    async def result(applicant_id: UUID, x_applicant_token: str = Header("")):
        found = await publication.lookup(sessions, clock, applicant_id, x_applicant_token)
        if found is None:
            raise HTTPException(404, "no result found")
        return found

    department_only = Depends(require_staff(token, "department"))

    @router.get("/selections")
    async def selections(department: str | None = None, who: dict = department_only):
        # A signed-in department sees its own list whatever it asks for.
        chosen = who["scope"] or department
        if not chosen:
            raise HTTPException(422, "name a department")
        return await publication.selections(sessions, clock, chosen)

    return router
