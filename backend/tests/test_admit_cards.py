import hashlib
from collections import Counter
from dataclasses import replace
from uuid import UUID

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from app.services.allocation import cards, runs
from app.services.allocation.card_api import build_card_router
from app.services.allocation.card_pdf import Card, render, signature, signature_matches
from app.services.allocation.demo import demo_candidates, demo_centres
from app.services.allocation.models import AdmitCard
from app.shared.consumer import handle_once
from app.shared.districts import DISTRICTS
from app.shared.events import Event
from app.shared.models import OutboxEvent
from app.shared.schedule import sitting
from tests.test_allocation import OPENED, deliver, fee_settled, prepare, run_once


class MemoryStorage:
    def __init__(self):
        self.files: dict[str, bytes] = {}
        self.writes = 0

    async def put(self, key, content, content_type):
        self.writes += 1
        self.files[key] = content

    async def get(self, key):
        return self.files.get(key)


CARD = Card("c1", 1, "a1", "Demo Candidate", "2000-01-15", "C001", "Amaravanam", 2, 17)


def test_the_same_card_always_gives_the_same_pdf():
    pdf = render(CARD, "http://example.test/verify?card=c1")
    assert pdf.startswith(b"%PDF")
    assert render(CARD, "http://example.test/verify?card=c1") == pdf


def test_each_shift_has_a_date_a_start_and_an_earlier_reporting_time():
    assert sitting(1) == {"exam_date": "16 January 2027", "reporting_time": "09:00", "start_time": "10:00"}
    assert sitting(2)["start_time"] == "14:30" and sitting(3)["exam_date"] == "17 January 2027"


def test_a_qr_signature_cannot_be_made_without_the_secret():
    assert signature_matches("right", "card", signature("right", "card"))
    assert not signature_matches("right", "card", signature("wrong", "card"))
    assert not signature_matches("right", "other", signature("right", "card"))


def test_the_check_refuses_a_forged_code_before_looking_anything_up():
    app = FastAPI()
    app.include_router(build_card_router(None, None, "secret"))
    answer = TestClient(app).get("/cards/verify", params={"card": "0" * 32, "sig": "nonsense"})
    assert answer.json()["valid"] is False


@pytest.mark.integration
async def test_scenario_3_a_closed_centre_replaces_only_its_own_cards(sessions):
    await activated(sessions, 120)
    await cards.generate(sessions)
    handler = cards.make_batch_handler(MemoryStorage(), "http://x", "s")
    for event in await batch_events(sessions):
        await deliver(sessions, event, handler, "cards")
    async with sessions() as session:
        before = {r.applicant_id: r for r in await session.scalars(select(AdmitCard))}
    closed = Counter(r.centre_id for r in before.values()).most_common(1)[0][0]
    there = {a for a, r in before.items() if r.centre_id == closed}

    await runs.close_centre(sessions, closed)
    run, _ = await run_once(sessions)
    await runs.activate(sessions, run.id)
    async with sessions() as session:
        rows = (await session.scalars(select(AdmitCard))).all()
        told = (
            await session.scalars(select(OutboxEvent).where(OutboxEvent.type == "AdmitCardsReplaced"))
        ).all()
    assert {r.applicant_id for r in rows if r.status == "REVOKED"} == there
    kept = {r.applicant_id: (r.id, r.run_id) for r in rows if r.status == "ISSUED"}
    assert kept == {a: (r.id, run.id) for a, r in before.items() if a not in there}
    assert sorted(c["applicant_id"] for e in told for c in e.payload["cards"]) == sorted(map(str, there))
    assert (await cards.generate(sessions))["queued"] == len(there)


async def activated(sessions, count):
    await prepare(sessions, count)
    run, _ = await run_once(sessions)
    await runs.activate(sessions, run.id)
    return run


async def batch_events(sessions):
    async with sessions() as session:
        rows = await session.scalars(select(OutboxEvent).where(OutboxEvent.type == "AdmitCardBatchRequested"))
        return [
            Event(
                event_id=r.event_id,
                type=r.type,
                occurred_at=OPENED,
                aggregate_id=r.aggregate_id,
                payload=r.payload,
                trace_id="t",
            )
            for r in rows
        ]


async def cards_by_status(sessions):
    async with sessions() as session:
        query = select(AdmitCard.status, func.count()).group_by(AdmitCard.status)
        return dict((await session.execute(query)).all())


@pytest.mark.integration
async def test_scenario_4_a_worker_killed_halfway_leaves_no_gaps_or_duplicates(sessions):
    await activated(sessions, 250)
    await cards.generate(sessions)
    again = await cards.generate(sessions)  # pressing the button twice
    assert again["queued"] == 0
    storage = MemoryStorage()

    class Killed(BaseException):
        pass

    async def die_halfway(run_id, position, size):
        if position == size // 2:
            raise Killed

    events = await batch_events(sessions)
    assert len(events) == 6  # three batches, asked for twice
    dying = cards.make_batch_handler(storage, "http://x", "s", die_halfway)
    with pytest.raises(Killed):
        await handle_once(sessions, "cards", events[0], dying)
    assert await cards_by_status(sessions) == {"QUEUED": 250}
    assert storage.files  # some files were written before the death

    healthy = cards.make_batch_handler(storage, "http://x", "s")
    for event in [*events, events[0]]:  # redelivery, and repeats
        await deliver(sessions, event, healthy, "cards")

    assert await cards_by_status(sessions) == {"ISSUED": 250}
    assert len(storage.files) == 250
    async with sessions() as session:
        rows = (await session.scalars(select(AdmitCard))).all()
    assert len({r.applicant_id for r in rows}) == 250
    assert all(hashlib.sha256(storage.files[f"{r.id}.pdf"]).hexdigest() == r.sha256 for r in rows)


@pytest.mark.integration
async def test_an_identical_new_allocation_keeps_every_card_and_a_changed_seat_gets_a_new_version(sessions):
    await activated(sessions, 20)
    await cards.generate(sessions)
    handler = cards.make_batch_handler(MemoryStorage(), "http://x", "s")
    for event in await batch_events(sessions):
        await deliver(sessions, event, handler, "cards")

    second, _ = await run_once(sessions)
    await runs.activate(sessions, second.id)
    assert await cards_by_status(sessions) == {"ISSUED": 20}
    assert (await cards.generate(sessions))["queued"] == 0

    async with sessions() as session:
        closed = await session.scalar(select(AdmitCard.centre_id).limit(1))
    await runs.close_centre(sessions, closed)
    third, _ = await run_once(sessions)
    await runs.activate(sessions, third.id)
    moved = (await cards_by_status(sessions))["REVOKED"]
    assert moved > 0
    await cards.generate(sessions)
    async with sessions() as session:
        versions = set(await session.scalars(select(AdmitCard.version).where(AdmitCard.status == "QUEUED")))
    assert versions == {2}


@pytest.mark.integration
async def test_only_the_owner_can_download_the_card(sessions):
    token = "owner-token"
    owner = replace(demo_candidates(5, 1)[0], preferences=tuple(DISTRICTS[:3]))
    event = fee_settled(owner)
    event.payload["token_hash"] = hashlib.sha256(token.encode()).hexdigest()
    await runs.save_centres(sessions, demo_centres(1, 30))
    await deliver(sessions, event)
    run, _ = await run_once(sessions)
    await runs.activate(sessions, run.id)
    await cards.generate(sessions)
    storage = MemoryStorage()
    for batch in await batch_events(sessions):
        await deliver(sessions, batch, cards.make_batch_handler(storage, "http://x", "s"), "cards")

    app = FastAPI()
    app.include_router(build_card_router(sessions, storage, "s"))
    address = f"/cards/mine/{owner.id}/pdf"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        mine = await client.get(address, headers={"x-applicant-token": token})
        stranger = await client.get(address, headers={"x-applicant-token": "guess"})
        nobody = await client.get(address)
        view = await client.get(f"/cards/mine/{owner.id}", headers={"x-applicant-token": token})
    assert view.json()["exam_date"] == sitting(view.json()["shift"])["exam_date"]
    status = (await cards.statuses(sessions, [UUID(owner.id)]))[owner.id]
    assert status["card"] == "ISSUED" and status["seat"]["shift"] == view.json()["shift"]
    async with sessions() as session:
        news = await session.scalar(select(OutboxEvent).where(OutboxEvent.type == "AdmitCardsIssued"))
    assert news.payload["cards"] == [{"applicant_id": owner.id, "version": 1}]
    assert mine.status_code == 200 and mine.content.startswith(b"%PDF")
    assert stranger.status_code == nobody.status_code == 404


async def urgent_events(sessions):
    async with sessions() as session:
        rows = await session.scalars(
            select(OutboxEvent).where(OutboxEvent.type == "AdmitCardUrgentRequested")
        )
        return [
            Event(
                event_id=r.event_id,
                type=r.type,
                occurred_at=OPENED,
                aggregate_id=r.aggregate_id,
                payload=r.payload,
                trace_id="t",
            )
            for r in rows
        ]


@pytest.mark.integration
async def test_scenario_5_one_card_is_reissued_ahead_of_the_bulk_run_and_only_that_card(sessions):
    await activated(sessions, 250)
    await cards.generate(sessions)
    handler = cards.make_batch_handler(MemoryStorage(), "http://x", "s")
    bulk = await batch_events(sessions)
    await deliver(sessions, bulk[0], handler, "cards")  # the bulk run is only part way through
    async with sessions() as session:
        done = (await session.scalars(select(AdmitCard).where(AdmitCard.status == "ISSUED"))).all()
    person = done[0].applicant_id

    answer = await cards.regenerate(sessions, person)
    assert answer["version"] == 2 and not answer["already_queued"]
    again = await cards.regenerate(sessions, person)  # pressing the button twice
    assert again["already_queued"] and again["card_id"] == answer["card_id"]

    events = await urgent_events(sessions)
    assert len(events) == 1 and events[0].payload["applicant_id"] == str(person)
    # The urgent event is not in any bulk batch, so no bulk batch has to finish first.
    assert all(e.type == "AdmitCardBatchRequested" for e in bulk)
    storage = MemoryStorage()
    urgent = cards.make_batch_handler(storage, "http://x", "s")
    await deliver(sessions, events[0], urgent, "urgent")
    await deliver(sessions, events[0], urgent, "urgent")  # delivered twice
    assert len(storage.files) == 1  # only that one card was drawn

    async with sessions() as session:
        mine = (await session.scalars(select(AdmitCard).where(AdmitCard.applicant_id == person))).all()
        status = await cards.progress(sessions)
    assert {r.version: r.status for r in mine} == {1: "REVOKED", 2: "ISSUED"}
    assert status["queued"] == 250 - len(done) and status["issued"] == len(done)
    # The rest of the bulk run still finishes, with no second card for anyone.
    for event in bulk[1:]:
        await deliver(sessions, event, handler, "cards")
    async with sessions() as session:
        live = (await session.scalars(select(AdmitCard).where(AdmitCard.status != "REVOKED"))).all()
    assert len(live) == 250 and len({r.applicant_id for r in live}) == 250


@pytest.mark.integration
async def test_a_person_without_a_seat_cannot_have_a_card_reissued(sessions):
    await activated(sessions, 20)
    with pytest.raises(cards.NoSeat):
        await cards.regenerate(sessions, UUID(int=1))
