"""Rebuilding a merit list from the system's own history, and proving it matches the published one.

History here means what is stored and never edited: each sheet's answers and image hash, the
answer key version, and the revision's own numbers. Marks are recomputed from the sheets and the
key (not read back from the score table), then ranked by the same function that built the list.
"""

import asyncio
import hashlib
from decimal import Decimal
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.exam.ingest import NotFound
from app.services.exam.marking import Scored, mark, merit
from app.services.exam.models import AnswerKey, ExamCandidate, Merit, Revision, Score, Sheet

INSERTED_AT_ONCE = 5000


def fingerprint(image_sha256: str, key_version: int, quarters: int, normalised: Decimal, rank: int) -> str:
    """One result's proof: change the sheet, the key, the marks or the rank and it changes."""
    text = f"{image_sha256}|{key_version}|{quarters}|{Decimal(normalised):.2f}|{rank}"
    return hashlib.sha256(text.encode()).hexdigest()[:32]


async def _recomputed(session: AsyncSession, revision: Revision):
    """Marks and ranks worked out again from the sheets and the key."""
    key = await session.get_one(AnswerKey, revision.key_version)
    rows = (
        await session.execute(
            select(
                Sheet.applicant_id,
                Sheet.shift,
                Sheet.barcode,
                Sheet.answers,
                Sheet.stored_sha256,
                ExamCandidate.date_of_birth,
                ExamCandidate.post_preferences,
            )
            .join(Score, (Score.barcode == Sheet.barcode) & (Score.key_version == revision.key_version))
            .outerjoin(ExamCandidate, ExamCandidate.applicant_id == Sheet.applicant_id)
        )
    ).all()
    marks = {str(r.applicant_id): mark(r.answers, key.for_shift(r.shift)) for r in rows}
    scored = [
        Scored(
            str(r.applicant_id),
            r.shift,
            marks[str(r.applicant_id)].quarters,
            marks[str(r.applicant_id)].wrong,
            r.date_of_birth or "",
            tuple(r.post_preferences or ()),
        )
        for r in rows
    ]
    left = set((revision.normalisation or {}).get("exclude_from_statistics", []))
    left_out = frozenset(str(r.applicant_id) for r in rows if r.barcode in left)
    ranked, stats = await asyncio.to_thread(merit, scored, left_out)
    return rows, marks, ranked, stats


def _line(applicant_id, normalised, rank, post) -> tuple:
    return (str(applicant_id), f"{Decimal(normalised):.2f}", rank, post)


async def _stored(session: AsyncSession, number: int) -> list[tuple]:
    query = select(Merit).where(Merit.revision == number).order_by(Merit.rank)
    return [_line(m.applicant_id, m.normalised, m.rank, m.post) for m in (await session.scalars(query))]


def _difference(stored: list[tuple], rebuilt: list[tuple]) -> str | None:
    if len(stored) != len(rebuilt):
        return f"the published list has {len(stored)} candidates, the rebuilt one {len(rebuilt)}"
    for was, now in zip(stored, rebuilt, strict=True):
        if was != now:
            return f"rank {was[2]}: published {was[:2]} {was[3]}, rebuilt {now[:2]} {now[3]}"
    return None


def _against_record(revision: Revision, rebuilt: list[tuple]) -> str | None:
    if len(rebuilt) != revision.candidates:
        return f"the revision recorded {revision.candidates} candidates, the rebuilt list has {len(rebuilt)}"
    return None


def _report(number: int, candidates: int, problem: str | None) -> dict:
    matches = problem is None
    return {"revision": number, "candidates": candidates, "matches": matches, "first_difference": problem}


async def verify(session: AsyncSession, number: int) -> dict:
    """Recomputes revision `number` and compares it with what was published. Changes nothing."""
    revision = await session.get(Revision, number)
    if revision is None:
        raise NotFound("revision not found")
    _, _, ranked, stats = await _recomputed(session, revision)
    stored = await _stored(session, number)
    rebuilt = [_line(r.applicant_id, r.normalised, r.rank, r.post) for r in ranked]
    problem = _difference(stored, rebuilt)
    if problem is None and stats != revision.statistics:
        problem = "the normalisation statistics differ"
    return _report(number, len(stored), problem)


async def wipe_and_rebuild(session: AsyncSession, number: int) -> dict:
    """Deletes the revision's merit list, builds it again from history and compares it with the
    copy taken just before. Run inside one transaction: if anything differs it is rolled back."""
    revision = await session.get(Revision, number)
    if revision is None:
        raise NotFound("revision not found")
    before = await _stored(session, number)
    rows, _, ranked, stats = await _recomputed(session, revision)
    await session.execute(delete(Merit).where(Merit.revision == number))
    sheet_of = {str(r.applicant_id): r for r in rows}
    for start in range(0, len(ranked), INSERTED_AT_ONCE):
        session.add_all(
            Merit(
                revision=number,
                applicant_id=UUID(r.applicant_id),
                barcode=sheet_of[r.applicant_id].barcode,
                shift=sheet_of[r.applicant_id].shift,
                normalised=r.normalised,
                rank=r.rank,
                post=r.post,
            )
            for r in ranked[start : start + INSERTED_AT_ONCE]
        )
    await session.flush()
    after = await _stored(session, number)
    # A list that was really deleted has nothing to compare with except what the revision recorded.
    problem = _difference(before, after) if before else _against_record(revision, after)
    if problem is None and stats != revision.statistics:
        problem = "the normalisation statistics differ"
    count = await session.scalar(select(func.count()).select_from(Merit).where(Merit.revision == number))
    return _report(number, count, problem)
