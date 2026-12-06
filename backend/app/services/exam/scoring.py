"""Scoring a published key, building the merit list, and handing a revision to publication.

KeyPublished -> ScoreBatchRequested (one per batch) -> ScoringCompleted -> merit revision.
Each step is one transaction behind a queue, so a worker that dies leaves nothing half done.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, insert, select, text
from sqlalchemy.dialects.postgresql import insert as upsert
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.exam.ingest import Conflict, NotFound, Sessions
from app.services.exam.marking import Scored, mark, merit, question_quarters
from app.services.exam.models import AnswerKey, ExamCandidate, Merit, Revision, Score, ScoringBatch, Sheet
from app.services.exam.rebuild import fingerprint
from app.shared.events import Event
from app.shared.outbox import add_event

log = logging.getLogger("parikshahub.scoring")

BATCH = 500
CHUNK = 500
INSERTED_AT_ONCE = 5000


async def record_candidate(session: AsyncSession, event: Event) -> None:
    """FeeSettled consumer."""
    data = event.payload
    await session.execute(
        upsert(ExamCandidate)
        .values(
            applicant_id=UUID(data["applicant_id"]),
            date_of_birth=data.get("date_of_birth", ""),
            post_preferences=data.get("post_preferences", []),
            token_hash=data.get("token_hash", ""),
            lookup_hash=data.get("lookup_hash") or None,
        )
        .on_conflict_do_nothing()
    )


async def _unready(session: AsyncSession) -> int:
    waiting = Sheet.status.not_in(("READ", "WITHDRAWN"))
    return await session.scalar(select(func.count()).select_from(Sheet).where(waiting))


async def publish_key(
    sessions: Sessions, answers: list[str], reason: str, by_shift: dict[int, list[str]] | None = None
) -> int:
    """Saves the next key version and asks for every sheet to be scored with it."""
    async with sessions.begin() as session:
        await session.execute(text("SELECT pg_advisory_xact_lock(hashtext('exam.key'))"))
        waiting = await _unready(session)
        if waiting:
            raise Conflict(f"{waiting} declared sheets are not read yet")
        read = Sheet.status == "READ"
        barcodes = list(await session.scalars(select(Sheet.barcode).where(read).order_by(Sheet.barcode)))
        if not barcodes:
            raise Conflict("there are no sheets to score")
        version = 1 + await session.scalar(select(func.coalesce(func.max(AnswerKey.version), 0)))
        session.add(
            AnswerKey(
                version=version,
                answers=answers,
                reason=reason,
                published_at=datetime.now(UTC),
                shift_answers={str(k): v for k, v in by_shift.items()} if by_shift else None,
            )
        )
        await session.flush()
        for batch, start in enumerate(range(0, len(barcodes), BATCH)):
            session.add(ScoringBatch(key_version=version, batch=batch, done=False))
            add_event(
                session,
                "ScoreBatchRequested",
                str(version),
                {"key_version": version, "batch": batch, "barcodes": barcodes[start : start + BATCH]},
            )
        return version


def make_batch_scorer(before_save: Callable[[int], Awaitable[None]] | None = None):
    """ScoreBatchRequested consumer."""

    async def handle(session: AsyncSession, event: Event) -> None:
        version, number = event.payload["key_version"], event.payload["batch"]
        key = await session.get_one(AnswerKey, version)
        sheets = (
            await session.scalars(
                select(Sheet).where(Sheet.barcode.in_(event.payload["barcodes"]), Sheet.status == "READ")
            )
        ).all()
        rows = []
        for sheet in sheets:
            m = mark(sheet.answers, key.for_shift(sheet.shift))
            rows.append(
                {
                    "barcode": sheet.barcode,
                    "key_version": version,
                    "image_sha256": sheet.stored_sha256,
                    "correct": m.correct,
                    "wrong": m.wrong,
                    "blank": m.blank,
                    "dropped": m.dropped,
                    "quarters": m.quarters,
                }
            )
        if rows:
            await session.execute(upsert(Score).on_conflict_do_nothing(), rows)
        if before_save:
            await before_save(version)
        # One batch at a time from here, so exactly one of them sees the last one finish.
        await session.execute(text("SELECT pg_advisory_xact_lock(hashtext('exam.batch'))"))
        batch = await session.get_one(ScoringBatch, (version, number))
        if batch.done:
            return
        batch.done = True
        await session.flush()
        left = await session.scalar(
            select(func.count())
            .select_from(ScoringBatch)
            .where(ScoringBatch.key_version == version, ~ScoringBatch.done)
        )
        if left == 0:
            add_event(session, "ScoringCompleted", str(version), {"key_version": version})

    return handle


async def _scored(session: AsyncSession, version: int):
    """Every score on a key, with what ranking needs. Columns only: at hundreds of thousands of
    sheets, whole objects would not fit in memory."""
    rows = (
        await session.execute(
            select(
                Sheet.applicant_id,
                Sheet.shift,
                Sheet.barcode,
                Score.quarters,
                Score.wrong,
                ExamCandidate.date_of_birth,
                ExamCandidate.post_preferences,
            )
            .join(Score, (Score.barcode == Sheet.barcode) & (Score.key_version == version))
            .outerjoin(ExamCandidate, ExamCandidate.applicant_id == Sheet.applicant_id)
        )
    ).all()
    scored = [
        Scored(
            str(r.applicant_id),
            r.shift,
            r.quarters,
            r.wrong,
            r.date_of_birth or "",
            tuple(r.post_preferences or ()),
        )
        for r in rows
    ]
    return rows, scored


async def _save_revision(session: AsyncSession, revision: Revision, ranked: list, rows: list) -> None:
    session.add(revision)
    await session.flush()
    sheet_of = {str(r.applicant_id): r for r in rows}
    for start in range(0, len(ranked), INSERTED_AT_ONCE):
        await session.execute(
            insert(Merit),
            [
                {
                    "revision": revision.number,
                    "applicant_id": UUID(r.applicant_id),
                    "barcode": sheet_of[r.applicant_id].barcode,
                    "shift": sheet_of[r.applicant_id].shift,
                    "normalised": r.normalised,
                    "rank": r.rank,
                    "post": r.post,
                }
                for r in ranked[start : start + INSERTED_AT_ONCE]
            ],
        )


async def build_revision(session: AsyncSession, event: Event) -> None:
    """ScoringCompleted consumer: normalises every score for this key and ranks the candidates."""
    version = event.payload["key_version"]
    await session.execute(text("SELECT pg_advisory_xact_lock(hashtext('exam.revision'))"))
    if await session.scalar(select(Revision.number).where(Revision.key_version == version)):
        return
    key = await session.get_one(AnswerKey, version)
    rows, scored = await _scored(session, version)
    ranked, stats = await asyncio.to_thread(merit, scored)
    number = 1 + await session.scalar(select(func.coalesce(func.max(Revision.number), 0)))
    revision = Revision(
        number=number,
        key_version=version,
        reason=key.reason,
        created_at=datetime.now(UTC),
        statistics=stats,
        candidates=len(ranked),
    )
    await _save_revision(session, revision, ranked, rows)


async def correct_normalisation(sessions: Sessions, number: int, leave_out: list[str], reason: str) -> int:
    """After publication: one shift's statistics were wrong because these sheets should not have
    shaped them. Builds the next revision on the same key, with those sheets left out of the
    statistics (they are still ranked), and returns its number. It then goes out like any other."""
    async with sessions.begin() as session:
        await session.execute(text("SELECT pg_advisory_xact_lock(hashtext('exam.key'))"))
        await session.execute(text("SELECT pg_advisory_xact_lock(hashtext('exam.revision'))"))
        revision = await session.get(Revision, number)
        if revision is None:
            raise NotFound
        if revision.release_at is None:
            raise Conflict("this revision is not published, so it needs no correction")
        newest = await session.scalar(select(func.max(Revision.number)))
        if number != newest:
            raise Conflict(f"revision {newest} already follows it; correct that one")
        if revision.key_version != await session.scalar(select(func.max(AnswerKey.version))):
            raise Conflict("a newer answer key exists")
        rows, scored = await _scored(session, revision.key_version)
        by_barcode = {r.barcode: str(r.applicant_id) for r in rows}
        unknown = sorted(set(leave_out) - set(by_barcode))
        if unknown:
            raise Conflict(f"not scored on this key: {', '.join(unknown)}")
        left_out = frozenset(by_barcode[b] for b in leave_out)
        counted_shifts = {s.shift for s in scored if s.applicant_id not in left_out}
        if counted_shifts != {s.shift for s in scored}:
            raise Conflict("a shift would be left with no sheet to normalise from")
        before = {
            m.applicant_id: (m.normalised, m.rank, m.post)
            for m in await session.scalars(select(Merit).where(Merit.revision == number))
        }
        ranked, stats = await asyncio.to_thread(merit, scored, left_out)
        after = {UUID(r.applicant_id): (r.normalised, r.rank, r.post) for r in ranked}
        if after == before:
            raise Conflict("this correction changes no mark, rank or post")
        corrected = Revision(
            number=newest + 1,
            key_version=revision.key_version,
            reason=f"Normalisation corrected: {reason}",
            created_at=datetime.now(UTC),
            statistics=stats,
            candidates=len(ranked),
            corrects=number,
            normalisation={"exclude_from_statistics": sorted(leave_out)},
        )
        await _save_revision(session, corrected, ranked, rows)
        return corrected.number


def _changes(answers: str, old: list[str], new: list[str]) -> list[dict]:
    """Why a mark moved: every question whose accepted answers changed."""
    return [
        {
            "question": index + 1,
            "your_answer": answer,
            "old_key": before,
            "new_key": after,
            "change": (question_quarters(answer, after) - question_quarters(answer, before)) / 4,
        }
        for index, (answer, before, after) in enumerate(zip(answers, old, new, strict=True))
        if before != after
    ]


async def publish_revision(sessions: Sessions, number: int, release_at: datetime) -> int:
    """Invariant 6: only a complete merit list on the latest key, with every sheet scored, may go out."""
    async with sessions.begin() as session:
        await session.execute(text("SELECT pg_advisory_xact_lock(hashtext('exam.key'))"))
        revision = await session.get(Revision, number, with_for_update=True)
        if revision is None:
            raise NotFound
        if revision.release_at is not None:
            if revision.release_at == release_at:
                return revision.candidates
            raise Conflict("this revision was already sent for publication")
        latest = await session.scalar(select(func.max(AnswerKey.version)))
        if revision.key_version != latest:
            raise Conflict("a newer answer key exists")
        sheets = await session.scalar(select(func.count()).select_from(Sheet).where(Sheet.status == "READ"))
        if await _unready(session) or sheets != revision.candidates:
            raise Conflict("not every declared sheet is scored in this revision")
        revision.release_at = release_at

        key = await session.get_one(AnswerKey, revision.key_version)
        previous = await session.scalar(
            select(Revision)
            .where(Revision.number < number, Revision.release_at.is_not(None))
            .order_by(Revision.number.desc())
            .limit(1)
        )
        old_row = await session.get_one(AnswerKey, previous.key_version) if previous else None
        rows = (
            await session.execute(
                select(Merit, Sheet, Score, ExamCandidate.token_hash, ExamCandidate.lookup_hash)
                .join(Sheet, Sheet.barcode == Merit.barcode)
                .join(Score, (Score.barcode == Merit.barcode) & (Score.key_version == revision.key_version))
                .outerjoin(ExamCandidate, ExamCandidate.applicant_id == Merit.applicant_id)
                .where(Merit.revision == number)
                .order_by(Merit.rank)
            )
        ).all()
        accepted = key.for_shift
        views = [
            {
                "applicant_id": str(m.applicant_id),
                "token_hash": token_hash or "",
                "lookup_hash": lookup,
                "result": {
                    "rank": m.rank,
                    "normalised": str(m.normalised),
                    "raw": score.quarters / 4,
                    "correct": score.correct,
                    "wrong": score.wrong,
                    "blank": score.blank,
                    "dropped": score.dropped,
                    "shift": m.shift,
                    "post": m.post,
                    "key_version": revision.key_version,
                    "image_sha256": score.image_sha256,
                    "fingerprint": fingerprint(
                        score.image_sha256, revision.key_version, score.quarters, m.normalised, m.rank
                    ),
                    "shift_statistics": revision.statistics[str(m.shift)],
                    "overall_statistics": revision.statistics["overall"],
                    "correction": {"of": revision.corrects, "reason": revision.reason}
                    if revision.corrects
                    else None,
                    "changes": _changes(sheet.answers, old_row.for_shift(sheet.shift), accepted(sheet.shift))
                    if old_row
                    else [],
                    # What was read from the sheet and what was accepted, question by question.
                    "answers": sheet.answers,
                    "accepted": " ".join(accepted(sheet.shift)),
                },
            }
            for m, sheet, score, token_hash, lookup in rows
        ]
        header = {
            "revision": number,
            "reason": revision.reason,
            "release_at": release_at.isoformat(),
            "total": len(views),
        }
        for start in range(0, len(views), CHUNK):
            add_event(
                session, "ResultsPrepared", str(number), {**header, "rows": views[start : start + CHUNK]}
            )
        return len(views)


async def overview(sessions: Sessions) -> dict:
    async with sessions() as session:
        sheets = dict(
            (await session.execute(select(Sheet.status, func.count()).group_by(Sheet.status))).all()
        )
        keys = (await session.scalars(select(AnswerKey).order_by(AnswerKey.version))).all()
        scored = dict(
            (await session.execute(select(Score.key_version, func.count()).group_by(Score.key_version))).all()
        )
        revisions = (await session.scalars(select(Revision).order_by(Revision.number))).all()
    return {
        "sheets": sheets,
        "keys": [
            {"version": k.version, "reason": k.reason, "scored": scored.get(k.version, 0)} for k in keys
        ],
        "revisions": [
            {
                "number": r.number,
                "key_version": r.key_version,
                "candidates": r.candidates,
                "reason": r.reason,
                "release_at": r.release_at,
            }
            for r in revisions
        ],
    }
