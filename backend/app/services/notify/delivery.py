"""Sending notices. Each channel is tried at most once; silence moves on to the other phone channel.
Mail goes separately, once, to those who gave an address.

A message is marked SENDING and saved before the vendor is called. If the worker dies there,
nobody knows whether it went, so it is never sent again on that channel.
"""

import asyncio
import hmac
import logging
from datetime import timedelta
from typing import Protocol
from uuid import UUID

from sqlalchemy import exists, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import aliased

from app.services.notify.models import Contact, Notification
from app.shared.clock import Clock
from app.shared.events import Event
from app.shared.mail import MailUnavailable

log = logging.getLogger("parikshahub.notify")

CHANNELS = ("whatsapp", "sms")  # phone channels, each the fallback of the other
MAIL = "mail"
RECEIPT_WAIT = timedelta(seconds=30)
BATCH = 100
AT_ONCE = 10  # vendor calls side by side
BUSY_WAIT = timedelta(seconds=1)

Sessions = async_sessionmaker[AsyncSession]


class VendorUnavailable(Exception):
    pass


class VendorBusy(Exception):
    """The vendor refused because of its limit: the message certainly did not go."""


class Pace(Protocol):
    async def wait(self, channel: str) -> None: ...


class Mailer(Protocol):
    async def send(self, to: str, subject: str, text: str) -> None: ...


class Vendor(Protocol):
    async def send(self, channel: str, message_id: str, to: str, text: str) -> None: ...

    async def delivered(self, channel: str, message_id: str) -> bool: ...


def message_id(row: Notification) -> str:
    subject = row.revision if row.kind == "result" else f"{row.kind}{row.revision}"
    return f"{row.applicant_id}:{subject}:{row.channel}"


SUBJECTS = {
    "paid": "Fee received",
    "released": "Your admit card is ready",
    "card": "Your examination seat has changed",
    "result": "Your examination result",
}


def message_text(row: Notification) -> str:
    if row.kind == "paid":
        return "We received your examination fee of Rs 500. Your application is confirmed."
    if row.kind == "released":
        return "Your admit card is ready. Sign in to ParikshaHub to download it."
    if row.kind == "card":
        return (
            "Your examination seat has changed and your earlier admit card is no longer valid. "
            "Sign in to download the new card once it is released."
        )
    return f"Your examination result (revision {row.revision}) is available."


async def _queue(session: AsyncSession, event: Event, kind: str, subjects: list[tuple[UUID, int]]) -> None:
    """One phone message and one mail per candidate and subject, however often the event arrives."""
    if not subjects:
        return
    await session.execute(
        insert(Notification).on_conflict_do_nothing(),
        [
            {
                "applicant_id": applicant,
                "kind": kind,
                "revision": revision,
                "channel": channel,
                "status": "PENDING",
                "check_at": event.occurred_at,
                "created_at": event.occurred_at,
            }
            for applicant, revision in subjects
            for channel in (CHANNELS[0], MAIL)
        ],
    )


async def record_contact(session: AsyncSession, event: Event) -> None:
    """FeeSettled consumer: remembers how to reach the candidate and confirms the payment."""
    data = event.payload
    applicant = UUID(data["applicant_id"])
    mobile, email = data.get("mobile", ""), data.get("email", "")
    await session.execute(
        insert(Contact)
        .values(applicant_id=applicant, mobile=mobile, email=email, token_hash=data.get("token_hash", ""))
        .on_conflict_do_nothing()
    )
    if mobile or email:
        await _queue(session, event, "paid", [(applicant, 1)])


async def queue_notices(session: AsyncSession, event: Event) -> None:
    """ResultPublished consumer."""
    revision = event.payload["revision"]
    await _queue(session, event, "result", [(UUID(a), revision) for a in event.payload["applicant_ids"]])


async def queue_card_notices(session: AsyncSession, event: Event) -> None:
    """AdmitCardsReplaced and AdmitCardsIssued consumer."""
    kind = "released" if event.type == "AdmitCardsIssued" else "card"
    cards = event.payload.get("cards", [])
    await _queue(session, event, kind, [(UUID(c["applicant_id"]), c["version"]) for c in cards])


async def _due(
    session: AsyncSession, now, statuses: tuple[str, ...], channels: tuple[str, ...] = CHANNELS
) -> list[Notification]:
    query = (
        select(Notification)
        .where(
            Notification.status.in_(statuses),
            Notification.check_at <= now,
            Notification.channel.in_(channels),
        )
        .order_by(Notification.check_at)
        .limit(BATCH)
        .with_for_update(skip_locked=True)
    )
    return list(await session.scalars(query))


async def _claim(sessions: Sessions, now, channels: tuple[str, ...]) -> tuple[list[Notification], dict]:
    """Marks due messages as being sent. One whose contact has not arrived yet waits."""
    async with sessions.begin() as session:
        rows = await _due(session, now, ("PENDING",), channels)
        contacts = {
            c.applicant_id: c
            for c in await session.scalars(
                select(Contact).where(Contact.applicant_id.in_([r.applicant_id for r in rows]))
            )
        }
        claimed = []
        for row in rows:
            contact = contacts.get(row.applicant_id)
            if contact and row.channel == MAIL and not contact.email:
                row.status = "NO_ADDRESS"
                continue
            row.check_at = now + RECEIPT_WAIT
            if contact:
                row.status = "SENDING"
                claimed.append(row)
    return claimed, contacts


async def _finish(sessions: Sessions, row: Notification, status: str, again_at=None) -> None:
    async with sessions.begin() as session:
        stored = await session.get_one(Notification, (row.applicant_id, row.kind, row.revision, row.channel))
        if stored.status == "SENDING":
            stored.status = status
            if again_at:
                stored.check_at = again_at


async def send_once(sessions: Sessions, clock: Clock, vendor: Vendor, pace: Pace | None = None) -> int:
    rows, contacts = await _claim(sessions, await clock.now(), CHANNELS)
    free = asyncio.Semaphore(AT_ONCE)

    async def send(row: Notification) -> None:
        if pace:
            await pace.wait(row.channel)
        async with free:
            try:
                await vendor.send(
                    row.channel, message_id(row), contacts[row.applicant_id].mobile, message_text(row)
                )
            except VendorBusy:
                await _finish(sessions, row, "PENDING", await clock.now() + BUSY_WAIT)
                return
            except VendorUnavailable:
                log.warning("no answer for %s; waiting for a receipt", message_id(row))
                return
            await _finish(sessions, row, "SENT")

    await asyncio.gather(*map(send, rows))
    return len(rows)


async def mail_once(sessions: Sessions, clock: Clock, mailer: Mailer) -> int:
    """A mail server gives no receipt, so a mail is sent once and never again."""
    now = await clock.now()
    async with sessions.begin() as session:
        # Left behind by a worker that stopped while sending.
        await session.execute(
            update(Notification)
            .where(
                Notification.channel == MAIL, Notification.status == "SENDING", Notification.check_at <= now
            )
            .values(status="UNCONFIRMED")
        )
    rows, contacts = await _claim(sessions, now, (MAIL,))
    for row in rows:
        try:
            await mailer.send(contacts[row.applicant_id].email, SUBJECTS[row.kind], message_text(row))
        except MailUnavailable:
            log.warning("mail %s may not have gone; it is not sent again", message_id(row))
            await _finish(sessions, row, "UNCONFIRMED")
            continue
        await _finish(sessions, row, "MAILED")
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
    """Candidates both phone channels failed and no mail reached, for the helpdesk."""
    mailed = aliased(Notification)
    async with sessions() as session:
        rows = await session.execute(
            select(Notification.applicant_id, Notification.kind, Notification.revision)
            .where(
                Notification.status == "UNCONFIRMED",
                Notification.channel.in_(CHANNELS),
                ~exists().where(
                    mailed.applicant_id == Notification.applicant_id,
                    mailed.kind == Notification.kind,
                    mailed.revision == Notification.revision,
                    mailed.status == "MAILED",
                ),
            )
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


async def own_messages(sessions: Sessions, applicant_id: UUID, token_hash: str) -> list[dict] | None:
    """What the candidate has been sent, newest first. None if the key is not theirs."""
    async with sessions() as session:
        contact = await session.get(Contact, applicant_id)
        if (
            contact is None
            or not contact.token_hash
            or not hmac.compare_digest(contact.token_hash, token_hash)
        ):
            return None
        rows = (
            await session.scalars(
                select(Notification)
                .where(Notification.applicant_id == applicant_id)
                .order_by(
                    Notification.created_at.desc().nulls_last(), Notification.kind, Notification.channel
                )
            )
        ).all()
    messages: dict[tuple[str, int], dict] = {}
    for row in rows:
        entry = messages.setdefault(
            (row.kind, row.revision),
            {
                "kind": row.kind,
                "subject": SUBJECTS[row.kind],
                "text": message_text(row),
                "at": row.created_at,
                "channels": {},
            },
        )
        entry["channels"][row.channel] = row.status
    return list(messages.values())


async def statuses(sessions: Sessions, applicant_ids: list[UUID]) -> dict:
    """Whether each candidate has been told their card is ready, for the controller's list."""
    found: dict[str, dict] = {str(i): {} for i in applicant_ids}
    async with sessions() as session:
        rows = await session.scalars(
            select(Notification)
            .where(Notification.applicant_id.in_(applicant_ids), Notification.kind == "released")
            .order_by(Notification.revision)
        )
        for row in rows:
            found[str(row.applicant_id)][row.channel] = row.status
    return found
