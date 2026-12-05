"""Sending notices. Each channel is tried at most once; silence moves on to the other channel.

A message is marked SENDING and saved before the vendor is called. If the worker dies there,
nobody knows whether it went, so it is never sent again on that channel.
"""

import logging
from datetime import timedelta
from typing import Protocol
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.services.notify.models import Contact, Notification
from app.shared.clock import Clock
from app.shared.events import Event

log = logging.getLogger("parikshahub.notify")

CHANNELS = ("whatsapp", "sms")
RECEIPT_WAIT = timedelta(seconds=30)
BATCH = 100

Sessions = async_sessionmaker[AsyncSession]


class VendorUnavailable(Exception):
    pass


class Vendor(Protocol):
    async def send(self, channel: str, message_id: str, to: str, text: str) -> None: ...

    async def delivered(self, channel: str, message_id: str) -> bool: ...


def message_id(row: Notification) -> str:
    subject = row.revision if row.kind == "result" else f"{row.kind}{row.revision}"
    return f"{row.applicant_id}:{subject}:{row.channel}"


def message_text(row: Notification) -> str:
    if row.kind == "card":
        return (
            "Your examination seat has changed and your earlier admit card is no longer valid. "
            "Sign in to download the new card once it is released."
        )
    return f"Your examination result (revision {row.revision}) is available."


async def record_contact(session: AsyncSession, event: Event) -> None:
    """FeeSettled consumer."""
    data = event.payload
    await session.execute(
        insert(Contact)
        .values(applicant_id=UUID(data["applicant_id"]), mobile=data.get("mobile", ""))
        .on_conflict_do_nothing()
    )


async def queue_notices(session: AsyncSession, event: Event) -> None:
    """ResultPublished consumer."""
    await session.execute(
        insert(Notification).on_conflict_do_nothing(),
        [
            {
                "applicant_id": UUID(applicant),
                "kind": "result",
                "revision": event.payload["revision"],
                "channel": CHANNELS[0],
                "status": "PENDING",
                "check_at": event.occurred_at,
            }
            for applicant in event.payload["applicant_ids"]
        ],
    )


async def queue_card_notices(session: AsyncSession, event: Event) -> None:
    """AdmitCardsReplaced consumer."""
    await session.execute(
        insert(Notification).on_conflict_do_nothing(),
        [
            {
                "applicant_id": UUID(card["applicant_id"]),
                "kind": "card",
                "revision": card["version"],
                "channel": CHANNELS[0],
                "status": "PENDING",
                "check_at": event.occurred_at,
            }
            for card in event.payload["cards"]
        ],
    )


async def _due(session: AsyncSession, now, statuses: tuple[str, ...]) -> list[Notification]:
    query = (
        select(Notification)
        .where(Notification.status.in_(statuses), Notification.check_at <= now)
        .order_by(Notification.check_at)
        .limit(BATCH)
        .with_for_update(skip_locked=True)
    )
    return list(await session.scalars(query))


async def send_once(sessions: Sessions, clock: Clock, vendor: Vendor) -> int:
    now = await clock.now()
    async with sessions.begin() as session:
        rows = await _due(session, now, ("PENDING",))
        for row in rows:
            row.status, row.check_at = "SENDING", now + RECEIPT_WAIT
        numbers = dict(
            (
                await session.execute(
                    select(Contact.applicant_id, Contact.mobile).where(
                        Contact.applicant_id.in_([r.applicant_id for r in rows])
                    )
                )
            ).all()
        )
    for row in rows:
        try:
            await vendor.send(
                row.channel,
                message_id(row),
                numbers.get(row.applicant_id, ""),
                message_text(row),
            )
        except VendorUnavailable:
            log.warning("no answer for %s; waiting for a receipt", message_id(row))
            continue
        async with sessions.begin() as session:
            stored = await session.get_one(
                Notification, (row.applicant_id, row.kind, row.revision, row.channel)
            )
            if stored.status == "SENDING":
                stored.status = "SENT"
    return len(rows)


async def check_once(sessions: Sessions, clock: Clock, vendor: Vendor) -> int:
    """Looks for receipts that are overdue, and falls back to the other channel."""
    now = await clock.now()
    async with sessions.begin() as session:
        rows = await _due(session, now, ("SENDING", "SENT"))
        for row in rows:
            try:
                arrived = await vendor.delivered(row.channel, message_id(row))
            except VendorUnavailable:
                row.check_at = now + RECEIPT_WAIT
                continue
            row.status = "DELIVERED" if arrived else "UNCONFIRMED"
            if arrived:
                continue
            other = next(c for c in CHANNELS if c != row.channel)
            added = await session.scalar(
                insert(Notification)
                .values(
                    applicant_id=row.applicant_id,
                    kind=row.kind,
                    revision=row.revision,
                    channel=other,
                    status="PENDING",
                    check_at=now,
                )
                .on_conflict_do_nothing()
                .returning(Notification.channel)
            )
            if added is None and row.channel == CHANNELS[1]:
                log.error("ALERT %s could not be reached on any channel", row.applicant_id)
        return len(rows)


async def unreached(sessions: Sessions) -> list[dict]:
    """Candidates both channels failed, for the helpdesk."""
    async with sessions() as session:
        rows = await session.execute(
            select(Notification.applicant_id, Notification.kind, Notification.revision)
            .where(Notification.status == "UNCONFIRMED")
            .group_by(Notification.applicant_id, Notification.kind, Notification.revision)
            .having(func.count() == len(CHANNELS))
            .limit(1000)
        )
        return [{"applicant_id": a, "kind": k, "revision": r} for a, k, r in rows]


async def counts(sessions: Sessions) -> dict:
    async with sessions() as session:
        rows = await session.execute(
            select(Notification.channel, Notification.status, func.count()).group_by(
                Notification.channel, Notification.status
            )
        )
        return {f"{channel}.{status.lower()}": total for channel, status, total in rows}
