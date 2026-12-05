"""Telling each recruiting department who was selected for its posts, and when that changes.

A notice is saved in the same transaction that announces a revision, then sent until the
department accepts it, however long its server is down. A department can therefore get a notice
twice; it recognises the repeat by notice_id.
"""

import asyncio
import json
import logging
from datetime import datetime, timedelta
from typing import Protocol

from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.services.results.models import DepartmentNotice, Publication, ResultRow
from app.shared.clock import Clock
from app.shared.departments import NAMES

log = logging.getLogger("parikshahub.departments")

FIRST_RETRY = 5  # seconds, doubling each time
LONGEST_RETRY = 3600
ALERT_AFTER = 8
LEASE = timedelta(seconds=60)  # a notice being sent is left alone this long

Sessions = async_sessionmaker[AsyncSession]


class Refused(Exception):
    """The department did not accept the notice."""


class Endpoint(Protocol):
    async def deliver(self, code: str, body: bytes) -> None: ...


async def _selections(session: AsyncSession, revision: int) -> dict[str, dict[str, dict]]:
    """Department code to its selected candidates in one revision."""
    rows = await session.execute(
        select(ResultRow.applicant_id, ResultRow.post, ResultRow.result).where(
            ResultRow.revision == revision, ResultRow.post.is_not(None)
        )
    )
    found: dict[str, dict[str, dict]] = {}
    for applicant_id, post, result in rows:
        found.setdefault(post.split("-")[0], {})[str(applicant_id)] = {
            "applicant_id": str(applicant_id),
            "post": post,
            "rank": result["rank"],
            "normalised": result["normalised"],
        }
    return found


async def queue_department_notices(session: AsyncSession, publication: Publication, now: datetime) -> int:
    """One notice for every department whose list differs from the last announced revision."""
    announced = Publication.announced & (Publication.revision != publication.revision)
    latest = await session.scalar(select(func.max(Publication.revision)).where(announced))
    if latest is not None and latest > publication.revision:
        return 0  # already overtaken by a newer revision
    new = await _selections(session, publication.revision)
    old = await _selections(session, latest) if latest is not None else {}
    queued = 0
    for code in sorted(new.keys() | old.keys()):
        now_listed, before = new.get(code, {}), old.get(code, {})
        if now_listed == before:
            continue
        ordered = sorted(now_listed.values(), key=lambda s: s["rank"])
        session.add(
            DepartmentNotice(
                department_code=code,
                revision=publication.revision,
                body={
                    "notice_id": f"{publication.revision}:{code}",
                    "type": "SelectionList",
                    "version": 1,
                    "department_code": code,
                    "department": NAMES.get(code, code),
                    "revision": publication.revision,
                    "replaces_revision": latest,
                    "reason": publication.reason,
                    "released_at": publication.release_at.isoformat(),
                    "selected": ordered,
                    "added": sorted(now_listed.keys() - before.keys()),
                    "withdrawn": sorted(before.keys() - now_listed.keys()),
                    "changed": sorted(
                        a for a in now_listed.keys() & before.keys() if now_listed[a] != before[a]
                    ),
                },
                status="PENDING",
                attempts=0,
                next_attempt_at=now,
            )
        )
        queued += 1
    return queued


async def _claim(sessions: Sessions, now: datetime) -> list[DepartmentNotice]:
    """The oldest waiting notice of each department, if it is due. Later ones wait their turn."""
    async with sessions.begin() as session:
        await session.execute(text("SELECT pg_advisory_xact_lock(hashtext('results.departments'))"))
        oldest = await session.scalars(
            select(DepartmentNotice)
            .where(DepartmentNotice.status == "PENDING")
            .ext(distinct_on(DepartmentNotice.department_code))
            .order_by(DepartmentNotice.department_code, DepartmentNotice.revision)
        )
        due = [notice for notice in oldest if notice.next_attempt_at <= now]
        for notice in due:
            notice.attempts += 1
            notice.next_attempt_at = now + LEASE
        return due


async def deliver_due(sessions: Sessions, clock: Clock, endpoint: Endpoint) -> int:
    """Sends what is due, departments side by side, so one that is down holds up nobody else."""
    due = await _claim(sessions, await clock.now())

    async def send(notice: DepartmentNotice) -> bool:
        body = json.dumps(notice.body, sort_keys=True).encode()
        try:
            await endpoint.deliver(notice.department_code, body)
            accepted = True
        except Refused as error:
            accepted = False
            log.warning("notice %s not accepted (%s)", notice.body["notice_id"], error)
        now = await clock.now()
        async with sessions.begin() as session:
            stored = await session.get_one(
                DepartmentNotice, (notice.department_code, notice.revision), with_for_update=True
            )
            if stored.status != "PENDING":
                return accepted
            if accepted:
                stored.status, stored.delivered_at = "DELIVERED", now
            else:
                wait = min(FIRST_RETRY * 2 ** min(stored.attempts - 1, 20), LONGEST_RETRY)
                stored.next_attempt_at = now + timedelta(seconds=wait)
                if stored.attempts == ALERT_AFTER:
                    log.error(
                        "ALERT department %s has refused revision %d %d times; still retrying",
                        notice.department_code,
                        notice.revision,
                        ALERT_AFTER,
                    )
        return accepted

    return sum(await asyncio.gather(*map(send, due)))


async def notices(sessions: Sessions, department: str | None) -> list[dict]:
    """What has been sent to departments and whether it arrived. A department sees its own."""
    query = select(DepartmentNotice).order_by(
        DepartmentNotice.revision.desc(), DepartmentNotice.department_code
    )
    if department is not None:
        codes = [code for code, name in NAMES.items() if department in (code, name)]
        query = query.where(DepartmentNotice.department_code.in_(codes))
    async with sessions() as session:
        return [
            {
                "department_code": n.department_code,
                "revision": n.revision,
                "status": n.status,
                "attempts": n.attempts,
                "delivered_at": n.delivered_at,
                "notice": n.body,
            }
            for n in await session.scalars(query.limit(200))
        ]
