"""The fee rules. Every function here is safe to repeat and to run concurrently.

Lock order is always applicant first, then payment, so two requests cannot deadlock.
"""

import logging
from datetime import timedelta
from uuid import UUID, uuid4

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.services.registration.gateway_client import GatewayUnavailable, PaymentGateway
from app.services.registration.models import OPEN, Applicant, Payment, PaymentSignal, Refund
from app.shared.clock import Clock
from app.shared.lookup import lookup_hash
from app.shared.outbox import add_event

log = logging.getLogger("parikshahub.payments")

FEE_PAISE = 50_000
CHECK_DELAYS = (30, 120, 600, 3600)  # seconds; the last one repeats

Sessions = async_sessionmaker[AsyncSession]


class NotFound(Exception):
    pass


class AmountMismatch(Exception):
    pass


async def start_payment(
    sessions: Sessions, clock: Clock, gateway: PaymentGateway, applicant_id: UUID
) -> Payment:
    """Returns the applicant's captured or open order, creating one only if there is neither."""
    now = await clock.now()
    async with sessions.begin() as session:
        if await session.get(Applicant, applicant_id, with_for_update=True) is None:
            raise NotFound
        existing = await session.scalar(
            select(Payment)
            .where(Payment.applicant_id == applicant_id, Payment.status.in_(("CAPTURED", *OPEN)))
            .order_by(Payment.status != "CAPTURED")
            .limit(1)
        )
        if existing:
            return existing
        payment = Payment(
            order_id=f"fee-{uuid4().hex}",
            applicant_id=applicant_id,
            amount_paise=FEE_PAISE,
            status="CREATED",
            created_at=now,
            next_check_at=now + timedelta(seconds=CHECK_DELAYS[0]),
        )
        session.add(payment)

    # The order is saved before the gateway hears of it, so a crash here leaves something to reconcile.
    try:
        await gateway.create_order(payment.order_id, str(applicant_id), payment.amount_paise)
    except GatewayUnavailable:
        log.warning("gateway gave no answer for %s; it stays pending", payment.order_id)

    async with sessions.begin() as session:
        await session.execute(
            update(Payment)
            .where(Payment.order_id == payment.order_id, Payment.status == "CREATED")
            .values(status="PENDING")
        )
        return await session.get_one(Payment, payment.order_id)


async def apply_signal(
    sessions: Sessions,
    clock: Clock,
    order_id: str,
    status: str,
    source: str,
    amount_paise: int | None = None,
) -> str:
    """Applies one thing the gateway said. Success from either source counts, and counts once."""
    now = await clock.now()
    async with sessions.begin() as session:
        payment = await session.get(Payment, order_id)
        if payment is None:
            raise NotFound
        applicant = await session.get_one(Applicant, payment.applicant_id, with_for_update=True)
        await session.refresh(payment, with_for_update=True)
        if amount_paise is not None and amount_paise != payment.amount_paise:
            raise AmountMismatch
        session.add(PaymentSignal(order_id=order_id, source=source, status=status, received_at=now))

        if status == "SUCCESS":
            if payment.status in ("CAPTURED", "DUPLICATE_CAPTURE"):
                return payment.status
            already_paid = await session.scalar(
                select(Payment.order_id).where(
                    Payment.applicant_id == applicant.id, Payment.status == "CAPTURED"
                )
            )
            if already_paid:
                payment.status = "DUPLICATE_CAPTURE"
                session.add(
                    Refund(
                        order_id=order_id,
                        amount_paise=payment.amount_paise,
                        status="PENDING",
                        next_attempt_at=now,
                    )
                )
                log.error("ALERT second capture %s for applicant %s; refunding", order_id, applicant.id)
            else:
                payment.status = "CAPTURED"
                applicant.status = "CONFIRMED"
                add_event(
                    session,
                    "FeeSettled",
                    str(applicant.id),
                    {
                        "applicant_id": str(applicant.id),
                        "name": applicant.name,
                        "registration_no": applicant.registration_no or "",
                        "date_of_birth": applicant.date_of_birth.isoformat(),
                        "token_hash": applicant.token_hash,
                        "lookup_hash": lookup_hash(applicant.registration_no, applicant.date_of_birth)
                        if applicant.registration_no
                        else "",
                        "mobile": applicant.mobile,
                        "email": applicant.email,
                        "district_preferences": applicant.district_preferences,
                        "post_preferences": applicant.post_preferences,
                        "needs_wheelchair_access": applicant.needs_wheelchair_access,
                        "needs_scribe": applicant.needs_scribe,
                        "applied_at": applicant.applied_at.isoformat(),
                    },
                    occurred_at=now,
                )
        elif status == "FAILED" and payment.status in OPEN:
            if source == "query":
                payment.status = "FAILED"
            else:
                payment.next_check_at = now  # a failure callback is confirmed by asking
        return payment.status


async def _has_paid(sessions: Sessions, applicant_id: UUID) -> bool:
    async with sessions() as session:
        return (await session.get_one(Applicant, applicant_id)).status == "CONFIRMED"


async def reconcile_once(sessions: Sessions, clock: Clock, gateway: PaymentGateway) -> int:
    """Asks the gateway about open orders that are due."""
    now = await clock.now()
    async with sessions.begin() as session:
        due = (
            await session.scalars(
                select(Payment)
                .where(Payment.status.in_(OPEN), Payment.next_check_at <= now)
                .limit(50)
                .with_for_update(skip_locked=True)
            )
        ).all()
        for payment in due:
            payment.checks += 1
            delay = CHECK_DELAYS[min(payment.checks, len(CHECK_DELAYS) - 1)]
            payment.next_check_at = now + timedelta(seconds=delay)
            if payment.checks == len(CHECK_DELAYS) + 1:
                log.error("ALERT payment %s is still unresolved", payment.order_id)

    for payment in due:
        try:
            status = await gateway.order_status(payment.order_id)
            if status == "NOT_FOUND" and await _has_paid(sessions, payment.applicant_id):
                # It never arrived and is no longer wanted, so it must not be sent again.
                await apply_signal(sessions, clock, payment.order_id, "FAILED", "query")
            elif status == "NOT_FOUND":
                # It never arrived. Sending the same order ID again cannot charge twice.
                await gateway.create_order(payment.order_id, str(payment.applicant_id), payment.amount_paise)
            else:
                await apply_signal(sessions, clock, payment.order_id, status, "query")
        except GatewayUnavailable:
            log.warning("could not check %s; will retry", payment.order_id)
    return len(due)


async def refund_once(sessions: Sessions, clock: Clock, gateway: PaymentGateway) -> int:
    """Sends due refunds. The refund ID is the gateway idempotency key, so a retry cannot pay twice."""
    now = await clock.now()
    async with sessions.begin() as session:
        due = (
            await session.scalars(
                select(Refund)
                .where(Refund.status == "PENDING", Refund.next_attempt_at <= now)
                .limit(50)
                .with_for_update(skip_locked=True)
            )
        ).all()
        for refund in due:
            refund.next_attempt_at = now + timedelta(seconds=60)

    for refund in due:
        try:
            await gateway.refund(refund.order_id, str(refund.id), refund.amount_paise)
        except GatewayUnavailable:
            log.warning("refund %s got no answer; will retry", refund.id)
            continue
        async with sessions.begin() as session:
            await session.execute(update(Refund).where(Refund.id == refund.id).values(status="REFUNDED"))
    return len(due)
