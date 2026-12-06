import re
from uuid import uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.services.gateway.proxy import FORWARDED
from app.services.registration.accounts import (
    ACCOUNT_HEADER,
    access_key,
    account_session,
    build_account_router,
    password_hash,
    password_matches,
    session_account,
)
from app.services.registration.api import build_router
from app.services.registration.applicants import build_applicant_router
from app.shared.districts import DISTRICTS
from app.shared.mail import MailUnavailable
from app.shared.staff import issue_session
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
EMAIL = "candidate@example.com"


class Mailbox:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str, str]] = []
        self.down = False

    async def send(self, to: str, subject: str, text: str) -> None:
        if self.down:
            raise MailUnavailable("off")
        self.sent.append((to, subject, text))

    def code(self) -> str:
        return re.search(r"\b\d{6}\b", self.sent[-1][2]).group()


def test_passwords_are_salted_and_access_keys_are_stable():
    stored = password_hash(PASSWORD)
    assert stored != password_hash(PASSWORD)
    assert password_matches(PASSWORD, stored) and not password_matches("another-one", stored)
    assert access_key("s", 1) == access_key("s", 1) != access_key("s", 2)


def test_the_gateway_passes_the_account_session_on():
    assert ACCOUNT_HEADER in FORWARDED


def test_an_account_session_cannot_be_forged_and_runs_out():
    clock = FakeClock()
    who = uuid4()
    session = account_session("s", who, clock.time)
    assert session_account("s", session, clock.time) == who
    assert session_account("other", session, clock.time) is None
    assert session_account("s", session.replace(str(who), str(uuid4())), clock.time) is None
    for junk in ("", "x", "a.b.c"):
        assert session_account("s", junk, clock.time) is None
    clock.advance(hours=9)
    assert session_account("s", session, clock.time) is None


@pytest.mark.integration
async def test_account_by_email_then_one_application(sessions):
    clock, mailbox = FakeClock(), Mailbox()
    application = {**APPLICATION, "home_district": DISTRICTS[0], "district_preferences": list(DISTRICTS[:3])}
    app = FastAPI()
    app.include_router(build_router(sessions, clock, None, "callback-secret", "staff-token"))
    app.include_router(build_account_router(sessions, clock, "key-secret", mailbox))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as api:

        async def ask(purpose="register", email=EMAIL):
            clock.advance(minutes=1)
            return await api.post("/accounts/code", json={"email": email, "purpose": purpose})

        # The older endpoint that skips the account is for operators only.
        assert (await api.post("/applications", json=application)).status_code == 401
        for token in ("", "guess"):
            refused = await api.post("/applications", json=application, headers={"x-staff-token": token})
            assert refused.status_code == 401
        machine = {"x-staff-token": "staff-token"}
        assert (await api.post("/applications", json=application, headers=machine)).status_code == 201

        # Nobody applies without signing in.
        assert (await api.post("/account/application", json=application)).status_code == 401

        mailbox.down = True
        assert (await ask()).status_code == 503
        mailbox.down = False
        assert (await ask()).json() == {"sent": True}  # the code is never in the answer
        assert (
            await api.post("/accounts/code", json={"email": EMAIL, "purpose": "register"})
        ).status_code == 429
        right = mailbox.code()
        body = {"email": EMAIL.upper(), "password": PASSWORD, "code": f"{(int(right) + 1) % 1000000:06d}"}
        assert (await api.post("/accounts", json=body)).status_code == 422
        created = await api.post("/accounts", json={**body, "code": right})
        assert created.status_code == 201
        assert created.json()["email"] == EMAIL and created.json()["application"] is None
        # A code works once.
        assert (await api.post("/accounts", json={**body, "code": right})).status_code == 422
        # Asking again for a taken address looks the same, but the mail carries no code.
        assert (await ask()).json() == {"sent": True}
        assert "already have" in mailbox.sent[-1][2] and not re.search(r"\d{6}", mailbox.sent[-1][2])

        account = {"x-account-token": created.json()["session"]}
        other_address = {**application, "email": "someone-else@example.com"}
        applied = await api.post("/account/application", json=other_address, headers=account)
        assert applied.status_code == 201
        who = applied.json()
        assert (await api.post("/account/application", json=application, headers=account)).status_code == 409
        mine = await api.get(
            f"/applications/{who['applicant_id']}", headers={"x-applicant-token": who["token"]}
        )
        assert mine.json()["registration_no"] == who["registration_no"]
        assert mine.json()["email"] == EMAIL  # the proven address, not the one in the form
        assert (await api.get("/account", headers=account)).json()["application"] == who

        # The same person cannot apply again from a second account.
        await ask(email="second@example.com")
        second = await api.post(
            "/accounts", json={"email": "second@example.com", "password": PASSWORD, "code": mailbox.code()}
        )
        again = await api.post(
            "/account/application", json=application, headers={"x-account-token": second.json()["session"]}
        )
        assert again.status_code == 409

        def login(password: str, email: str = EMAIL):
            return api.post("/accounts/login", json={"email": email, "password": password})

        assert (await login(PASSWORD)).json()["application"] == who
        assert (await login(PASSWORD, "nobody@example.com")).status_code == 401
        for _ in range(5):
            assert (await login("wrong-password")).status_code == 401
        assert (await login(PASSWORD)).status_code == 429
        clock.advance(minutes=16)
        assert (await login(PASSWORD)).status_code == 200

        # A reset needs the mailbox. An unknown address gets the same answer and no mail.
        before = len(mailbox.sent)
        assert (await ask("reset", "nobody@example.com")).json() == {"sent": True}
        assert len(mailbox.sent) == before
        await ask("reset")
        reset = {"email": EMAIL, "password": "a-new-password", "code": mailbox.code()}
        assert (await api.post("/accounts/password", json=reset)).json()["application"] == who
        assert (await login(PASSWORD)).status_code == 401
        assert (await login("a-new-password")).status_code == 200


@pytest.mark.integration
async def test_the_controller_finds_applicants_and_nobody_else_can(sessions, monkeypatch):
    monkeypatch.setenv("SESSION_SECRET", "s")
    clock = FakeClock()
    application = {**APPLICATION, "home_district": DISTRICTS[0], "district_preferences": list(DISTRICTS[:3])}
    app = FastAPI()
    app.include_router(build_router(sessions, clock, None, "callback-secret", "staff-token"))
    app.include_router(build_applicant_router(sessions, "staff-token"))
    machine = {"x-staff-token": "staff-token"}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as api:
        for name, email in (("First Person", "first@example.com"), ("Second_Person", "second@example.com")):
            clock.advance(minutes=1)
            body = {**application, "name": name, "email": email}
            assert (await api.post("/applications", json=body, headers=machine)).status_code == 201
        assert (await api.get("/staff/applicants")).status_code == 401
        finance = {"x-staff-token": issue_session("s", "finance")}
        assert (await api.get("/staff/applicants", headers=finance)).status_code == 403

        controller = {"x-staff-token": issue_session("s", "controller")}

        async def find(**params):
            return (await api.get("/staff/applicants", params=params, headers=controller)).json()

        everyone = await find()
        assert (everyone["total"], everyone["paid"], everyone["matching"]) == (2, 0, 2)
        assert [a["name"] for a in everyone["applicants"]] == ["Second_Person", "First Person"]
        assert [a["name"] for a in (await find(search="FIRST@"))["applicants"]] == ["First Person"]
        # A wildcard character typed into the box is only a character.
        assert (await find(search="%"))["matching"] == 0 and (await find(search="d_P"))["matching"] == 1
        assert (await find(fee="paid"))["matching"] == 0 and (await find(fee="unpaid"))["matching"] == 2
        assert (await find(page=2))["applicants"] == []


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
