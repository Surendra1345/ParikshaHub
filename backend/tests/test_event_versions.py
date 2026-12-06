"""Scenario 17: an event type changes shape and services on old and new versions run side by side.

FeeSettled is read by three services. It is sent in the shape of an older producer (fewer fields),
the current shape, and a newer one (an extra field and an unknown nested one, version 2). Every
consumer must take all three, and a message that arrives twice must still count once.
"""

import json
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from app.services.allocation import runs
from app.services.allocation.models import CandidateRow
from app.services.exam import scoring
from app.services.exam.models import ExamCandidate
from app.services.notify import delivery
from app.services.notify.models import Contact
from app.shared.consumer import handle_once
from app.shared.events import Event
from tests.test_allocation import OPENED

CONSUMERS = {
    "allocation": (runs.record_candidate, CandidateRow),
    "exam": (scoring.record_candidate, ExamCandidate),
    "notify": (delivery.record_contact, Contact),
}


def oldest() -> dict:
    """What a producer sent before name, token and registration number were added."""
    return {
        "applicant_id": str(uuid4()),
        "applied_at": OPENED.isoformat(),
        "district_preferences": ["Amaravanam", "Nandigiri", "Kondapalli"],
        "mobile": "9000000001",
        "email": "old@example.com",
        "post_preferences": ["D01-OF"],
    }


def current() -> dict:
    return {
        **oldest(),
        "name": "Current Shape",
        "date_of_birth": "1999-01-01",
        "token_hash": "t" * 64,
        "lookup_hash": "l" * 64,
        "registration_no": "PH26-AAAAAAAA",
        "needs_wheelchair_access": False,
        "needs_scribe": False,
    }


def newer() -> dict:
    """A later producer: version 2 adds fields these consumers have never heard of."""
    return {**current(), "name": "Newer Shape", "household": {"income_band": 3}, "priority_tier": "gold"}


def wire(version: int, payload: dict, **extra) -> Event:
    """Goes through JSON like a real message, so envelope fields it lacks or adds are tested too."""
    body = {
        "type": "FeeSettled",
        "version": version,
        "occurred_at": OPENED.isoformat(),
        "trace_id": "t",
        "aggregate_id": payload["applicant_id"],
        "payload": payload,
        **extra,
    }
    return Event.model_validate_json(json.dumps(body))


async def count(sessions, table) -> int:
    async with sessions() as session:
        return await session.scalar(select(func.count()).select_from(table))


@pytest.mark.integration
@pytest.mark.parametrize("service", CONSUMERS)
async def test_every_consumer_takes_an_older_current_and_newer_shape(sessions, service):
    handler, table = CONSUMERS[service]
    events = [
        wire(1, oldest()),
        wire(1, current()),
        wire(2, newer(), brand_new_envelope_field="ignored"),
    ]
    for event in events:
        await handle_once(sessions, service, event, handler)
    assert await count(sessions, table) == 3


@pytest.mark.integration
@pytest.mark.parametrize("service", CONSUMERS)
async def test_a_newer_message_delivered_twice_is_still_counted_once(sessions, service):
    handler, table = CONSUMERS[service]
    event = wire(2, newer())
    for _ in range(2):
        await handle_once(sessions, service, event, handler)
    assert await count(sessions, table) == 1


def test_an_envelope_from_an_older_producer_defaults_what_it_lacks():
    event = Event.model_validate_json(
        json.dumps(
            {
                "type": "FeeSettled",
                "occurred_at": OPENED.isoformat(),
                "trace_id": "t",
                "aggregate_id": "a",
                "payload": {"applicant_id": "a"},
            }
        )
    )
    assert event.version == 1 and event.sequence == 0
