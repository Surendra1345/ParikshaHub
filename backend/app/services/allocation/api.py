from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.services.allocation import cards, runs
from app.services.allocation.allocate import Centre
from app.services.allocation.demo import demo_centres
from app.services.allocation.models import Run
from app.shared.districts import DISTRICTS
from app.shared.staff import require_staff


class CentreInput(BaseModel):
    id: str = Field(min_length=1, max_length=20)
    district: str
    capacity: int = Field(ge=0, le=5000)
    wheelchair_seats: int = Field(ge=0)
    scribe_places: int = Field(ge=0)


class Applicants(BaseModel):
    applicant_ids: list[UUID] = Field(max_length=100)


class DemoCentres(BaseModel):
    seed: int = 1
    count: int = Field(default=450, ge=30, le=450)


def build_router(sessions: runs.Sessions, token: str) -> APIRouter:
    router = APIRouter(dependencies=[Depends(require_staff(token, "controller"))])

    @router.post("/cards/status")
    async def card_status(body: Applicants):
        return await cards.statuses(sessions, body.applicant_ids)

    @router.get("/summary")
    async def summary():
        return await runs.summary(sessions)

    @router.post("/centres")
    async def centres(body: list[CentreInput]):
        for centre in body:
            if centre.district not in DISTRICTS or centre.wheelchair_seats > centre.capacity:
                raise HTTPException(
                    422, f"centre {centre.id} has an unknown district or too many accessible seats"
                )
        if len({c.id for c in body}) != len(body) or not body:
            raise HTTPException(422, "give each centre once")
        await runs.save_centres(sessions, [Centre(**c.model_dump()) for c in body])
        return {"saved": len(body)}

    @router.post("/centres/demo")
    async def demo(body: DemoCentres):
        await runs.save_centres(sessions, demo_centres(body.seed, body.count))
        return {"saved": body.count}

    @router.post("/centres/{centre_id}/close")
    async def close(centre_id: str):
        """Then run, activate and release: only the people seated there get new cards."""
        try:
            await runs.close_centre(sessions, centre_id)
        except runs.NotFound as error:
            raise HTTPException(404, "centre not found") from error
        return {"closed": centre_id}

    @router.post("/runs", status_code=202)
    async def start():
        return {"run_id": await runs.request_run(sessions)}

    @router.get("/runs/{run_id}")
    async def view(run_id: UUID):
        async with sessions() as session:
            run = await session.get(Run, run_id)
        if run is None:
            raise HTTPException(404, "run not found")
        return runs.run_view(run)

    @router.post("/runs/{run_id}/activate")
    async def activate(run_id: UUID):
        try:
            await runs.activate(sessions, run_id)
        except runs.NotFound as error:
            raise HTTPException(404, "run not found") from error
        except runs.NotActivatable as error:
            raise HTTPException(409, str(error)) from error
        return {"status": "ACTIVE"}

    @router.post("/cards/generate", status_code=202)
    async def generate_cards():
        try:
            return await cards.generate(sessions)
        except cards.NoActiveRun as error:
            raise HTTPException(409, "activate an allocation run first") from error

    @router.post("/cards/{applicant_id}/regenerate", status_code=202)
    async def regenerate_card(applicant_id: UUID):
        """A new version of one card, made ahead of the bulk run."""
        try:
            return await cards.regenerate(sessions, applicant_id)
        except cards.NoActiveRun as error:
            raise HTTPException(409, "activate an allocation run first") from error
        except cards.NoSeat as error:
            raise HTTPException(404, "this candidate has no seat in the active run") from error

    @router.get("/cards/progress")
    async def card_progress():
        return await cards.progress(sessions)

    return router
