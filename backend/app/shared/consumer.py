import logging
from collections.abc import Awaitable, Callable

import aio_pika
from aio_pika.abc import AbstractChannel, AbstractIncomingMessage
from pydantic import ValidationError
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.shared.broker import Subscription, declare_subscription
from app.shared.events import Event
from app.shared.models import InboxEvent
from app.shared.trace import use_trace_id

log = logging.getLogger("parikshahub.consumer")

ATTEMPT_HEADER = "x-attempt"

Handler = Callable[[AsyncSession, Event], Awaitable[None]]


async def handle_once(
    sessions: async_sessionmaker[AsyncSession], consumer: str, event: Event, handler: Handler
) -> bool:
    """Runs the handler unless this consumer already handled the event.

    The inbox row and the handler's changes commit together, so a failure leaves neither behind.
    """
    async with sessions.begin() as session:
        first_time = await session.scalar(
            insert(InboxEvent)
            .values(event_id=event.event_id, consumer=consumer)
            .on_conflict_do_nothing()
            .returning(InboxEvent.event_id)
        )
        if first_time is None:
            return False
        await handler(session, event)
        return True


async def consume(
    channel: AbstractChannel,
    subscription: Subscription,
    sessions: async_sessionmaker[AsyncSession],
    handler: Handler,
    prefetch: int = 10,
) -> None:
    """Starts consuming. Prefetch limits work in hand, so a slow consumer leaves the rest queued."""
    await channel.set_qos(prefetch_count=prefetch)
    queue = await declare_subscription(channel, subscription)

    async def move(message: AbstractIncomingMessage, queue_name: str, attempt: int) -> None:
        await channel.default_exchange.publish(
            aio_pika.Message(
                body=message.body,
                message_id=message.message_id,
                content_type=message.content_type,
                delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
                headers={ATTEMPT_HEADER: attempt},
            ),
            routing_key=queue_name,
        )

    async def on_message(message: AbstractIncomingMessage) -> None:
        try:
            attempt = int((message.headers or {}).get(ATTEMPT_HEADER, 0))
            try:
                event = Event.model_validate_json(message.body)
            except ValidationError:
                # Retrying cannot repair a malformed message.
                log.error(
                    "ALERT unreadable message %s moved to %s",
                    message.message_id,
                    subscription.dead_letter_queue,
                )
                await move(message, subscription.dead_letter_queue, attempt)
            else:
                use_trace_id(event.trace_id)
                try:
                    await handle_once(sessions, subscription.queue, event, handler)
                except Exception:
                    if attempt < len(subscription.retry_delays):
                        log.exception("event %s failed, retry %d", event.event_id, attempt + 1)
                        await move(message, subscription.retry_queue(attempt + 1), attempt + 1)
                    else:
                        log.exception(
                            "ALERT event %s moved to %s", event.event_id, subscription.dead_letter_queue
                        )
                        await move(message, subscription.dead_letter_queue, attempt)
            # Acknowledged only after the effect, or the copy, is safely stored.
            await message.ack()
        except Exception:
            log.exception("could not settle message %s, returning it", message.message_id)
            await message.nack(requeue=True)

    await queue.consume(on_message)
