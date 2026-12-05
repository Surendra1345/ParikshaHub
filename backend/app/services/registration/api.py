import hashlib
import hmac
import secrets
from dataclasses import asdict
from datetime import date, timedelta, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator
from sqlalchemy import func, select

from app.services.registration import payments
from app.services.registration.gateway_client import PaymentGateway
from app.services.registration.models import Applicant, Payment, PaymentSignal, Refund
from app.shared.clock import Clock
from app.shared.districts import DISTRICTS
from app.shared.models import OutboxEvent
from app.shared.posts import BY_CODE, MAX_CHOICES, POSTS, qualifies
from app.shared.signing import HEADER, verify
from app.shared.staff import require_staff

TOKEN_HEADER = "x-applicant-token"
IST = timezone(timedelta(hours=5, minutes=30))
MINIMUM_AGE = 18


class NewApplication(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=100)
    guardian_name: str = Field(min_length=1, max_length=100)
    date_of_birth: date = Field(ge=date(1950, 1, 1))
    gender: Literal["female", "male", "other"]
    mobile: str = Field(pattern=r"^[6-9]\d{9}$")
    email: str = Field(max_length=200, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    address: str = Field(min_length=5, max_length=300)
    pincode: str = Field(pattern=r"^[1-9]\d{5}$")
    home_district: str
    qualification: Literal["10th", "12th", "diploma", "graduate", "postgraduate"]
    needs_wheelchair_access: bool = False
    needs_scribe: bool = False
    district_preferences: list[str] = Field(min_length=3, max_length=3)
    post_preferences: list[str] = Field(min_length=1, max_length=MAX_CHOICES)
    declaration: Literal[True]

    @field_validator("home_district")
    @classmethod
    def known_district(cls, value: str) -> str:
        if value not in DISTRICTS:
            raise ValueError("unknown district")
        return value

    @field_validator("district_preferences")
    @classmethod
    def three_different(cls, value: list[str]) -> list[str]:
        if len(set(value)) != 3 or not set(value) <= set(DISTRICTS):
            raise ValueError("give three different districts")
        return value

    @model_validator(mode="after")
    def eligible_posts(self):
        chosen = self.post_preferences
        if len(set(chosen)) != len(chosen) or not set(chosen) <= BY_CODE.keys():
            raise ValueError("choose different posts from the list")
        if not all(qualifies(self.qualification, BY_CODE[code]) for code in chosen):
            raise ValueError("your qualification is not enough for a chosen post")
        return self


def age_on(born: date, day: date) -> int:
    return day.year - born.year - ((day.month, day.day) < (born.month, born.day))


def check_age(body: NewApplication, now) -> None:
    if age_on(body.date_of_birth, now.astimezone(IST).date()) < MINIMUM_AGE:
        raise HTTPException(422, f"applicants must be at least {MINIMUM_AGE} years old")


class Callback(BaseModel):
    order_id: str
    status: Literal["SUCCESS", "FAILED"]
    amount_paise: int


DETAILS = tuple(f for f in NewApplication.model_fields if f != "declaration")


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def build_router(
    sessions: payments.Sessions, clock: Clock, gateway: PaymentGateway, secret: str, staff: str = ""
) -> APIRouter:
    router = APIRouter()
    machine_only = Depends(require_staff(staff))  # no role listed: no signed-in person either

    async def owner(applicant_id: UUID, token: str | None) -> Applicant:
        async with sessions() as session:
            applicant = await session.get(Applicant, applicant_id)
        # The same answer for "no such applicant" and "not yours" (invariant 10).
        if (
            applicant is None
            or token is None
            or not hmac.compare_digest(applicant.token_hash, hash_token(token))
        ):
            raise HTTPException(404, "application not found")
        return applicant

    @router.get("/posts")
    async def posts():
        """Public: what can be applied for."""
        return [asdict(post) for post in POSTS]

    @router.post("/applications", status_code=201, dependencies=[machine_only])
    async def apply(body: NewApplication):
        """For the scenario runner and operators. Candidates register through /accounts."""
        now = await clock.now()
        check_age(body, now)
        token = secrets.token_urlsafe(24)
        async with sessions.begin() as session:
            applicant = Applicant(
                token_hash=hash_token(token),
                applied_at=now,
                status="PENDING_FEE",
                **body.model_dump(exclude={"declaration"}),
            )
            session.add(applicant)
        return {"applicant_id": applicant.id, "token": token}

    @router.post("/applications/{applicant_id}/payment")
    async def pay(applicant_id: UUID, x_applicant_token: str | None = Header(None)):
        await owner(applicant_id, x_applicant_token)
        payment = await payments.start_payment(sessions, clock, gateway, applicant_id)
        return {"order_id": payment.order_id, "status": payment.status}

    @router.get("/applications/{applicant_id}")
    async def view(applicant_id: UUID, x_applicant_token: str | None = Header(None)):
        applicant = await owner(applicant_id, x_applicant_token)
        async with sessions() as session:
            orders = (
                await session.scalars(
                    select(Payment).where(Payment.applicant_id == applicant_id).order_by(Payment.created_at)
                )
            ).all()
            ids = [order.order_id for order in orders]
            signals = (
                await session.scalars(select(PaymentSignal).where(PaymentSignal.order_id.in_(ids)))
            ).all()
            refunds = (await session.scalars(select(Refund).where(Refund.order_id.in_(ids)))).all()
            settled = await session.scalar(
                select(func.count())
                .select_from(OutboxEvent)
                .where(OutboxEvent.type == "FeeSettled", OutboxEvent.aggregate_id == str(applicant_id))
            )
        return {
            "applicant_id": applicant.id,
            "status": applicant.status,
            "registration_no": applicant.registration_no,
            "applied_at": applicant.applied_at,
            **{field: getattr(applicant, field) for field in DETAILS},
            "payments": [
                {
                    "order_id": p.order_id,
                    "status": p.status,
                    "amount_paise": p.amount_paise,
                    "paid_at": min(
                        (
                            s.received_at
                            for s in signals
                            if s.order_id == p.order_id and s.status == "SUCCESS"
                        ),
                        default=None,
                    ),
                }
                for p in orders
            ],
            "signals": [{"order_id": s.order_id, "source": s.source, "status": s.status} for s in signals],
            "refunds": [{"order_id": r.order_id, "status": r.status} for r in refunds],
            "fee_settled_events": settled,
        }

    @router.post("/payments/callback")
    async def callback(request: Request):
        raw = await request.body()
        if not verify(secret, raw, request.headers.get(HEADER)):
            raise HTTPException(401, "bad signature")
        try:
            body = Callback.model_validate_json(raw)
        except ValidationError as error:
            raise HTTPException(422, "unreadable callback") from error
        try:
            status = await payments.apply_signal(
                sessions, clock, body.order_id, body.status, "callback", body.amount_paise
            )
        except payments.NotFound as error:
            raise HTTPException(404, "unknown order") from error
        except payments.AmountMismatch as error:
            raise HTTPException(409, "amount does not match the order") from error
        return {"status": status}

    return router
