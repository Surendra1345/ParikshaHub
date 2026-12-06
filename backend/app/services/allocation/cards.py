"""Admit cards: queueing them for the active allocation and generating them in batches."""

import asyncio
import hashlib
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.allocation.card_pdf import Card, check_address, render
from app.services.allocation.models import AdmitCard, Assignment, CandidateRow, CentreRow, Run
from app.services.allocation.runs import LIVE, Sessions
from app.shared.events import Event
from app.shared.outbox import add_event
from app.shared.storage import Storage

log = logging.getLogger("parikshahub.admit-cards")

BATCH = 100
URGENT_BATCH = -1  # cards made one at a time, outside the numbered bulk batches


class NoActiveRun(Exception):
    pass


class NoSeat(Exception):
    pass


def storage_key(card_id: UUID) -> str:
    return f"{card_id}.pdf"


QUEUE_CARDS = """
INSERT INTO admit_card (id, run_id, applicant_id, version, batch, status, centre_id, shift, seat_no)
SELECT gen_random_uuid(), a.run_id, a.applicant_id,
       1 + coalesce((SELECT max(o.version) FROM admit_card o WHERE o.applicant_id = a.applicant_id), 0),
       :first + (row_number() OVER (ORDER BY a.applicant_id) - 1) / :size,
       'QUEUED', a.centre_id, a.shift, a.seat_no
FROM assignment a
WHERE a.run_id = :run AND NOT EXISTS (
    SELECT 1 FROM admit_card c
    WHERE c.applicant_id = a.applicant_id AND c.status IN ('QUEUED', 'ISSUED'))
"""


async def generate(sessions: Sessions) -> dict:
    """Queues a card for everyone in the active run who has none, and asks for every unfinished batch.

    Safe to repeat: people with a card get no second one, and a repeated request does nothing.
    """
    async with sessions.begin() as session:
        await session.execute(text("SELECT pg_advisory_xact_lock(hashtext('allocation.activate'))"))
        run = await session.scalar(select(Run).where(Run.status == "ACTIVE"))
        if run is None:
            raise NoActiveRun
        first = await session.scalar(
            select(func.coalesce(func.max(AdmitCard.batch) + 1, 0)).where(AdmitCard.run_id == run.id)
        )
        queued = await session.execute(text(QUEUE_CARDS), {"run": run.id, "first": first, "size": BATCH})
        batches = (
            await session.scalars(
                select(AdmitCard.batch)
                .where(
                    AdmitCard.run_id == run.id, AdmitCard.status == "QUEUED", AdmitCard.batch != URGENT_BATCH
                )
                .distinct()
                .order_by(AdmitCard.batch)
            )
        ).all()
        for batch in batches:
            add_event(
                session,
                "AdmitCardBatchRequested",
                str(run.id),
                {"run_id": str(run.id), "batch": batch},
            )
        return {"run_id": run.id, "queued": queued.rowcount, "batches": len(batches)}


async def regenerate(sessions: Sessions, applicant_id: UUID) -> dict:
    """Replaces one candidate's card with a new version, made ahead of the bulk run.

    The old card stops being valid at once. The new one goes to the urgent queue, which only
    this kind of work uses, so it is not behind any of the bulk batches. Repeating the request
    while the new card is still waiting changes nothing.
    """
    async with sessions.begin() as session:
        await session.execute(text("SELECT pg_advisory_xact_lock(hashtext('allocation.activate'))"))
        run = await session.scalar(select(Run).where(Run.status == "ACTIVE"))
        if run is None:
            raise NoActiveRun
        seat = await session.scalar(
            select(Assignment).where(Assignment.run_id == run.id, Assignment.applicant_id == applicant_id)
        )
        if seat is None:
            raise NoSeat
        live = await live_card(session, applicant_id)
        if live is not None and live.status == "QUEUED" and live.batch == URGENT_BATCH:
            return {"card_id": live.id, "version": live.version, "already_queued": True}
        version = 1
        if live is not None:
            version = live.version + 1
            live.status = "REVOKED"
            await session.flush()
            if live.issued_at:
                add_event(
                    session,
                    "AdmitCardsReplaced",
                    str(run.id),
                    {
                        "run_id": str(run.id),
                        "cards": [{"applicant_id": str(applicant_id), "version": live.version}],
                    },
                )
        card = AdmitCard(
            run_id=run.id,
            applicant_id=applicant_id,
            version=version,
            batch=URGENT_BATCH,
            status="QUEUED",
            centre_id=seat.centre_id,
            shift=seat.shift,
            seat_no=seat.seat_no,
        )
        session.add(card)
        await session.flush()
        add_event(
            session,
            "AdmitCardUrgentRequested",
            str(run.id),
            {"run_id": str(run.id), "batch": URGENT_BATCH, "applicant_id": str(applicant_id)},
        )
        return {"card_id": card.id, "version": version, "already_queued": False}


def make_batch_handler(
    storage: Storage,
    public_url: str,
    secret: str,
    before_card: Callable[[UUID, int, int], Awaitable[None]] | None = None,
):
    """AdmitCardBatchRequested consumer.

    The batch is one transaction. A worker killed halfway leaves its cards QUEUED, the message
    is delivered again, and the files are written again under the same names.
    """

    async def handle(session: AsyncSession, event: Event) -> None:
        run_id, batch = UUID(event.payload["run_id"]), event.payload["batch"]
        wanted = [AdmitCard.run_id == run_id, AdmitCard.batch == batch, AdmitCard.status == "QUEUED"]
        if event.payload.get("applicant_id"):
            wanted.append(AdmitCard.applicant_id == UUID(event.payload["applicant_id"]))
        rows = (
            await session.execute(
                select(AdmitCard, CandidateRow, CentreRow.district)
                .join(CandidateRow, CandidateRow.applicant_id == AdmitCard.applicant_id)
                .join(CentreRow, CentreRow.id == AdmitCard.centre_id)
                .where(*wanted)
                .order_by(AdmitCard.applicant_id)
                .with_for_update(of=AdmitCard)
            )
        ).all()
        now = datetime.now(UTC)
        for position, (row, person, district) in enumerate(rows):
            if before_card:
                await before_card(run_id, position, len(rows))
            card = Card(
                str(row.id),
                row.version,
                str(row.applicant_id),
                person.name,
                person.date_of_birth,
                row.centre_id,
                district,
                row.shift,
                row.seat_no,
                person.registration_no,
            )
            pdf = await asyncio.to_thread(render, card, check_address(public_url, secret, card.card_id))
            await storage.put(storage_key(row.id), pdf, "application/pdf")
            row.sha256 = hashlib.sha256(pdf).hexdigest()
            row.status = "ISSUED"
            row.issued_at = now
        if rows:
            add_event(
                session,
                "AdmitCardsIssued",
                str(run_id),
                {
                    "run_id": str(run_id),
                    "batch": batch,
                    "count": len(rows),
                    "cards": [
                        {"applicant_id": str(row.applicant_id), "version": row.version} for row, _, _ in rows
                    ],
                },
            )

    return handle


async def stage(sessions: Sessions, applicant_id: UUID, card: AdmitCard | None) -> str:
    """Why a candidate has no card yet, so the portal can say it."""
    if card is not None:
        return "BEING_PREPARED"
    async with sessions() as session:
        seated = await session.scalar(
            select(Assignment.applicant_id)
            .join(Run, Run.id == Assignment.run_id)
            .where(Run.status == "ACTIVE", Assignment.applicant_id == applicant_id)
        )
    return "AWAITING_RELEASE" if seated else "AWAITING_ALLOCATION"


async def statuses(sessions: Sessions, applicant_ids: list[UUID]) -> dict:
    """Seat in the active run and live card of each, for the controller's list."""
    found = {str(i): {"seat": None, "card": None} for i in applicant_ids}
    async with sessions() as session:
        seats = await session.scalars(
            select(Assignment)
            .join(Run, Run.id == Assignment.run_id)
            .where(Run.status == "ACTIVE", Assignment.applicant_id.in_(applicant_ids))
        )
        for seat in seats:
            found[str(seat.applicant_id)]["seat"] = {
                "centre_id": seat.centre_id,
                "shift": seat.shift,
                "seat_no": seat.seat_no,
            }
        live = await session.scalars(
            select(AdmitCard).where(AdmitCard.applicant_id.in_(applicant_ids), AdmitCard.status.in_(LIVE))
        )
        for card in live:
            found[str(card.applicant_id)]["card"] = card.status
    return found


async def progress(sessions: Sessions) -> dict:
    async with sessions() as session:
        counts = dict(
            (await session.execute(select(AdmitCard.status, func.count()).group_by(AdmitCard.status))).all()
        )
    return {status.lower(): counts.get(status, 0) for status in (*LIVE, "REVOKED")}


async def live_card(session: AsyncSession, applicant_id: UUID) -> AdmitCard | None:
    return await session.scalar(
        select(AdmitCard).where(AdmitCard.applicant_id == applicant_id, AdmitCard.status.in_(LIVE))
    )
