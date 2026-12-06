"""Who has applied, for the exam controller. Seats, cards and messages come from their own services."""

from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, or_, select

from app.services.registration.models import Applicant
from app.services.registration.payments import Sessions
from app.shared.staff import require_staff

PAGE = 50


def build_applicant_router(sessions: Sessions, token: str) -> APIRouter:
    router = APIRouter(dependencies=[Depends(require_staff(token, "controller"))])

    @router.get("/staff/applicants")
    async def applicants(
        search: str = Query("", max_length=100),
        fee: Literal["all", "paid", "unpaid"] = "all",
        page: int = Query(1, ge=1, le=100_000),
    ):
        """Newest first, fifty at a time."""
        wanted = []
        if text := search.strip():
            columns = (Applicant.name, Applicant.email, Applicant.registration_no)
            wanted.append(or_(*(column.icontains(text, autoescape=True) for column in columns)))
        if fee != "all":
            paid = Applicant.status == "CONFIRMED"
            wanted.append(paid if fee == "paid" else ~paid)
        async with sessions() as session:
            counts = dict(
                (
                    await session.execute(select(Applicant.status, func.count()).group_by(Applicant.status))
                ).all()
            )
            matching = await session.scalar(select(func.count()).select_from(Applicant).where(*wanted))
            rows = (
                await session.scalars(
                    select(Applicant)
                    .where(*wanted)
                    .order_by(Applicant.applied_at.desc(), Applicant.id)
                    .offset((page - 1) * PAGE)
                    .limit(PAGE)
                )
            ).all()
        return {
            "total": sum(counts.values()),
            "paid": counts.get("CONFIRMED", 0),
            "matching": matching,
            "page_size": PAGE,
            "applicants": [
                {
                    "applicant_id": a.id,
                    "registration_no": a.registration_no,
                    "name": a.name,
                    "email": a.email,
                    "first_post": a.post_preferences[0] if a.post_preferences else None,
                    "home_district": a.home_district,
                    "paid": a.status == "CONFIRMED",
                    "applied_at": a.applied_at,
                }
                for a in rows
            ],
        }

    return router
