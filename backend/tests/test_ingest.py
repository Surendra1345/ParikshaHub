import hashlib
import random
import re
from uuid import uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from app.services.exam import ingest
from app.services.exam.api import build_router
from app.services.exam.marking import valid_key
from app.services.exam.models import ExamCandidate, Sheet, SheetDecision, UploadAttempt
from app.services.exam.sheet_image import QUESTIONS, CorruptImage, read
from app.shared.consumer import handle_once
from app.shared.events import Event
from app.shared.models import OutboxEvent
from app.shared.staff import issue_session
from app.simulators.scan_hub.sheets import draw, random_answers
from app.tools.exam_day import paper, sample_key
from tests.test_admit_cards import MemoryStorage


def digest(content):
    return hashlib.sha256(content).hexdigest()


@pytest.mark.parametrize("seed", range(20))
def test_what_is_drawn_is_what_is_read(seed):
    answers = random_answers(random.Random(seed))
    assert read(draw("S-1", answers), "S-1") == (answers, [])


def test_faint_marks_wrong_barcodes_and_cut_files_are_noticed():
    image = draw("S-1", "-" * QUESTIONS, faint=(7,))
    assert read(image, "S-1")[1] == [7]
    for broken, barcode in ((image[:-1], "S-1"), (image, "S-2"), (b"junk", "S-1")):
        with pytest.raises(CorruptImage):
            read(broken, barcode)


async def enrol(sessions, manifest):
    """Puts the manifest's candidates on the roll, as their FeeSettled events would."""
    async with sessions.begin() as session:
        session.add_all(
            ExamCandidate(applicant_id=e.applicant_id, date_of_birth="", post_preferences=[], token_hash="")
            for e in manifest.sheets
        )


async def declare(sessions, manifest):
    await enrol(sessions, manifest)
    await ingest.declare(sessions, manifest)


class Hub:
    def __init__(self, count, seed=1):
        rng = random.Random(seed)
        self.truth = {f"S-{i}": random_answers(rng) for i in range(count)}
        self.files = {barcode: draw(barcode, answers) for barcode, answers in self.truth.items()}

    def manifest(self):
        return ingest.Manifest(
            batch_id="B-1",
            hub_id="hub-1",
            sheets=[
                ingest.Entry(barcode=b, applicant_id=uuid4(), shift=1, sha256=digest(content))
                for b, content in self.files.items()
            ],
        )


async def deliver_events(sessions, storage):
    """Hands every saved SheetUploaded event to the reader; repeats are expected."""
    reader = ingest.make_reader(storage)
    async with sessions() as session:
        rows = (await session.scalars(select(OutboxEvent).where(OutboxEvent.type == "SheetUploaded"))).all()
    for row in rows:
        event = Event(
            event_id=row.event_id,
            type=row.type,
            occurred_at=row.created_at,
            aggregate_id=row.aggregate_id,
            payload=row.payload,
            trace_id="t",
        )
        await handle_once(sessions, "ingest", event, reader)


async def sheets(sessions):
    async with sessions() as session:
        return {s.barcode: s for s in await session.scalars(select(Sheet))}


async def events(sessions):
    async with sessions() as session:
        return await session.scalar(
            select(func.count()).select_from(OutboxEvent).where(OutboxEvent.type == "SheetUploaded")
        )


@pytest.mark.integration
@pytest.mark.parametrize("seed", range(5))
async def test_scenario_7_and_invariant_4_under_random_uploads(sessions, seed):
    """Random damaged, repeated, concurrent-order and conflicting uploads, then a resume."""
    rng = random.Random(seed)
    hub, storage = Hub(12, seed), MemoryStorage()
    manifest = hub.manifest()
    await declare(sessions, manifest)
    await ingest.declare(sessions, manifest)

    for _ in range(40):
        barcode = rng.choice(list(hub.files))
        good = hub.files[barcode]
        action = rng.choice(["good", "good", "damaged", "other", "read"])
        try:
            if action == "good":
                await ingest.receive(sessions, storage, barcode, digest(good), good)
            elif action == "damaged":
                await ingest.receive(
                    sessions, storage, barcode, digest(good), good[: rng.randrange(len(good))]
                )
            elif action == "other":
                other = draw(barcode, "A" * QUESTIONS)
                await ingest.receive(sessions, storage, barcode, digest(other), other)
            else:
                await deliver_events(sessions, storage)
        except (ingest.Damaged, ingest.Conflict):
            pass

    for barcode in (await ingest.batch_state(sessions, "B-1"))["missing"]:
        good = hub.files[barcode]
        await ingest.receive(sessions, storage, barcode, digest(good), good)
    await deliver_events(sessions, storage)
    await deliver_events(sessions, storage)

    stored = await sheets(sessions)
    assert {b: s.answers for b, s in stored.items()} == hub.truth
    assert {s.status for s in stored.values()} == {"READ"}
    assert await events(sessions) == len(hub.files)  # each sheet handed on exactly once


@pytest.mark.integration
async def test_a_corrupt_scan_can_be_replaced_and_a_faint_one_reviewed(sessions):
    storage = MemoryStorage()
    bad = draw("S-1", "A" * QUESTIONS)[:-5]
    faint = draw("S-2", "-" * QUESTIONS, faint=(3,))
    await declare(
        sessions,
        ingest.Manifest(
            batch_id="B-1",
            hub_id="h",
            sheets=[
                ingest.Entry(barcode="S-1", applicant_id=uuid4(), shift=1, sha256=digest(bad)),
                ingest.Entry(barcode="S-2", applicant_id=uuid4(), shift=1, sha256=digest(faint)),
            ],
        ),
    )
    await ingest.receive(sessions, storage, "S-1", digest(bad), bad)
    await ingest.receive(sessions, storage, "S-2", digest(faint), faint)
    await deliver_events(sessions, storage)
    state = await ingest.batch_state(sessions, "B-1")
    assert (state["rescan"], state["review"]) == (["S-1"], ["S-2"])
    async with sessions() as session:
        told = await session.scalars(select(OutboxEvent).where(OutboxEvent.type == "SheetRejected"))
        assert [e.payload["barcode"] for e in told] == ["S-1"]

    rescan = draw("S-1", "A" * QUESTIONS)
    await ingest.receive(sessions, storage, "S-1", digest(rescan), rescan)
    await deliver_events(sessions, storage)
    await ingest.review(sessions, "S-2", "B" * QUESTIONS, "reviewer")
    assert {s.status for s in (await sheets(sessions)).values()} == {"READ"}
    async with sessions() as session:
        outcomes = list(await session.scalars(select(UploadAttempt.outcome)))
    assert outcomes == ["stored"] * 3


@pytest.mark.integration
async def test_a_sheet_for_someone_not_on_the_roll_is_refused_with_its_whole_manifest(sessions):
    manifest = Hub(3).manifest()
    await enrol(sessions, manifest.model_copy(update={"sheets": manifest.sheets[:2]}))
    with pytest.raises(ingest.Conflict, match="1 sheets belong to nobody.*S-2"):
        await ingest.declare(sessions, manifest)
    assert await sheets(sessions) == {}


@pytest.mark.integration
async def test_a_withdrawn_sheet_is_flagged_if_it_arrives_and_can_be_restored(sessions):
    hub, storage = Hub(2), MemoryStorage()
    await declare(sessions, hub.manifest())
    with pytest.raises(ingest.Conflict):
        await ingest.withdraw(sessions, "S-0", "UNREADABLE", "Officer One")  # nothing arrived yet
    await ingest.withdraw(sessions, "S-0", "ABSENT", "Officer One", "not at the centre")
    await ingest.withdraw(sessions, "S-0", "ABSENT", "Officer One")  # pressed twice
    listed = await ingest.outstanding(sessions)
    assert (listed["count"], [w["reason"] for w in listed["withdrawn"]]) == (1, ["ABSENT"])
    good = hub.files["S-0"]
    with pytest.raises(ingest.Conflict):
        await ingest.receive(sessions, storage, "S-0", digest(good), good)
    assert await ingest.restore(sessions, "S-0", "Officer Two", "was present after all") == "EXPECTED"
    assert await ingest.receive(sessions, storage, "S-0", digest(good), good) == "stored"
    async with sessions() as session:
        decisions = await session.scalars(select(SheetDecision.action).order_by(SheetDecision.id))
        assert list(decisions) == ["WITHDRAWN", "RESTORED"]


def test_the_review_answer_pattern_accepts_only_a_full_sheet():
    assert re.fullmatch(ingest.ANSWER_PATTERN, ("A-*D" * QUESTIONS)[:QUESTIONS])
    assert not re.fullmatch(ingest.ANSWER_PATTERN, "E" * QUESTIONS)
    assert not re.fullmatch(ingest.ANSWER_PATTERN, "A" * (QUESTIONS - 1))


@pytest.mark.integration
async def test_a_stored_sheet_can_be_viewed_by_scanning_staff_and_only_while_unaltered(sessions, monkeypatch):
    monkeypatch.setenv("SESSION_SECRET", "s")
    hub, storage = Hub(2), MemoryStorage()
    await declare(sessions, hub.manifest())
    content = hub.files["S-0"]
    await ingest.receive(sessions, storage, "S-0", digest(content), content)
    app = FastAPI()
    app.include_router(build_router(sessions, storage, "machine-token"))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://exam") as client:

        async def view(barcode, token="machine-token"):
            return await client.get(f"/sheets/{barcode}/image", headers={"x-staff-token": token})

        seen = await view("S-0", issue_session("s", "scanning"))
        assert (seen.status_code, seen.content) == (200, content)
        assert (await view("S-0", issue_session("s", "finance"))).status_code == 403
        assert (await client.get("/sheets/S-0/image")).status_code == 401
        # Declared but never received, and never heard of.
        assert [(await view(b)).status_code for b in ("S-1", "S-9")] == [404, 404]
        (key,) = storage.files
        storage.files[key] = content[:-1]
        assert (await view("S-0")).status_code == 503


@pytest.mark.integration
async def test_what_was_read_from_one_sheet_can_be_asked_for_by_scanning_staff_only(sessions, monkeypatch):
    monkeypatch.setenv("SESSION_SECRET", "s")
    hub, storage = Hub(2), MemoryStorage()
    await declare(sessions, hub.manifest())
    content = hub.files["S-0"]
    await ingest.receive(sessions, storage, "S-0", digest(content), content)
    await deliver_events(sessions, storage)
    app = FastAPI()
    app.include_router(build_router(sessions, storage, "machine-token"))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://exam") as client:

        async def ask(barcode, role="scanning"):
            return await client.get(f"/sheets/{barcode}", headers={"x-staff-token": issue_session("s", role)})

        read = await ask("S-0")
        assert read.status_code == 200
        assert (read.json()["status"], read.json()["answers"]) == ("READ", hub.truth["S-0"])
        waiting = (await ask("S-1")).json()  # declared, not received yet
        assert (waiting["status"], waiting["answers"]) == ("EXPECTED", None)
        assert (await ask("S-9")).status_code == 404
        assert (await ask("S-0", "expert")).status_code == 403


def test_the_exam_day_paper_is_repeatable_and_its_faint_questions_go_to_a_person():
    answers = paper("PH26-1A2B3C4D", faint=(7,))
    assert answers == paper("PH26-1A2B3C4D", faint=(7,))
    assert answers != paper("PH26-00000000", faint=(7,))
    assert read(draw("S-1", answers, (7,)), "S-1") == (answers, [7])
    assert valid_key(sample_key().split())
