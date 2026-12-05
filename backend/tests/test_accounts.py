import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.services.registration.accounts import (
    access_key,
    build_account_router,
    password_hash,
    password_matches,
)
from app.services.registration.api import build_router
from app.shared.districts import DISTRICTS
from app.simulators.payment_gateway.main import create_simulator
from app.tools import preflight
from tests.test_payments import FakeClock

APPLICATION = {
    "name": "Demo Candidate",
    "guardian_name": "Demo Guardian",
    "date_of_birth": "2000-01-15",
    "gender": "other",
    "mobile": "9000000001",
    "email": "candidate@example.com",
    "address": "1 Demo Street",
    "pincode": "500001",
    "home_district": "",
    "qualification": "graduate",
    "district_preferences": [],
    "post_preferences": ["D01-OF"],
    "declaration": True,
}
PASSWORD = "demo-password-1"


def test_passwords_are_salted_and_access_keys_are_stable():
    stored = password_hash(PASSWORD)
    assert stored != password_hash(PASSWORD)
    assert password_matches(PASSWORD, stored) and not password_matches("another-one", stored)
    assert access_key("s", 1) == access_key("s", 1) != access_key("s", 2)


@pytest.mark.integration
async def test_register_sign_in_lockout_and_reset(sessions):
    clock = FakeClock()
    application = {**APPLICATION, "home_district": DISTRICTS[0], "district_preferences": list(DISTRICTS[:3])}
    app = FastAPI()
    app.include_router(build_router(sessions, clock, None, "callback-secret", "staff-token"))
    app.include_router(build_account_router(sessions, clock, "key-secret", show_codes=True))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as api:

        async def code() -> str:
            clock.advance(minutes=1)
            return (await api.post("/otp", json={"mobile": application["mobile"]})).json()["demo_code"]

        # The older endpoint that skips the code and password is for operators only.
        assert (await api.post("/applications", json=application)).status_code == 401
        for token in ("", "guess"):
            refused = await api.post("/applications", json=application, headers={"x-staff-token": token})
            assert refused.status_code == 401
        machine = {"x-staff-token": "staff-token"}
        assert (await api.post("/applications", json=application, headers=machine)).status_code == 201

        right = await code()
        assert (await api.post("/otp", json={"mobile": application["mobile"]})).status_code == 429
        body = {"application": application, "password": PASSWORD, "otp": f"{(int(right) + 1) % 1000000:06d}"}
        assert (await api.post("/accounts", json=body)).status_code == 422
        created = await api.post("/accounts", json={**body, "otp": right})
        assert created.status_code == 201
        who = created.json()
        # A code works once, and the same person cannot register twice.
        assert (await api.post("/accounts", json={**body, "otp": right})).status_code == 422
        assert (await api.post("/accounts", json={**body, "otp": await code()})).status_code == 409

        def login(password: str):
            return api.post("/login", json={"registration_no": who["registration_no"], "password": password})

        assert (await login(PASSWORD)).json()["token"] == who["token"]
        mine = await api.get(
            f"/applications/{who['applicant_id']}", headers={"x-applicant-token": who["token"]}
        )
        assert mine.json()["registration_no"] == who["registration_no"]
        for _ in range(5):
            assert (await login("wrong-password")).status_code == 401
        assert (await login(PASSWORD)).status_code == 429
        clock.advance(minutes=16)
        assert (await login(PASSWORD)).status_code == 200

        reset = {
            "registration_no": who["registration_no"],
            "mobile": application["mobile"],
            "date_of_birth": application["date_of_birth"],
            "password": "a-new-password",
            "otp": await code(),
        }
        assert (await api.post("/password-reset", json=reset)).status_code == 200
        assert (await login(PASSWORD)).status_code == 401
        assert (await login("a-new-password")).status_code == 200


async def test_a_server_shows_no_code_and_refuses_a_reset():
    app = FastAPI()
    app.include_router(build_account_router(None, None, "key-secret", show_codes=False, allow_reset=False))
    body = {
        "registration_no": "PH26-00000000",
        "mobile": "9000000001",
        "date_of_birth": "2000-01-15",
        "password": "a-new-password",
        "otp": "123456",
    }
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as api:
        assert (await api.post("/password-reset", json=body)).status_code == 403


def test_the_server_refuses_to_start_with_published_or_weak_secrets():
    good = dict.fromkeys(preflight.SECRETS, "Zq3-long-random-value")
    assert preflight.problems(good) == []
    for bad in ("", "short", "change_me_session", "local_session_only", "has spaces in the value"):
        assert len(preflight.problems({**good, "SESSION_SECRET": bad})) == 1


async def test_checkout_waits_for_the_payer_and_cannot_be_changed_afterwards():
    app = create_simulator("s", "http://127.0.0.1:1/callback", checkout=True)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as api:
        await api.post("/orders", json={"order_id": "o", "reference": "r", "amount_paise": 50000})
        assert (await api.get("/orders/o")).json()["status"] == "PENDING"

        async def choose(outcome: str) -> str:
            return (await api.post("/checkout/o", json={"outcome": outcome})).json()["status"]

        assert await choose("PENDING") == "PENDING"
        assert await choose("SUCCESS") == "SUCCESS"
        assert await choose("FAILED") == "SUCCESS"
        assert (await api.get("/checkout/unknown")).status_code == 404
