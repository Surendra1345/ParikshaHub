"""Receiving and reading answer sheets. Every step is safe to repeat (invariant 4)."""

import asyncio
import hashlib
import logging
import re
from datetime import UTC, datetime
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.services.exam.models import Batch, ExamCandidate, Sheet, SheetDecision, UploadAttempt
from app.services.exam.sheet_image import BLANK, MANY, OPTIONS, QUESTIONS, CorruptImage, read
from app.shared.events import Event
from app.shared.outbox import add_event
from app.shared.storage import Storage

log = logging.getLogger("parikshahub.ingest")

Sessions = async_sessionmaker[AsyncSession]
ANSWER_PATTERN = f"^[{OPTIONS}{re.escape(BLANK + MANY)}]{{{QUESTIONS}}}$"


class Unavailable(Exception):
    pass


class NotFound(Exception):
    pass


class Damaged(Exception):
    """What arrived is not what the hub said it sent. Send it again."""


class Conflict(Exception):
    pass


class Entry(BaseModel):
    barcode: str = Field(pattern=r"^[A-Za-z0-9-]{1,40}$")
    applicant_id: UUID
    shift: int = Field(ge=1, le=3)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class Manifest(BaseModel):
    batch_id: str = Field(pattern=r"^[A-Za-z0-9-]{1,60}$")
    hub_id: str = Field(min_length=1, max_length=40)
    sheets: list[Entry] = Field(min_length=1, max_length=2000)


def storage_key(barcode: str, digest: str) -> str:
    return f"{barcode}/{digest}.pgm"


async def _check_roll(session: AsyncSession, entries: dict[str, "Entry"]) -> None:
    """A sheet may only belong to someone whose fee is settled: a stranger's marks would be ranked,
    and would move everyone else's normalised marks."""
    known = set(
        await session.scalars(
            select(ExamCandidate.applicant_id).where(
                ExamCandidate.applicant_id.in_([e.applicant_id for e in entries.values()])
            )
        )
    )
    strangers = sorted(barcode for barcode, e in entries.items() if e.applicant_id not in known)
    if strangers:
        log.error("ALERT %d declared sheets belong to nobody on the roll", len(strangers))
        shown = ", ".join(strangers[:10]) + (" and more" if len(strangers) > 10 else "")
        raise Conflict(f"{len(strangers)} sheets belong to nobody on the roll of paid candidates: {shown}")


async def declare(sessions: Sessions, manifest: Manifest) -> None:
    """Records what a hub is about to send. Declaring the same list again changes nothing."""
    entries = {e.barcode: e for e in manifest.sheets}
    if len(entries) != len(manifest.sheets) or len({e.applicant_id for e in manifest.sheets}) != len(entries):
        raise Conflict("each sheet and each candidate may appear once")
    async with sessions.begin() as session:
        await _check_roll(session, entries)
        await session.execute(
            insert(Batch)
            .values(id=manifest.batch_id, hub_id=manifest.hub_id, created_at=datetime.now(UTC))
            .on_conflict_do_nothing()
        )
        await session.execute(
            insert(Sheet).on_conflict_do_nothing(),
            [
                {
                    "barcode": e.barcode,
                    "batch_id": manifest.batch_id,
                    "applicant_id": e.applicant_id,
                    "shift": e.shift,
                    "expected_sha256": e.sha256,
                    "status": "EXPECTED",
                }
                for e in manifest.sheets
            ],
        )
        stored = {
            s.barcode: s for s in await session.scalars(select(Sheet).where(Sheet.barcode.in_(entries)))
        }
        for barcode, entry in entries.items():
            sheet = stored.get(barcode)
            if (
                sheet is None
                or sheet.batch_id != manifest.batch_id
                or sheet.applicant_id != entry.applicant_id
                or sheet.shift != entry.shift
                or sheet.expected_sha256 != entry.sha256
            ):
                raise Conflict(f"sheet {barcode} or its candidate was already declared differently")


async def receive(sessions: Sessions, storage: Storage, barcode: str, declared: str, content: bytes) -> str:
    """Takes one file. Returns "stored" or "repeat"."""
    digest = hashlib.sha256(content).hexdigest()
    async with sessions.begin() as session:
        sheet = await session.get(Sheet, barcode, with_for_update=True)
        if sheet is None:
            raise NotFound
        rescan = sheet.status == "CORRUPT" and digest != sheet.stored_sha256
        if digest != declared:
            outcome = "damaged"
        elif sheet.status == "WITHDRAWN":
            # For example a sheet from a candidate marked absent: a person has to look.
            outcome = "conflict"
            log.error("ALERT sheet %s arrived although it was withdrawn", barcode)
        elif digest == sheet.stored_sha256:
            outcome = "repeat"
        elif rescan or (sheet.stored_sha256 is None and digest == sheet.expected_sha256):
            outcome = "stored"
            await storage.put(storage_key(barcode, digest), content, "image/x-portable-graymap")
            sheet.stored_sha256 = digest
            sheet.status = "UPLOADED"
            sheet.note = None
            add_event(session, "SheetUploaded", barcode, {"barcode": barcode, "sha256": digest})
        else:
            # A second, different image of a good sheet never replaces the first by itself.
            outcome = "conflict"
            log.error("ALERT sheet %s received with different content", barcode)
        session.add(
            UploadAttempt(barcode=barcode, sha256=digest, outcome=outcome, received_at=datetime.now(UTC))
        )
    if outcome == "damaged":
        raise Damaged
    if outcome == "conflict":
        raise Conflict("this sheet was withdrawn, or differs from what was declared or already received")
    return outcome


async def image(sessions: Sessions, storage: Storage, barcode: str) -> bytes:
    """The stored file of a sheet, only if it is still what was received."""
    async with sessions() as session:
        sheet = await session.get(Sheet, barcode)
    if sheet is None or sheet.stored_sha256 is None:
        raise NotFound
    content = await storage.get(storage_key(barcode, sheet.stored_sha256))
    if content is None or hashlib.sha256(content).hexdigest() != sheet.stored_sha256:
        raise Unavailable
    return content


def make_reader(storage: Storage):
    """SheetUploaded consumer."""

    async def handle(session: AsyncSession, event: Event) -> None:
        barcode, digest = event.payload["barcode"], event.payload["sha256"]
        sheet = await session.get(Sheet, barcode, with_for_update=True)
        if sheet is None or sheet.status != "UPLOADED" or sheet.stored_sha256 != digest:
            return
        content = await storage.get(storage_key(barcode, digest))
        if content is None or hashlib.sha256(content).hexdigest() != digest:
            raise RuntimeError(f"the stored image of {barcode} is missing or altered")
        try:
            answers, unsure = await asyncio.to_thread(read, content, barcode)
        except CorruptImage as error:
            sheet.status, sheet.note = "CORRUPT", str(error)
            log.error("ALERT sheet %s cannot be read and needs a new scan: %s", barcode, error)
            # Somebody is told by mail, not only through the log.
            add_event(
                session,
                "SheetRejected",
                barcode,
                {"barcode": barcode, "batch_id": sheet.batch_id, "reason": str(error)},
            )
            return
        sheet.answers = answers
        if unsure:
            sheet.status, sheet.note = "NEEDS_REVIEW", f"faint marks on questions {unsure}"
        else:
            sheet.status = "READ"

    return handle


async def review(sessions: Sessions, barcode: str, answers: str, reviewer: str) -> None:
    async with sessions.begin() as session:
        sheet = await session.get(Sheet, barcode, with_for_update=True)
        if sheet is None:
            raise NotFound
        if sheet.status == "READ" and sheet.answers == answers:
            return
        if sheet.status != "NEEDS_REVIEW":
            raise Conflict(f"a sheet that is {sheet.status} is not waiting for review")
        sheet.answers, sheet.status, sheet.reviewed_by = answers, "READ", reviewer


# Why a sheet may be left out of scoring, and the states each reason applies to.
WITHDRAWAL = {"ABSENT": ("EXPECTED",), "LOST": ("EXPECTED",), "UNREADABLE": ("CORRUPT", "NEEDS_REVIEW")}


async def _locked_sheet(session: AsyncSession, barcode: str) -> Sheet:
    # The same lock as publishing a key, so a key never sees half a decision.
    await session.execute(text("SELECT pg_advisory_xact_lock(hashtext('exam.key'))"))
    sheet = await session.get(Sheet, barcode, with_for_update=True)
    if sheet is None:
        raise NotFound
    return sheet


async def withdraw(sessions: Sessions, barcode: str, reason: str, officer: str, note: str = "") -> None:
    """Leaves one sheet out of scoring so that it does not hold up everyone else."""
    async with sessions.begin() as session:
        sheet = await _locked_sheet(session, barcode)
        if sheet.status == "WITHDRAWN":
            return
        if sheet.status not in WITHDRAWAL[reason]:
            raise Conflict(f"a sheet that is {sheet.status} cannot be withdrawn as {reason}")
        sheet.status = "WITHDRAWN"
        session.add(_decision(barcode, "WITHDRAWN", reason, officer, note))


async def restore(sessions: Sessions, barcode: str, officer: str, note: str = "") -> str:
    """Takes a withdrawal back, for example when a lost sheet is found. It then needs scoring."""
    async with sessions.begin() as session:
        sheet = await _locked_sheet(session, barcode)
        if sheet.status != "WITHDRAWN":
            raise Conflict("this sheet is not withdrawn")
        if sheet.stored_sha256 is None:
            sheet.status = "EXPECTED"
        else:
            sheet.status = "NEEDS_REVIEW" if sheet.answers else "CORRUPT"
        session.add(_decision(barcode, "RESTORED", None, officer, note))
        return sheet.status


def _decision(barcode: str, action: str, reason: str | None, officer: str, note: str) -> SheetDecision:
    return SheetDecision(
        barcode=barcode,
        action=action,
        reason=reason,
        officer=officer,
        note=note,
        decided_at=datetime.now(UTC),
    )


async def outstanding(sessions: Sessions, limit: int = 100) -> dict:
    """The sheets holding up a key, and those already left out, with who decided and why."""
    async with sessions() as session:
        waiting = Sheet.status.not_in(("READ", "WITHDRAWN"))
        rows = await session.scalars(select(Sheet).where(waiting).order_by(Sheet.barcode).limit(limit))
        decisions = await session.execute(
            select(SheetDecision)
            .join(Sheet, Sheet.barcode == SheetDecision.barcode)
            .where(Sheet.status == "WITHDRAWN", SheetDecision.action == "WITHDRAWN")
            .order_by(SheetDecision.id.desc())
            .limit(limit)
        )
        return {
            "count": await session.scalar(select(func.count()).select_from(Sheet).where(waiting)),
            "outstanding": [
                {"barcode": s.barcode, "batch_id": s.batch_id, "status": s.status, "note": s.note}
                for s in rows
            ],
            "withdrawn": [
                {"barcode": d.barcode, "reason": d.reason, "officer": d.officer, "note": d.note}
                for d in decisions.scalars()
            ],
        }


async def sheet_state(sessions: Sessions, barcode: str) -> dict:
    """What was read from one sheet, so a person looking at its picture can compare."""
    async with sessions() as session:
        sheet = await session.get(Sheet, barcode)
        if sheet is None:
            raise NotFound
        return {
            "barcode": sheet.barcode,
            "batch_id": sheet.batch_id,
            "status": sheet.status,
            "answers": sheet.answers,
            "note": sheet.note,
        }


async def attention(sessions: Sessions, limit: int = 50) -> dict:
    """The sheets a person has to act on, across all batches."""
    async with sessions() as session:

        async def sheets(status: str) -> list[dict]:
            query = select(Sheet).where(Sheet.status == status).order_by(Sheet.barcode).limit(limit)
            return [
                {"barcode": s.barcode, "batch_id": s.batch_id, "answers": s.answers, "note": s.note}
                for s in await session.scalars(query)
            ]

        return {"review": await sheets("NEEDS_REVIEW"), "rescan": await sheets("CORRUPT")}


async def batch_state(sessions: Sessions, batch_id: str) -> dict:
    """What a hub needs after a broken connection: which sheets to send, or scan, again."""
    async with sessions() as session:
        if await session.get(Batch, batch_id) is None:
            raise NotFound
        counts = dict(
            (
                await session.execute(
                    select(Sheet.status, func.count())
                    .where(Sheet.batch_id == batch_id)
                    .group_by(Sheet.status)
                )
            ).all()
        )

        async def barcodes(status: str) -> list[str]:
            query = select(Sheet.barcode).where(Sheet.batch_id == batch_id, Sheet.status == status)
            return list(await session.scalars(query.order_by(Sheet.barcode)))

        return {
            "counts": counts,
            "missing": await barcodes("EXPECTED"),
            "rescan": await barcodes("CORRUPT"),
            "review": await barcodes("NEEDS_REVIEW"),
        }
