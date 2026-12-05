"""Receiving and reading answer sheets. Every step is safe to repeat (invariant 4)."""

import asyncio
import hashlib
import logging
import re
from datetime import UTC, datetime
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.services.exam.models import Batch, Sheet, UploadAttempt
from app.services.exam.sheet_image import BLANK, MANY, OPTIONS, QUESTIONS, CorruptImage, read
from app.shared.events import Event
from app.shared.outbox import add_event
from app.shared.storage import Storage

log = logging.getLogger("parikshahub.ingest")

Sessions = async_sessionmaker[AsyncSession]
ANSWER_PATTERN = f"^[{OPTIONS}{re.escape(BLANK + MANY)}]{{{QUESTIONS}}}$"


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


async def declare(sessions: Sessions, manifest: Manifest) -> None:
    """Records what a hub is about to send. Declaring the same list again changes nothing."""
    entries = {e.barcode: e for e in manifest.sheets}
    if len(entries) != len(manifest.sheets) or len({e.applicant_id for e in manifest.sheets}) != len(entries):
        raise Conflict("each sheet and each candidate may appear once")
    async with sessions.begin() as session:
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
        raise Conflict("this sheet differs from what was declared or already received")
    return outcome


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
