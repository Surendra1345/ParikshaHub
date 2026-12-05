"""The public read side. It holds its own copy, so lookups work while scoring is down."""

import hashlib
import hmac
from datetime import datetime
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.services.results.departments import queue_department_notices
from app.services.results.models import Publication, ResultRow
from app.shared.clock import Clock
from app.shared.events import Event
from app.shared.outbox import add_event
from app.shared.posts import POSTS

ANNOUNCE_CHUNK = 500

Sessions = async_sessionmaker[AsyncSession]


async def store_rows(session: AsyncSession, event: Event) -> None:
    """ResultsPrepared consumer. A revision becomes visible only when all its rows are here."""
    data = event.payload
    await session.execute(
        insert(Publication)
        .values(
            revision=data["revision"],
            reason=data["reason"],
            release_at=datetime.fromisoformat(data["release_at"]),
            total=data["total"],
            received=0,
            announced=False,
        )
        .on_conflict_do_nothing()
    )
    publication = await session.get_one(Publication, data["revision"], with_for_update=True)
    added = 0
    if data["rows"]:
        added = len(
            (
                await session.execute(
                    insert(ResultRow).on_conflict_do_nothing().returning(ResultRow.applicant_id),
                    [
                        {
                            "revision": data["revision"],
                            "applicant_id": UUID(row["applicant_id"]),
                            "token_hash": row["token_hash"],
                            "lookup_hash": row.get("lookup_hash"),
                            "post": row["result"].get("post"),
                            "result": row["result"],
                        }
                        for row in data["rows"]
                    ],
                )
            ).all()
        )
    publication.received += added


def _visible(now: datetime):
    """Invariant 6: complete, and its minute has come."""
    return (Publication.release_at <= now) & (Publication.received == Publication.total)


async def _history(session: AsyncSession, now: datetime, applicant_id: UUID) -> list:
    """A candidate's rows, newest first, each with whether it may be shown yet."""
    return (
        await session.execute(
            select(ResultRow, Publication, _visible(now))
            .join(Publication, Publication.revision == ResultRow.revision)
            .where(ResultRow.applicant_id == applicant_id)
            .order_by(ResultRow.revision.desc())
        )
    ).all()


def _view(rows: list) -> dict:
    shown = [(row, publication) for row, publication, visible in rows if visible]
    if not shown:
        return {"published": False}
    row, publication = shown[0]
    return {
        "published": True,
        "revision": row.revision,
        "reason": publication.reason,
        "released_at": publication.release_at,
        "result": row.result,
        "earlier_revisions": [
            {"revision": r.revision, "normalised": r.result["normalised"], "rank": r.result["rank"]}
            for r, _ in shown[1:]
        ],
    }


async def lookup(sessions: Sessions, clock: Clock, applicant_id: UUID, token: str) -> dict | None:
    """None when there is no such candidate or the token is wrong."""
    now = await clock.now()
    given = hashlib.sha256(token.encode()).hexdigest()
    async with sessions() as session:
        rows = await _history(session, now, applicant_id)
    if not rows or not rows[0][0].token_hash or not hmac.compare_digest(rows[0][0].token_hash, given):
        return None
    return _view(rows)


async def find(sessions: Sessions, clock: Clock, lookup_hash: str) -> dict | None:
    """By registration number and date of birth. Before release it answers as for a stranger."""
    now = await clock.now()
    async with sessions() as session:
        applicant_id = await session.scalar(
            select(ResultRow.applicant_id).where(ResultRow.lookup_hash == lookup_hash).limit(1)
        )
        if applicant_id is None:
            return None
        view = _view(await _history(session, now, applicant_id))
    return view if view["published"] else None


async def selections(sessions: Sessions, clock: Clock, department: str) -> dict:
    """Who was selected for one department's posts, in the latest visible revision."""
    codes = [post.code for post in POSTS if post.department == department]
    now = await clock.now()
    async with sessions() as session:
        publication = await session.scalar(
            select(Publication).where(_visible(now)).order_by(Publication.revision.desc()).limit(1)
        )
        if publication is None:
            return {"department": department, "published": False, "selected": []}
        rows = await session.scalars(
            select(ResultRow)
            .where(ResultRow.revision == publication.revision, ResultRow.post.in_(codes))
            .order_by(ResultRow.result["rank"].as_integer())
        )
        selected = [
            {
                "applicant_id": str(row.applicant_id),
                "rank": row.result["rank"],
                "post": row.result["post"],
                "normalised": row.result["normalised"],
            }
            for row in rows
        ]
    return {
        "department": department,
        "published": True,
        "revision": publication.revision,
        "reason": publication.reason,
        "selected": selected,
    }


async def announce_due(sessions: Sessions, clock: Clock) -> int:
    """Tells the rest of the platform, once, that a revision has become visible."""
    now = await clock.now()
    async with sessions.begin() as session:
        publication = await session.scalar(
            select(Publication)
            .where(_visible(now), ~Publication.announced)
            .order_by(Publication.revision)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if publication is None:
            return 0
        ids = [
            str(i)
            for i in await session.scalars(
                select(ResultRow.applicant_id).where(ResultRow.revision == publication.revision)
            )
        ]
        for start in range(0, len(ids), ANNOUNCE_CHUNK):
            add_event(
                session,
                "ResultPublished",
                str(publication.revision),
                {"revision": publication.revision, "applicant_ids": ids[start : start + ANNOUNCE_CHUNK]},
                occurred_at=now,
            )
        # Saved with the announcement, so no department is forgotten if this process dies here.
        await queue_department_notices(session, publication, now)
        await session.execute(
            update(Publication).where(Publication.revision == publication.revision).values(announced=True)
        )
        return len(ids)
