import asyncio
import uuid
from datetime import UTC, datetime

import aio_pika
import pytest
from sqlalchemy import func, select

from app.shared.broker import Publisher, Subscription, declare_subscription
from app.shared.consumer import consume, handle_once
from app.shared.events import Event
from app.shared.models import InboxEvent, OutboxEvent
from app.shared.outbox import add_event, relay_once

pytestmark = pytest.mark.integration


def subscription() -> Subscription:
    name = f"test.{uuid.uuid4().hex}"
    return Subscription(queue=name, event_types=(f"{name}.happened",), retry_delays=(0.1, 0.1))


def event(sub: Subscription, **payload) -> Event:
    return Event(
        type=sub.event_types[0],
        occurred_at=datetime.now(UTC),
        trace_id="trace-from-test",
        aggregate_id="a-1",
        payload=payload,
    )


async def count(sessions, model, *where) -> int:
    async with sessions() as session:
        return await session.scalar(select(func.count()).select_from(model).where(*where))


async def eventually(condition, timeout: float = 10):
    async with asyncio.timeout(timeout):
        while not (result := await condition()):
            await asyncio.sleep(0.05)
        return result


async def take(channel, queue_name: str):
    queue = await channel.get_queue(queue_name)

    async def get():
        return await queue.get(fail=False, no_ack=True)

    return await eventually(get)


async def test_event_is_saved_only_if_the_state_change_commits(sessions):
    with pytest.raises(RuntimeError):
        async with sessions.begin() as session:
            add_event(session, "thing.happened", "a-1", {})
            await session.flush()
            raise RuntimeError("crash before commit")
    assert await count(sessions, OutboxEvent) == 0


async def test_event_survives_a_broker_failure_and_is_sent_later(sessions):
    async with sessions.begin() as session:
        add_event(session, "thing.happened", "a-1", {})

    async def broker_down(_event):
        raise ConnectionError("broker down")

    with pytest.raises(ConnectionError):
        await relay_once(sessions, broker_down)
    assert await count(sessions, OutboxEvent, OutboxEvent.published_at.is_(None)) == 1

    sent: list[Event] = []

    async def broker_up(published):
        sent.append(published)

    assert await relay_once(sessions, broker_up) == 1
    assert await relay_once(sessions, broker_up) == 0
    assert len(sent) == 1


async def test_two_relays_never_send_the_same_row_together(sessions):
    async with sessions.begin() as session:
        for number in range(20):
            add_event(session, "thing.happened", str(number), {})
    sent: list[uuid.UUID] = []

    async def publish(published):
        await asyncio.sleep(0.005)
        sent.append(published.event_id)

    await asyncio.gather(relay_once(sessions, publish, batch=20), relay_once(sessions, publish, batch=20))
    assert len(sent) == len(set(sent)) == 20


async def test_concurrent_duplicates_have_one_effect(sessions):
    sub = subscription()
    message = event(sub)
    effects = []

    async def handler(_session, received):
        await asyncio.sleep(0.05)
        effects.append(received.event_id)

    results = await asyncio.gather(*(handle_once(sessions, sub.queue, message, handler) for _ in range(5)))
    assert sorted(results) == [False, False, False, False, True]
    assert len(effects) == 1


async def test_a_failed_handler_leaves_nothing_behind(sessions):
    sub = subscription()

    async def handler(session, _event):
        add_event(session, "follow.up", "a-1", {})
        await session.flush()
        raise RuntimeError("died halfway")

    with pytest.raises(RuntimeError):
        await handle_once(sessions, sub.queue, event(sub), handler)
    assert await count(sessions, InboxEvent) == 0
    assert await count(sessions, OutboxEvent) == 0


async def test_outbox_to_consumer_keeps_the_trace_id(sessions, channel, rabbitmq_url):
    sub = subscription()
    received: list[Event] = []

    async def handler(_session, incoming):
        received.append(incoming)

    # Published before any consumer has started: the event must wait, not vanish.
    async with sessions.begin() as session:
        created = add_event(session, sub.event_types[0], "a-1", {"n": 1})
    publisher = Publisher(rabbitmq_url, subscriptions=(sub,))
    await relay_once(sessions, publisher.publish)
    await publisher.close()

    await consume(channel, sub, sessions, handler)

    async def arrived():
        return received

    await eventually(arrived)
    assert received[0].event_id == created.event_id
    assert received[0].trace_id == created.trace_id


async def test_failing_message_is_retried_then_dead_lettered_without_blocking(sessions, channel):
    sub = subscription()
    attempts = {"bad": 0, "good": 0}

    async def handler(_session, incoming):
        kind = incoming.payload["kind"]
        attempts[kind] += 1
        if kind == "bad":
            raise RuntimeError("cannot process")

    await consume(channel, sub, sessions, handler, prefetch=1)
    for kind in ("bad", "good"):
        await channel.default_exchange.publish(
            aio_pika.Message(body=event(sub, kind=kind).model_dump_json().encode()), routing_key=sub.queue
        )

    dead = await take(channel, sub.dead_letter_queue)
    assert Event.model_validate_json(dead.body).payload == {"kind": "bad"}
    assert attempts == {"bad": 3, "good": 1}


async def test_unreadable_message_goes_straight_to_the_dead_letter_queue(sessions, channel):
    sub = subscription()

    async def handler(_session, _event):
        raise AssertionError("must not run")

    await consume(channel, sub, sessions, handler)
    await channel.default_exchange.publish(aio_pika.Message(body=b"\x00 not json"), routing_key=sub.queue)

    assert (await take(channel, sub.dead_letter_queue)).body == b"\x00 not json"


async def test_an_event_nobody_subscribes_to_is_kept(channel, rabbitmq_url):
    sub = subscription()
    publisher = Publisher(rabbitmq_url, subscriptions=())
    message = event(sub)
    await publisher.publish(message)
    await publisher.close()
    await declare_subscription(channel, sub)
    queue = await channel.get_queue("events.unrouted")

    async def find():
        item = await queue.get(fail=False, no_ack=True)
        return item if item and item.message_id == str(message.event_id) else None

    assert await eventually(find)
