from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from app.services.results import departments, publication
from app.shared.clock import Clock
from app.shared.lookup import lookup_hash
from app.shared.staff import require_staff


class Find(BaseModel):
    registration_no: str = Field(max_length=20)
    date_of_birth: date


def build_router(sessions: publication.Sessions, clock: Clock, token: str) -> APIRouter:
    router = APIRouter()

    @router.post("/results/lookup")
    async def by_registration(body: Find):
        """For result day: needs neither a sign-in nor the registration service."""
        found = await publication.find(sessions, clock, lookup_hash(body.registration_no, body.date_of_birth))
        if found is None:
            raise HTTPException(404, "no published result matches these details")
        return found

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

    watchers = Depends(require_staff(token, "department", "controller"))

    @router.get("/department-notices")
    async def department_notices(department: str | None = None, who: dict = watchers):
        return await departments.notices(sessions, who["scope"] or department)

    return router
