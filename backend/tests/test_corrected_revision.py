"""Scenario 14: after publication one shift's normalisation is found wrong. A corrected revision
is published, ranks change, and every affected department is told, including one whose
endpoint is down for a day. Exam, results and the department sides run together here."""

from datetime import timedelta

import pytest
from sqlalchemy import select, update

from app.services.exam import ingest, rebuild, scoring
from app.services.exam.models import ExamCandidate, Merit, Revision, Sheet
from app.services.results import departments, publication
from app.services.results.models import ResultRow
from tests.test_departments import NOW, Clock, Departments
from tests.test_scoring import handlers, key_of, pump, read_sheets

SENT = {"ResultsPrepared": publication.store_rows}


async def arrange(sessions):
    """Thirty read sheets in two shifts, wanting three different departments' posts."""
    await read_sheets(sessions)
    async with sessions.begin() as session:
        sheets = (await session.scalars(select(Sheet).order_by(Sheet.barcode))).all()
        for number, sheet in enumerate(sheets):
            sheet.shift = 1 + number % 2
            code = f"D0{1 + number % 3}-OF"
            await session.execute(
                update(ExamCandidate)
                .where(ExamCandidate.applicant_id == sheet.applicant_id)
                .values(post_preferences=[code])
            )
        # Different answers on each sheet, so the marks (and so the statistics) are not all alike.
        key = key_of("A")
        for number, sheet in enumerate(sheets):
            keep = (number * 7) % 70
            sheet.answers = "A" * keep + "B" * (len(key) - keep)


async def put_out(sessions, clock, number):
    await scoring.publish_revision(sessions, number, NOW)
    await pump(sessions, SENT)
    await publication.announce_due(sessions, clock)


async def merit_rows(sessions, number):
    async with sessions() as session:
        rows = await session.scalars(select(Merit).where(Merit.revision == number))
        return {m.applicant_id: (m.rank, m.normalised, m.post) for m in rows}


@pytest.mark.integration
async def test_scenario_14_a_corrected_revision_reaches_every_affected_department(sessions):
    clock, endpoint = Clock(), Departments()
    await arrange(sessions)
    await scoring.publish_key(sessions, key_of("A"), "provisional key")
    await pump(sessions, handlers())
    await put_out(sessions, clock, 1)
    assert await departments.deliver_due(sessions, clock, endpoint) == 3  # D01, D02, D03
    first = await merit_rows(sessions, 1)

    # The three best sheets of shift 2 should never have shaped that shift's statistics.
    async with sessions() as session:
        shift_two = (
            await session.scalars(
                select(Merit.barcode)
                .where(Merit.revision == 1, Merit.shift == 2)
                .order_by(Merit.rank)
                .limit(3)
            )
        ).all()
    number = await scoring.correct_normalisation(sessions, 1, list(shift_two), "wrong paper in three sheets")
    assert number == 2
    async with sessions() as session:
        corrected = await session.get(Revision, 2)
        assert (corrected.corrects, corrected.key_version) == (1, 1)
        assert corrected.statistics != (await session.get(Revision, 1)).statistics
    second = await merit_rows(sessions, 2)
    assert second != first and second.keys() == first.keys()

    # Nothing about it is visible, or told to anyone, until it is published.
    assert await departments.deliver_due(sessions, clock, endpoint) == 0
    endpoint.down = {"D02"}
    await put_out(sessions, clock, 2)
    expected = {
        post.split("-")[0]
        for applicant, (rank, marks, post) in second.items()
        if first[applicant][:2] != (rank, marks)
        for post in [post]
        if post
    }
    assert expected  # the correction really moved people in some department

    # A day of refusals from D02; everyone else is told at once.
    for _ in range(30):
        clock.moment += timedelta(hours=1)
        await departments.deliver_due(sessions, clock, endpoint)
    told = {n["department_code"] for n in endpoint.received if n["revision"] == 2}
    assert told == expected - {"D02"}
    endpoint.down = set()
    for _ in range(2):
        clock.moment += timedelta(hours=1)
        await departments.deliver_due(sessions, clock, endpoint)
    notices = [n for n in endpoint.received if n["revision"] == 2]
    assert {n["department_code"] for n in notices} == expected
    for notice in notices:
        assert notice["replaces_revision"] == 1
        assert notice["reason"].startswith("Normalisation corrected")
        assert notice["changed"] or notice["added"] or notice["withdrawn"]
    assert {n["status"] for n in await departments.notices(sessions, None)} == {"DELIVERED"}

    # A candidate sees the correction, and the revision it replaced.
    async with sessions() as session:
        row = await session.scalar(select(ResultRow).where(ResultRow.revision == 2).limit(1))
        assert row.result["correction"] == {
            "of": 1,
            "reason": "Normalisation corrected: wrong paper in three sheets",
        }
    # And the corrected list can still be rebuilt from history, as the first can.
    async with sessions() as session:
        assert (await rebuild.verify(session, 1))["matches"]
        assert (await rebuild.verify(session, 2))["matches"]


@pytest.mark.integration
async def test_a_correction_is_refused_when_it_would_be_wrong_or_pointless(sessions):
    clock = Clock()
    await arrange(sessions)
    await scoring.publish_key(sessions, key_of("A"), "provisional key")
    await pump(sessions, handlers())
    async with sessions() as session:
        barcode = await session.scalar(select(Merit.barcode).where(Merit.revision == 1, Merit.shift == 2))
        both = list(await session.scalars(select(Merit.barcode).where(Merit.revision == 1, Merit.shift == 1)))

    with pytest.raises(ingest.Conflict, match="not published"):
        await scoring.correct_normalisation(sessions, 1, [barcode], "too early")
    await put_out(sessions, clock, 1)
    with pytest.raises(ingest.Conflict, match="not scored"):
        await scoring.correct_normalisation(sessions, 1, ["S-NOPE"], "no such sheet")
    with pytest.raises(ingest.Conflict, match="no sheet to normalise"):
        await scoring.correct_normalisation(sessions, 1, both, "a whole shift")
    with pytest.raises(ingest.NotFound):
        await scoring.correct_normalisation(sessions, 9, [barcode], "no such revision")
    assert await scoring.correct_normalisation(sessions, 1, [barcode], "one sheet") == 2
    with pytest.raises(ingest.Conflict, match="already follows"):
        await scoring.correct_normalisation(sessions, 1, [barcode], "again")
    with pytest.raises(ingest.Conflict, match="not published"):
        await scoring.correct_normalisation(sessions, 2, [barcode], "before it went out")
