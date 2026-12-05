from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.shared.app import create_app
from app.shared.clock import SharedClock
from app.shared.events import Event


@pytest.mark.integration
async def test_the_clock_can_be_moved_for_every_service(redis):
    first, second = SharedClock(redis), SharedClock(redis)
    target = datetime(2027, 1, 15, 10, 0, tzinfo=UTC)
    try:
        await first.set(target)
        assert abs(await second.now() - target) < timedelta(seconds=2)
    finally:
        await first.reset()
    assert abs(await second.now() - datetime.now(UTC)) < timedelta(seconds=2)


def test_a_valid_trace_id_is_kept_and_a_bad_one_replaced():
    client = TestClient(create_app("demo"))
    kept = client.get("/health", headers={"x-trace-id": "abc12345-trace"})
    replaced = client.get("/health", headers={"x-trace-id": "bad id!"})
    assert kept.headers["x-trace-id"] == "abc12345-trace"
    assert replaced.headers["x-trace-id"] != "bad id!"


def test_a_newer_message_with_extra_fields_is_still_readable():
    event = Event.model_validate(
        {
            "type": "thing.happened",
            "version": 2,
            "occurred_at": "2026-12-05T06:00:00Z",
            "trace_id": "t",
            "aggregate_id": "a",
            "payload": {},
            "added_in_version_2": True,
        }
    )
    assert event.version == 2
