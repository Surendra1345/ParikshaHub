"""What the finance desk watches: money taken, refunds and orders the gateway has not settled."""

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.services.registration.models import OPEN, Payment, Refund
from app.shared.staff import require_staff

LISTED = 50


def build_finance_router(sessions: async_sessionmaker, token: str) -> APIRouter:
    router = APIRouter(prefix="/finance", dependencies=[Depends(require_staff(token, "finance"))])

    @router.get("/summary")
    async def summary():
        async with sessions() as session:

            async def totals(model) -> list[dict]:
                query = select(model.status, func.count(), func.sum(model.amount_paise)).group_by(
                    model.status
                )
                return [
                    {"status": status, "count": count, "rupees": int(paise) // 100}
                    for status, count, paise in await session.execute(query.order_by(model.status))
                ]

            unsettled = await session.scalars(
                select(Payment).where(Payment.status.in_(OPEN)).order_by(Payment.created_at).limit(LISTED)
            )
            return {
                "payments": await totals(Payment),
                "refunds": await totals(Refund),
                "oldest_unsettled": [
                    {
                        "order_id": p.order_id,
                        "status": p.status,
                        "created_at": p.created_at,
                        "checks": p.checks,
                    }
                    for p in unsettled
                ],
            }

    return router
