import random
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.services.exam import ingest, scoring
from app.services.exam.marking import DROPPED, Scored, mark, merit, two_places, valid_key
from app.services.exam.models import Merit, Revision, Score
from app.services.exam.sheet_image import QUESTIONS
from app.shared.consumer import handle_once
from app.shared.events import Event
from app.shared.models import OutboxEvent
from tests.test_admit_cards import MemoryStorage
from tests.test_ingest import Hub, declare, deliver_events, digest


def key_of(letter="A"):
    return [letter] * QUESTIONS


def test_marking_rules():
    key = key_of()
    key[1], key[2], key[3] = "AB", DROPPED, "A"
    answers = "A" + "B" + "-" + "*" + "-" * (QUESTIONS - 4)
    m = mark(answers, key)
    assert (m.correct, m.wrong, m.blank, m.dropped, m.quarters) == (2, 1, QUESTIONS - 4, 1, 4 + 4 + 4 - 1)
    assert valid_key(key) and not valid_key(key[:-1]) and not valid_key(["E"] * QUESTIONS)


def test_normalisation_matches_the_formula_and_rounds_half_up():
    scored = [Scored("a", 1, 40, 0, ""), Scored("b", 1, 80, 0, ""), Scored("c", 2, 100, 0, "")]
    ranked, stats = merit(scored)
    marks = {r.applicant_id: r.normalised for r in ranked}
    overall = stats["overall"]
    assert marks["b"] == two_places((20 - 15) / 5 * overall["deviation"] + overall["mean"])
    assert marks["c"] == two_places(overall["mean"])  # a shift with no spread
    assert two_places(1.005) == Decimal("1.01")


def test_ties_go_to_fewer_wrong_then_the_older_candidate_and_posts_fill_in_order():
    scored = [
        Scored("young", 1, 40, 1, "2001-01-01", ("D01-OS",)),
        Scored("old", 1, 40, 1, "1990-01-01", ("D01-OS",)),
        Scored("careful", 1, 40, 0, "2005-01-01", ("D01-OS",)),
    ]
    assert [r.applicant_id for r in merit(scored)[0]] == ["careful", "old", "young"]
    many = [Scored(f"p{i:02d}", 1, 400 - i, 0, "", ("D01-OS", "D01-JA")) for i in range(20)]
    posts = [r.post for r in merit(many)[0]]
    assert posts == ["D01-OS"] * 15 + ["D01-JA"] * 5  # 15 vacancies in the first preference


async def read_sheets(sessions, count=30):
    hub, storage = Hub(count), MemoryStorage()
    await declare(sessions, hub.manifest())
    for barcode, content in hub.files.items():
        await ingest.receive(sessions, storage, barcode, digest(content), content)
    await deliver_events(sessions, storage)
    return hub


async def pump(sessions, handlers):
    """Delivers saved events until nothing new appears, as the queues would."""
    seen = set()
    while True:
        async with sessions() as session:
            rows = (await session.scalars(select(OutboxEvent).order_by(OutboxEvent.created_at))).all()
        fresh = [r for r in rows if r.type in handlers and r.event_id not in seen]
        if not fresh:
            return
        for r in fresh:
            seen.add(r.event_id)
            event = Event(
                event_id=r.event_id,
                type=r.type,
                occurred_at=r.created_at,
                aggregate_id=r.aggregate_id,
                payload=r.payload,
                trace_id="t",
            )
            await handle_once(sessions, r.type, event, handlers[r.type])


def handlers(scorer=None):
    return {
        "ScoreBatchRequested": scorer or scoring.make_batch_scorer(),
        "ScoringCompleted": scoring.build_revision,
    }


@pytest.mark.integration
async def test_scenario_10_a_revised_key_rescores_renormalises_and_explains(sessions, monkeypatch):
    monkeypatch.setattr(scoring, "BATCH", 8)
    hub = await read_sheets(sessions)
    provisional = key_of("A")
    await scoring.publish_key(sessions, provisional, "provisional key")
    await pump(sessions, handlers())
    release = datetime(2027, 1, 1, tzinfo=UTC)
    assert await scoring.publish_revision(sessions, 1, release) == 30

    revised = list(provisional)
    revised[0], revised[1], revised[2], revised[3] = "B", "C", "AD", DROPPED
    version = await scoring.publish_key(sessions, revised, "three answers corrected, one dropped")
    with pytest.raises(ingest.NotFound):
        await scoring.publish_revision(sessions, 2, release)  # not built yet

    class Killed(BaseException):
        pass

    async def die(_):
        raise Killed

    async with sessions() as session:
        first = await session.scalar(
            select(OutboxEvent).where(
                OutboxEvent.type == "ScoreBatchRequested", OutboxEvent.aggregate_id == str(version)
            )
        )
    event = Event(
        event_id=first.event_id,
        type=first.type,
        occurred_at=release,
        aggregate_id=first.aggregate_id,
        payload=first.payload,
        trace_id="t",
    )
    with pytest.raises(Killed):
        await handle_once(sessions, "ScoreBatchRequested", event, scoring.make_batch_scorer(die))
    await pump(sessions, handlers())

    async with sessions() as session:
        revisions = (await session.scalars(select(Revision).order_by(Revision.number))).all()
        assert [r.candidates for r in revisions] == [30, 30]
        assert await session.scalar(select(func.count()).select_from(Score)) == 60
        assert await session.scalar(select(func.count()).select_from(Merit)) == 60
        for score in await session.scalars(select(Score).where(Score.key_version == version)):
            assert score.quarters == mark(hub.truth[score.barcode], revised).quarters
    assert await scoring.publish_revision(sessions, 2, release) == 30
    async with sessions() as session:
        chunks = await session.scalars(
            select(OutboxEvent).where(OutboxEvent.type == "ResultsPrepared", OutboxEvent.aggregate_id == "2")
        )
        views = [row for chunk in chunks for row in chunk.payload["rows"]]
    assert all([c["question"] for c in v["result"]["changes"]] == [1, 2, 3, 4] for v in views)
    # The candidate is shown what was read and what was accepted, question by question.
    assert all(len(v["result"]["answers"]) == QUESTIONS for v in views)
    assert all(v["result"]["accepted"].split() == revised for v in views)


@pytest.mark.integration
async def test_nothing_can_be_scored_or_published_while_a_sheet_is_outstanding(sessions):
    await declare(sessions, Hub(2).manifest())
    with pytest.raises(ingest.Conflict):
        await scoring.publish_key(sessions, key_of(), "provisional key")


@pytest.mark.integration
async def test_a_missing_sheet_stops_holding_up_the_rest_once_someone_withdraws_it(sessions):
    hub, storage = Hub(5), MemoryStorage()
    await declare(sessions, hub.manifest())
    for barcode in sorted(hub.files)[1:]:
        content = hub.files[barcode]
        await ingest.receive(sessions, storage, barcode, digest(content), content)
    await deliver_events(sessions, storage)
    with pytest.raises(ingest.Conflict):
        await scoring.publish_key(sessions, key_of(), "provisional key")

    await ingest.withdraw(sessions, "S-0", "LOST", "Officer One")
    await scoring.publish_key(sessions, key_of(), "provisional key")
    await pump(sessions, handlers())
    release = datetime(2027, 1, 1, tzinfo=UTC)
    async with sessions() as session:
        assert (await session.get_one(Revision, 1)).candidates == 4

    # Found again: the old merit list is no longer complete and may not go out.
    await ingest.restore(sessions, "S-0", "Officer One")
    with pytest.raises(ingest.Conflict):
        await scoring.publish_revision(sessions, 1, release)
    content = hub.files["S-0"]
    await ingest.receive(sessions, storage, "S-0", digest(content), content)
    await deliver_events(sessions, storage)
    with pytest.raises(ingest.Conflict):
        await scoring.publish_revision(sessions, 1, release)
    await scoring.publish_key(sessions, key_of(), "the found sheet is included")
    await pump(sessions, handlers())
    assert await scoring.publish_revision(sessions, 2, release) == 5


def test_marks_do_not_depend_on_the_order_of_candidates():
    rng = random.Random(3)
    scored = [
        Scored(f"p{i}", rng.randrange(1, 4), rng.randrange(-100, 400), rng.randrange(5), "")
        for i in range(200)
    ]
    shuffled = rng.sample(scored, len(scored))
    assert merit(shuffled)[0] == merit(scored)[0]


@pytest.mark.integration
async def test_each_shift_is_marked_with_its_own_key_when_it_has_one(sessions):
    from app.services.exam.models import Sheet

    await read_sheets(sessions)
    async with sessions.begin() as session:
        sheets = (await session.scalars(select(Sheet).order_by(Sheet.barcode))).all()
        for sheet in sheets[::2]:
            sheet.shift = 2
        shifts = {s.barcode: s.shift for s in sheets}
        answers = {s.barcode: s.answers for s in sheets}
    assert len(set(shifts.values())) > 1
    await scoring.publish_key(sessions, key_of("A"), "shared paper", by_shift={2: key_of("B")})
    await pump(sessions, handlers())
    async with sessions() as session:
        scores = {s.barcode: s for s in (await session.scalars(select(Score))).all()}
    for barcode, score in scores.items():
        expected = mark(answers[barcode], key_of("B") if shifts[barcode] == 2 else key_of("A"))
        assert score.quarters == expected.quarters


async def _merit_rows(session):
    rows = (await session.scalars(select(Merit))).all()
    return [(m.applicant_id, m.normalised, m.rank, m.post) for m in rows]


async def _published_revision(sessions, key=None):
    await read_sheets(sessions)
    await scoring.publish_key(sessions, key or key_of("A"), "first key")
    await pump(sessions, handlers())
    return 1


@pytest.mark.integration
async def test_scenario_18_a_deleted_merit_list_is_rebuilt_exactly_from_history(sessions):
    from app.services.exam import rebuild

    number = await _published_revision(sessions)
    async with sessions() as session:
        report = await rebuild.verify(session, number)
        original = await _merit_rows(session)
    assert report["matches"] and report["candidates"] == 30
    async with sessions.begin() as session:
        report = await rebuild.wipe_and_rebuild(session, number)
    assert report["matches"] and report["candidates"] == 30
    async with sessions() as session:
        again = await _merit_rows(session)
    assert sorted(original) == sorted(again)


@pytest.mark.integration
async def test_a_revised_key_revision_also_rebuilds_exactly(sessions):
    from app.services.exam import rebuild

    await _published_revision(sessions)
    revised = key_of("A")
    revised[0], revised[1] = "B", DROPPED
    await scoring.publish_key(sessions, revised, "corrected", by_shift={2: key_of("C")})
    await pump(sessions, handlers())
    async with sessions.begin() as session:
        assert (await rebuild.wipe_and_rebuild(session, 2))["matches"]


@pytest.mark.integration
async def test_the_rebuild_notices_a_tampered_merit_list(sessions):
    from app.services.exam import rebuild

    number = await _published_revision(sessions)
    async with sessions.begin() as session:
        first = (await session.scalars(select(Merit).where(Merit.rank == 1))).one()
        first.normalised = first.normalised + Decimal("0.01")
    async with sessions() as session:
        report = await rebuild.verify(session, number)
    assert not report["matches"] and "rank 1" in report["first_difference"]


def test_the_fingerprint_changes_when_anything_it_covers_changes():
    from app.services.exam.rebuild import fingerprint

    base = fingerprint("abc", 1, 40, Decimal("12.5"), 3)
    assert base == fingerprint("abc", 1, 40, Decimal("12.50"), 3)
    changes = [
        ("abd", 1, 40, Decimal("12.5"), 3),
        ("abc", 2, 40, Decimal("12.5"), 3),
        ("abc", 1, 41, Decimal("12.5"), 3),
        ("abc", 1, 40, Decimal("12.6"), 3),
        ("abc", 1, 40, Decimal("12.5"), 4),
    ]
    for changed in changes:
        assert fingerprint(*changed) != base


@pytest.mark.integration
async def test_a_merit_list_that_is_really_gone_is_restored_from_history(sessions):
    from sqlalchemy import delete

    from app.services.exam import rebuild

    number = await _published_revision(sessions)
    async with sessions() as session:
        original = await _merit_rows(session)
    async with sessions.begin() as session:
        await session.execute(delete(Merit))
    async with sessions.begin() as session:
        report = await rebuild.wipe_and_rebuild(session, number)
    assert report["matches"] and report["candidates"] == 30
    async with sessions() as session:
        assert sorted(await _merit_rows(session)) == sorted(original)
