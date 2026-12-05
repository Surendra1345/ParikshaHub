import asyncio
import json
import random
from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.services.registration import payments
from app.services.registration.api import build_router
from app.services.registration.gateway_client import GatewayUnavailable
from app.services.registration.models import Applicant, Payment, PaymentSignal, Refund
from app.shared.districts import DISTRICTS
from app.shared.models import OutboxEvent
from app.shared.signing import HEADER, sign


class FakeClock:
    def __init__(self) -> None:
        self.time = datetime(2026, 12, 5, 6, 0, tzinfo=UTC)

    async def now(self) -> datetime:
        return self.time

    def advance(self, **kwargs) -> None:
        self.time += timedelta(**kwargs)


class FakeGateway:
    def __init__(self) -> None:
        self.orders: dict[str, str] = {}
        self.refunds: dict[str, str] = {}
        self.create_fails = False
        self.lose_request = False
        self.refund_answer_lost = False

    async def create_order(self, order_id, reference, amount_paise):
        if not self.lose_request:
            self.orders.setdefault(order_id, "SUCCESS")
        if self.create_fails or self.lose_request:
            raise GatewayUnavailable("timeout")

    async def order_status(self, order_id):
        return self.orders.get(order_id, "NOT_FOUND")

    async def refund(self, order_id, idempotency_key, amount_paise):
        self.refunds[idempotency_key] = order_id
        if self.refund_answer_lost:
            raise GatewayUnavailable("timeout after refunding")


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def gateway():
    return FakeGateway()


async def new_applicant(sessions):
    async with sessions.begin() as session:
        applicant = Applicant(
            token_hash="x",
            name="Demo",
            guardian_name="Demo Guardian",
            gender="other",
            mobile="9000000000",
            email="candidate@example.com",
            address="1 Demo Street",
            pincode="500001",
            home_district=DISTRICTS[0],
            qualification="graduate",
            needs_wheelchair_access=False,
            needs_scribe=False,
            post_preferences=["D01-JA"],
            date_of_birth=date(2000, 1, 1),
            district_preferences=["a", "b", "c"],
            applied_at=datetime.now(UTC),
            status="PENDING_FEE",
        )
        session.add(applicant)
    return applicant.id


async def statuses(sessions, applicant_id):
    async with sessions() as session:
        query = (
            select(Payment.status).where(Payment.applicant_id == applicant_id).order_by(Payment.created_at)
        )
        return list(await session.scalars(query))


async def total(sessions, model, *where):
    async with sessions() as session:
        return await session.scalar(select(func.count()).select_from(model).where(*where))


async def settled(sessions, applicant_id):
    return await total(sessions, OutboxEvent, OutboxEvent.aggregate_id == str(applicant_id))


@pytest.mark.integration
async def test_scenario_1_timeout_then_two_callbacks_one_an_hour_late(sessions, clock, gateway):
    applicant = await new_applicant(sessions)
    gateway.create_fails = True
    payment = await payments.start_payment(sessions, clock, gateway, applicant)
    assert payment.status == "PENDING"

    await payments.apply_signal(sessions, clock, payment.order_id, "SUCCESS", "callback", 50_000)
    clock.advance(hours=1)
    await payments.apply_signal(sessions, clock, payment.order_id, "SUCCESS", "callback", 50_000)

    assert await statuses(sessions, applicant) == ["CAPTURED"]
    assert await settled(sessions, applicant) == 1
    assert await total(sessions, PaymentSignal) == 2
    assert await total(sessions, Refund) == 0


@pytest.mark.integration
async def test_concurrent_pay_requests_create_one_order(sessions, clock, gateway):
    applicant = await new_applicant(sessions)
    results = await asyncio.gather(
        *(payments.start_payment(sessions, clock, gateway, applicant) for _ in range(10))
    )
    assert len({payment.order_id for payment in results}) == 1
    assert len(gateway.orders) == 1


@pytest.mark.integration
async def test_concurrent_callbacks_settle_the_fee_once(sessions, clock, gateway):
    applicant = await new_applicant(sessions)
    payment = await payments.start_payment(sessions, clock, gateway, applicant)
    await asyncio.gather(
        *(payments.apply_signal(sessions, clock, payment.order_id, "SUCCESS", "callback") for _ in range(8))
    )
    assert await settled(sessions, applicant) == 1


@pytest.mark.integration
async def test_late_success_after_failure_is_accepted_and_a_second_capture_refunded_once(
    sessions, clock, gateway
):
    applicant = await new_applicant(sessions)
    first = await payments.start_payment(sessions, clock, gateway, applicant)
    await payments.apply_signal(sessions, clock, first.order_id, "FAILED", "query")
    second = await payments.start_payment(sessions, clock, gateway, applicant)
    assert second.order_id != first.order_id

    await payments.apply_signal(sessions, clock, first.order_id, "SUCCESS", "callback")
    await payments.apply_signal(sessions, clock, second.order_id, "SUCCESS", "callback")
    await payments.apply_signal(sessions, clock, second.order_id, "SUCCESS", "query")

    assert sorted(await statuses(sessions, applicant)) == ["CAPTURED", "DUPLICATE_CAPTURE"]
    assert await total(sessions, Refund) == 1

    gateway.refund_answer_lost = True
    await payments.refund_once(sessions, clock, gateway)
    assert await total(sessions, Refund, Refund.status == "PENDING") == 1
    gateway.refund_answer_lost = False
    clock.advance(minutes=2)
    await payments.refund_once(sessions, clock, gateway)
    await payments.refund_once(sessions, clock, gateway)
    assert await total(sessions, Refund, Refund.status == "REFUNDED") == 1
    assert list(gateway.refunds.values()) == [second.order_id]


@pytest.mark.integration
async def test_a_failure_never_undoes_a_success(sessions, clock, gateway):
    applicant = await new_applicant(sessions)
    payment = await payments.start_payment(sessions, clock, gateway, applicant)
    await payments.apply_signal(sessions, clock, payment.order_id, "SUCCESS", "callback")
    await payments.apply_signal(sessions, clock, payment.order_id, "FAILED", "query")
    assert await statuses(sessions, applicant) == ["CAPTURED"]


@pytest.mark.integration
async def test_reconciliation_resends_a_lost_order_and_then_settles_it(sessions, clock, gateway):
    applicant = await new_applicant(sessions)
    gateway.lose_request = True
    payment = await payments.start_payment(sessions, clock, gateway, applicant)
    gateway.lose_request = False

    assert await payments.reconcile_once(sessions, clock, gateway) == 0  # not due yet
    clock.advance(minutes=1)
    await payments.reconcile_once(sessions, clock, gateway)
    assert list(gateway.orders) == [payment.order_id]
    clock.advance(minutes=5)
    await payments.reconcile_once(sessions, clock, gateway)
    assert await statuses(sessions, applicant) == ["CAPTURED"]


@pytest.mark.integration
@pytest.mark.parametrize("seed", range(10))
async def test_invariant_1_under_random_actions(sessions, clock, gateway, seed):
    """Random pays, signals, repeats, timeouts and reconciliations, partly concurrent."""
    rng = random.Random(seed)
    applicant = await new_applicant(sessions)
    orders: list[str] = []

    async def action():
        choice = rng.choice(["pay", "success", "failed", "reconcile"] if orders else ["pay"])
        if choice == "pay":
            gateway.create_fails = rng.random() < 0.5
            orders.append((await payments.start_payment(sessions, clock, gateway, applicant)).order_id)
        elif choice == "reconcile":
            clock.advance(minutes=rng.randrange(1, 120))
            await payments.reconcile_once(sessions, clock, gateway)
        else:
            status = "SUCCESS" if choice == "success" else "FAILED"
            await payments.apply_signal(
                sessions, clock, rng.choice(orders), status, rng.choice(["callback", "query"])
            )

    for _ in range(15):
        await asyncio.gather(*(action() for _ in range(rng.randrange(1, 4))))
        found = await statuses(sessions, applicant)
        assert found.count("CAPTURED") <= 1
        assert sum(status in ("CREATED", "PENDING") for status in found) <= 1
        assert await settled(sessions, applicant) == found.count("CAPTURED")
        assert await total(sessions, Refund) == found.count("DUPLICATE_CAPTURE")


@pytest.mark.integration
async def test_a_lost_order_is_not_resent_once_the_applicant_has_paid(sessions, clock, gateway):
    applicant = await new_applicant(sessions)
    first = await payments.start_payment(sessions, clock, gateway, applicant)
    await payments.apply_signal(sessions, clock, first.order_id, "FAILED", "query")
    gateway.lose_request = True
    second = await payments.start_payment(sessions, clock, gateway, applicant)
    gateway.lose_request = False
    await payments.apply_signal(sessions, clock, first.order_id, "SUCCESS", "callback")

    clock.advance(minutes=5)
    await payments.reconcile_once(sessions, clock, gateway)
    assert second.order_id not in gateway.orders
    assert sorted(await statuses(sessions, applicant)) == ["CAPTURED", "FAILED"]


def test_callback_with_a_bad_signature_is_rejected():
    app = FastAPI()
    app.include_router(build_router(None, None, None, "right-secret"))
    body = json.dumps({"order_id": "x", "status": "SUCCESS", "amount_paise": 1}).encode()
    client = TestClient(app)
    assert client.post("/payments/callback", content=body).status_code == 401
    wrong = {HEADER: sign("wrong-secret", body)}
    assert client.post("/payments/callback", content=body, headers=wrong).status_code == 401
