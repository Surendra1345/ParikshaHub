"""Storing candidates, running an allocation, checking it and activating it."""

import asyncio
import logging
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, insert, select, text, update
from sqlalchemy.dialects.postgresql import insert as upsert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.services.allocation.allocate import Candidate, Centre, allocate, input_hash, output_hash
from app.services.allocation.models import AdmitCard, CandidateRow, CentreRow, Run, UnseatedRow
from app.shared.events import Event
from app.shared.outbox import add_event

log = logging.getLogger("parikshahub.allocation")

Sessions = async_sessionmaker[AsyncSession]


class NotFound(Exception):
    pass


class NotActivatable(Exception):
    pass


async def record_candidate(session: AsyncSession, event: Event) -> None:
    """FeeSettled consumer."""
    data = event.payload
    await session.execute(
        upsert(CandidateRow)
        .values(
            applicant_id=UUID(data["applicant_id"]),
            applied_at=datetime.fromisoformat(data["applied_at"]),
            district_preferences=data["district_preferences"],
            needs_wheelchair_access=data.get("needs_wheelchair_access", False),
            needs_scribe=data.get("needs_scribe", False),
            name=data.get("name", ""),
            date_of_birth=data.get("date_of_birth", ""),
            token_hash=data.get("token_hash", ""),
        )
        .on_conflict_do_nothing()
    )


async def save_centres(sessions: Sessions, centres: list[Centre]) -> None:
    rows = [
        {name: getattr(c, name) for name in Centre.__slots__} for c in sorted(centres, key=lambda c: c.id)
    ]
    statement = upsert(CentreRow)
    statement = statement.on_conflict_do_update(
        index_elements=["id"],
        set_={name: statement.excluded[name] for name in Centre.__slots__ if name != "id"},
    )
    async with sessions.begin() as session:
        await session.execute(statement, rows)


async def request_run(sessions: Sessions) -> UUID:
    async with sessions.begin() as session:
        run = Run(status="REQUESTED", requested_at=datetime.now(UTC))
        session.add(run)
        await session.flush()
        add_event(session, "AllocationRequested", str(run.id), {"run_id": str(run.id)})
        return run.id


async def _load(session: AsyncSession) -> tuple[list[Centre], list[Candidate]]:
    centres = [
        Centre(*row)
        for row in await session.execute(
            select(
                CentreRow.id,
                CentreRow.district,
                CentreRow.capacity,
                CentreRow.wheelchair_seats,
                CentreRow.scribe_places,
            )
        )
    ]
    c = CandidateRow
    candidates = [
        Candidate(str(row[0]), row[1], tuple(row[2]), row[3], row[4])
        for row in await session.execute(
            select(
                c.applicant_id,
                c.applied_at,
                c.district_preferences,
                c.needs_wheelchair_access,
                c.needs_scribe,
            )
        )
    ]
    return centres, candidates


def _compute(centres: list[Centre], candidates: list[Candidate]):
    seats, unseated = allocate(centres, candidates)
    return seats, unseated, input_hash(centres, candidates), output_hash(seats)


async def _copy_seats(session: AsyncSession, run_id: UUID, seats: list) -> None:
    """COPY: nine lakh rows in one transaction would be far too slow as separate inserts."""
    connection = await (await session.connection()).get_raw_connection()
    columns = "run_id, applicant_id, centre_id, shift, seat_no, preference"
    async with connection.driver_connection.cursor() as cursor:
        async with cursor.copy(f"COPY assignment ({columns}) FROM STDIN") as copy:
            for s in seats:
                await copy.write_row((run_id, s.candidate_id, s.centre_id, s.shift, s.seat_no, s.preference))


async def execute_run(session: AsyncSession, event: Event) -> None:
    """AllocationRequested consumer.

    Everything happens in the consumer's one transaction. If the worker dies, nothing is left
    behind, the message is delivered again and the run starts over with the same result.
    """
    run = await session.get(Run, UUID(event.payload["run_id"]), with_for_update=True)
    if run is None or run.status != "REQUESTED":
        return
    centres, candidates = await _load(session)
    # In a thread, so the broker connection stays alive during a long run.
    seats, unseated, run.input_hash, run.output_hash = await asyncio.to_thread(_compute, centres, candidates)
    await _copy_seats(session, run.id, seats)
    # So that the checks before activation are planned for the real table sizes.
    await session.execute(text("ANALYZE assignment, candidate"))
    if unseated:
        await session.execute(
            insert(UnseatedRow),
            [{"run_id": run.id, "applicant_id": UUID(u.candidate_id), "reason": u.reason} for u in unseated],
        )
        log.error("ALERT allocation run %s could not seat %d candidates", run.id, len(unseated))
    run.candidates = len(candidates)
    run.seated = len(seats)
    run.unseated = len(unseated)
    run.outside_preference = sum(s.preference == 0 for s in seats)
    run.status = "INCOMPLETE" if unseated else "COMPLETE"
    run.finished_at = datetime.now(UTC)


CHECKS = {
    "overfilled_shifts": """
        SELECT count(*) FROM (
            SELECT a.centre_id, a.shift FROM assignment a JOIN centre c ON c.id = a.centre_id
            WHERE a.run_id = :run GROUP BY a.centre_id, a.shift, c.capacity
            HAVING count(*) > c.capacity) x""",
    "seats_outside_capacity": """
        SELECT count(*) FROM assignment a LEFT JOIN centre c ON c.id = a.centre_id
        WHERE a.run_id = :run AND (c.id IS NULL OR a.seat_no > c.capacity)""",
    "wheelchair_needs_unmet": """
        SELECT count(*) FROM assignment a
        JOIN candidate p ON p.applicant_id = a.applicant_id JOIN centre c ON c.id = a.centre_id
        WHERE a.run_id = :run AND p.needs_wheelchair_access AND a.seat_no > c.wheelchair_seats""",
    "shifts_over_scribe_places": """
        SELECT count(*) FROM (
            SELECT a.centre_id, a.shift FROM assignment a
            JOIN candidate p ON p.applicant_id = a.applicant_id JOIN centre c ON c.id = a.centre_id
            WHERE a.run_id = :run AND p.needs_scribe GROUP BY a.centre_id, a.shift, c.scribe_places
            HAVING count(*) > c.scribe_places) x""",
}


async def check_run(session: AsyncSession, run_id: UUID) -> dict[str, int]:
    """Counts rule breaks in a stored run. Every number should be zero."""
    return {name: await session.scalar(text(query), {"run": run_id}) for name, query in CHECKS.items()}


LIVE = ("QUEUED", "ISSUED")


async def revoke_other_runs(session: AsyncSession, run_id: UUID) -> None:
    """A newly activated allocation makes every card from an earlier one invalid."""
    await session.execute(
        update(AdmitCard)
        .where(AdmitCard.run_id != run_id, AdmitCard.status.in_(LIVE))
        .values(status="REVOKED")
    )


async def activate(sessions: Sessions, run_id: UUID) -> None:
    async with sessions.begin() as session:
        # Two activations at once must not both succeed.
        await session.execute(text("SELECT pg_advisory_xact_lock(hashtext('allocation.activate'))"))
        run = await session.get(Run, run_id, with_for_update=True)
        if run is None:
            raise NotFound
        if run.status == "ACTIVE":
            return
        if run.status != "COMPLETE":
            raise NotActivatable(f"a run that is {run.status} cannot be activated")
        broken = {name: count for name, count in (await check_run(session, run_id)).items() if count}
        if broken:
            raise NotActivatable(f"the run no longer fits the centres: {broken}")
        previous = await session.scalar(select(Run).where(Run.status == "ACTIVE").with_for_update())
        if previous:
            previous.status = "SUPERSEDED"
            await session.flush()
        run.status = "ACTIVE"
        await revoke_other_runs(session, run.id)
        add_event(
            session,
            "AllocationActivated",
            str(run.id),
            {"run_id": str(run.id), "seated": run.seated, "output_hash": run.output_hash},
        )


async def summary(sessions: Sessions) -> dict:
    async with sessions() as session:
        runs = (await session.scalars(select(Run).order_by(Run.requested_at.desc()).limit(10))).all()
        return {
            "candidates": await session.scalar(select(func.count()).select_from(CandidateRow)),
            "centres": await session.scalar(select(func.count()).select_from(CentreRow)),
            "seats": 3 * (await session.scalar(select(func.coalesce(func.sum(CentreRow.capacity), 0)))),
            "runs": [run_view(run) for run in runs],
        }


def run_view(run: Run) -> dict:
    return {column.name: getattr(run, column.name) for column in Run.__table__.columns}
