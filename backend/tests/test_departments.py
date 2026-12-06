import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.services.gateway import main as gateway
from app.services.results import departments, publication
from app.services.results.models import DepartmentNotice
from app.shared.departments import department_secret, signed_headers, verify_notice
from app.shared.events import Event
from app.simulators.department.main import create_simulator

NOW = datetime(2027, 3, 1, tzinfo=UTC)


class Clock:
    def __init__(self):
        self.moment = NOW

    async def now(self):
        return self.moment


class Departments:
    def __init__(self):
        self.down: set[str] = set()
        self.received: list[dict] = []

    async def deliver(self, code, body):
        if code in self.down:
            raise departments.Refused("down")
        self.received.append(json.loads(body))


def test_a_notice_is_believed_only_with_the_right_secret_body_and_time():
    secret = department_secret("master", "D01")
    headers = signed_headers(secret, b"{}", 1000)
    stamp, signature = headers["x-parikshahub-timestamp"], headers["x-parikshahub-signature"]
    assert verify_notice(secret, b"{}", stamp, signature, 1100)
    assert not verify_notice(secret, b"{ }", stamp, signature, 1100)
    assert not verify_notice(department_secret("master", "D02"), b"{}", stamp, signature, 1100)
    assert not verify_notice(secret, b"{}", stamp, signature, 2000)
    assert not verify_notice(secret, b"{}", "soon", signature, 1100)


def test_the_simulated_department_refuses_forgeries_and_notices_repeats():
    client = TestClient(create_simulator("master"))
    body = json.dumps({"notice_id": "1:D01", "revision": 1}).encode()

    def send(secret):
        headers = signed_headers(department_secret(secret, "D01"), body, int(datetime.now(UTC).timestamp()))
        return client.post("/departments/D01/notices", content=body, headers=headers).status_code

    assert [send("forger"), send("master"), send("master")] == [401, 200, 200]
    kept = client.get("/departments/D01/notices").json()
    assert (len(kept["notices"]), kept["repeats"]) == (1, 1)
    client.put("/faults", json={"down": ["D01"]})
    assert send("master") == 503


def test_the_test_controls_need_the_switch_and_the_machine_token(monkeypatch):
    client = TestClient(gateway.app)
    monkeypatch.setenv("STAFF_TOKEN", "machine")
    monkeypatch.delenv("FAULTS_ENABLED", raising=False)
    assert client.get("/test/clock", headers={"x-staff-token": "machine"}).status_code == 404
    monkeypatch.setenv("FAULTS_ENABLED", "true")
    assert client.get("/test/clock").status_code == 401
    assert client.put("/test/faults/exam", json={"down": True}).status_code == 401


def prepared(revision, selected, reason="key"):
    """selected: applicant -> (post, rank)"""
    return Event(
        type="ResultsPrepared",
        occurred_at=NOW,
        aggregate_id=str(revision),
        trace_id="t",
        payload={
            "revision": revision,
            "reason": reason,
            "release_at": NOW.isoformat(),
            "total": len(selected),
            "rows": [
                {
                    "applicant_id": str(applicant),
                    "token_hash": "",
                    "result": {"post": post, "rank": rank, "normalised": "10.00"},
                }
                for applicant, (post, rank) in selected.items()
            ],
        },
    )


async def announce(sessions, clock, event):
    async with sessions.begin() as session:
        await publication.store_rows(session, event)
    await publication.announce_due(sessions, clock)


@pytest.mark.integration
async def test_only_departments_whose_list_changed_are_told_and_a_dead_one_catches_up(sessions):
    clock, endpoint = Clock(), Departments()
    first, second, third = uuid4(), uuid4(), uuid4()
    await announce(sessions, clock, prepared(1, {first: ("D01-OF", 1), second: ("D02-OF", 2)}))
    endpoint.down = {"D02"}
    assert await departments.deliver_due(sessions, clock, endpoint) == 1

    # D02 loses its candidate to D03; D01 is unchanged.
    changed = {first: ("D01-OF", 1), second: ("D03-OF", 2), third: (None, 3)}
    await announce(sessions, clock, prepared(2, changed, "revised key"))
    async with sessions() as session:
        queued = await session.execute(select(DepartmentNotice.department_code, DepartmentNotice.revision))
        assert sorted(queued.all()) == [("D01", 1), ("D02", 1), ("D02", 2), ("D03", 2)]

    # A day of refusals: the older notice keeps its place and the newer one waits behind it.
    for _ in range(30):
        clock.moment += timedelta(hours=1)
        await departments.deliver_due(sessions, clock, endpoint)
    assert [n["notice_id"] for n in endpoint.received] == ["1:D01", "2:D03"]
    endpoint.down = set()
    for _ in range(2):
        clock.moment += timedelta(hours=1)
        await departments.deliver_due(sessions, clock, endpoint)
    assert [n["notice_id"] for n in endpoint.received][2:] == ["1:D02", "2:D02"]
    assert endpoint.received[-1]["withdrawn"] == [str(second)]
    assert endpoint.received[-1]["selected"] == []
    assert await departments.deliver_due(sessions, clock, endpoint) == 0
    assert {n["status"] for n in await departments.notices(sessions, None)} == {"DELIVERED"}
    assert [n["revision"] for n in await departments.notices(sessions, "Revenue")] == [1]
