"""RabbitMQ layout.

events (topic exchange) --> one durable queue per consumer
    handler fails      --> <queue>.retry.<n>  waits, then returns to <queue>
    keeps failing      --> <queue>.dlq        kept until a person replays it
    nothing subscribed --> events.unrouted    kept, never silently dropped
"""

from collections.abc import Sequence
from dataclasses import dataclass

import aio_pika
from aio_pika.abc import AbstractChannel, AbstractExchange

from app.shared.events import Event

EXCHANGE = "events"
UNROUTED = "events.unrouted"
DEFAULT_DELAYS = (5.0, 30.0, 300.0)


@dataclass(frozen=True)
class Subscription:
    queue: str
    event_types: tuple[str, ...]
    retry_delays: tuple[float, ...] = DEFAULT_DELAYS

    @property
    def dead_letter_queue(self) -> str:
        return f"{self.queue}.dlq"

    def retry_queue(self, attempt: int) -> str:
        return f"{self.queue}.retry.{attempt}"


# Every consumer is listed here. Publishers declare them all, so an event published before
# its consumer has ever started still waits in that consumer's queue.
ALLOCATION_INTAKE = Subscription("allocation.intake", ("FeeSettled",))
ALLOCATION_RUN = Subscription("allocation.run", ("AllocationRequested",))

ADMIT_CARDS = Subscription("admitcard.bulk", ("AdmitCardBatchRequested",))
# A reissued card goes here, to its own workers, so it never waits behind a bulk run.
URGENT_CARDS = Subscription("admitcard.urgent", ("AdmitCardUrgentRequested",))

SHEET_INGEST = Subscription("ingest.sheet", ("SheetUploaded",))
EXAM_INTAKE = Subscription("exam.intake", ("FeeSettled",))
SCORING = Subscription("scoring.batch", ("ScoreBatchRequested",))
MERIT = Subscription("scoring.merit", ("ScoringCompleted",))
RESULTS_INTAKE = Subscription("results.intake", ("ResultsPrepared",))
NOTIFY_INTAKE = Subscription("notify.intake", ("FeeSettled",))
NOTIFY_RESULTS = Subscription("notify.results", ("ResultPublished",))
NOTIFY_CARDS = Subscription("notify.cards", ("AdmitCardsReplaced", "AdmitCardsIssued"))
NOTIFY_ALERTS = Subscription("notify.alerts", ("SheetRejected",))

SUBSCRIPTIONS: tuple[Subscription, ...] = (
    ALLOCATION_INTAKE,
    ALLOCATION_RUN,
    ADMIT_CARDS,
    URGENT_CARDS,
    SHEET_INGEST,
    EXAM_INTAKE,
    SCORING,
    MERIT,
    RESULTS_INTAKE,
    NOTIFY_INTAKE,
    NOTIFY_RESULTS,
    NOTIFY_CARDS,
    NOTIFY_ALERTS,
)


def _dead_letter_to(queue: str) -> dict:
    return {
        "x-queue-type": "quorum",
        "x-dead-letter-exchange": "",
        "x-dead-letter-routing-key": queue,
        # Without these two, a broker failure during dead-lettering could lose the message.
        "x-dead-letter-strategy": "at-least-once",
        "x-overflow": "reject-publish",
    }


async def declare_exchange(channel: AbstractChannel) -> AbstractExchange:
    unrouted = await channel.declare_exchange(UNROUTED, aio_pika.ExchangeType.FANOUT, durable=True)
    keep = await channel.declare_queue(UNROUTED, durable=True, arguments={"x-queue-type": "quorum"})
    await keep.bind(unrouted)
    return await channel.declare_exchange(
        EXCHANGE, aio_pika.ExchangeType.TOPIC, durable=True, arguments={"alternate-exchange": UNROUTED}
    )


async def declare_subscription(channel: AbstractChannel, subscription: Subscription):
    exchange = await declare_exchange(channel)
    await channel.declare_queue(
        subscription.dead_letter_queue, durable=True, arguments={"x-queue-type": "quorum"}
    )
    # If a message keeps crashing its consumer, the broker's delivery limit sends it to the DLQ.
    queue = await channel.declare_queue(
        subscription.queue, durable=True, arguments=_dead_letter_to(subscription.dead_letter_queue)
    )
    for attempt, delay in enumerate(subscription.retry_delays, start=1):
        await channel.declare_queue(
            subscription.retry_queue(attempt),
            durable=True,
            arguments={**_dead_letter_to(subscription.queue), "x-message-ttl": int(delay * 1000)},
        )
    for event_type in subscription.event_types:
        await queue.bind(exchange, routing_key=event_type)
    return queue


class Publisher:
    """Publishes with broker confirmation: returning normally means the broker has the message."""

    def __init__(self, url: str, subscriptions: Sequence[Subscription] = SUBSCRIPTIONS) -> None:
        self.url = url
        self.subscriptions = subscriptions
        self._connection = None
        self._exchange: AbstractExchange | None = None

    async def publish(self, event: Event) -> None:
        if self._exchange is None or self._connection is None or self._connection.is_closed:
            await self.close()
            self._connection = await aio_pika.connect(self.url, timeout=5)
            channel = await self._connection.channel(publisher_confirms=True)
            for subscription in self.subscriptions:
                await declare_subscription(channel, subscription)
            self._exchange = await declare_exchange(channel)
        try:
            await self._exchange.publish(
                aio_pika.Message(
                    body=event.model_dump_json().encode(),
                    message_id=str(event.event_id),
                    content_type="application/json",
                    delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
                ),
                routing_key=event.type,
                timeout=5,
            )
        except Exception:
            await self.close()
            raise

    async def close(self) -> None:
        connection, self._connection, self._exchange = self._connection, None, None
        if connection is not None and not connection.is_closed:
            await connection.close()
