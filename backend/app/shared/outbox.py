import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.shared.events import Event
from app.shared.models import OutboxEvent
from app.shared.trace import current_trace_id, use_trace_id

log = logging.getLogger("parikshahub.outbox")

Publish = Callable[[Event], Awaitable[None]]


def add_event(
    session: AsyncSession,
    type: str,
    aggregate_id: str,
    payload: dict,
    *,
    version: int = 1,
    sequence: int = 0,
    occurred_at: datetime | None = None,
) -> Event:
    """Stages an event in the caller's transaction: it is saved only if the state change is."""
    event = Event(
        type=type,
        version=version,
        aggregate_id=aggregate_id,
        sequence=sequence,
        payload=payload,
        trace_id=current_trace_id() or use_trace_id(),
        occurred_at=occurred_at or datetime.now(UTC),
    )
    session.add(
        OutboxEvent(
            event_id=event.event_id,
            type=event.type,
            version=event.version,
            aggregate_id=event.aggregate_id,
            sequence=event.sequence,
            payload=event.payload,
            trace_id=event.trace_id,
            created_at=event.occurred_at,
        )
    )
    return event


async def relay_once(sessions: async_sessionmaker[AsyncSession], publish: Publish, batch: int = 100) -> int:
    """Publishes waiting events and marks them sent, in one transaction.

    If publishing fails, or the process dies before the commit, the rows stay unpublished and are
    sent again. Delivery is therefore at least once; consumers drop repeats through their inbox.
    SKIP LOCKED lets several copies of a service relay without sending the same row together.
    """
    async with sessions.begin() as session:
        rows = (
            await session.scalars(
                select(OutboxEvent)
                .where(OutboxEvent.published_at.is_(None))
                .order_by(OutboxEvent.created_at)
                .limit(batch)
                .with_for_update(skip_locked=True)
            )
        ).all()
        for row in rows:
            await publish(
                Event(
                    event_id=row.event_id,
                    type=row.type,
                    version=row.version,
                    occurred_at=row.created_at,
                    trace_id=row.trace_id,
                    aggregate_id=row.aggregate_id,
                    sequence=row.sequence,
                    payload=row.payload,
                )
            )
            row.published_at = datetime.now(UTC)
        return len(rows)


async def run_relay(sessions: async_sessionmaker[AsyncSession], publish: Publish, idle: float = 0.5) -> None:
    """Relays forever. A broker or database outage is logged and retried, never fatal."""
    delay = idle
    while True:
        try:
            sent = await relay_once(sessions, publish)
            delay = idle
            if sent:
                continue
        except asyncio.CancelledError:
            raise
        except Exception:
            delay = min(delay * 2, 10)
            log.exception("relay failed, retrying in %.1fs", delay)
        await asyncio.sleep(delay)
