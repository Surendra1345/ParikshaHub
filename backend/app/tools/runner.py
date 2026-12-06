"""What the scenarios share."""

import asyncio
import hashlib
import time

import httpx

from app.shared.events import Event
from app.shared.trace import use_trace_id


class Report:
    def __init__(self) -> None:
        self.failed = False

    def check(self, label: str, actual, expected) -> None:
        ok = actual == expected
        self.failed |= not ok
        print(
            f"  {'PASS' if ok else 'FAIL'}  {label}: {actual!r}" + ("" if ok else f" (expected {expected!r})")
        )


def fee_settled(person) -> Event:
    return Event(
        type="FeeSettled",
        occurred_at=person.applied_at,
        aggregate_id=person.id,
        trace_id=use_trace_id(),
        payload={
            "applicant_id": person.id,
            "applied_at": person.applied_at.isoformat(),
            "district_preferences": list(person.preferences),
            "needs_wheelchair_access": person.wheelchair,
            "needs_scribe": person.scribe,
            "name": f"Demo Candidate {person.id[:6]}",
            "date_of_birth": "2000-01-15",
        },
    )


async def wait_for(read, done, what: str, limit: float = 900):
    deadline = time.monotonic() + limit
    while True:
        try:
            value = await read()
        except httpx.HTTPError as error:
            print(f"  (could not read {what}: {type(error).__name__}; trying again)")
        else:
            if done(value):
                return value
        if time.monotonic() > deadline:
            raise SystemExit(f"RESULT: FAILED (gave up waiting for {what})")
        await asyncio.sleep(1)


def sha(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


INDEPENDENT_NORMALISATION = """
    WITH marks AS (
        SELECT m.applicant_id, m.shift, m.normalised, s.quarters / 4.0 AS raw
        FROM merit m JOIN result_revision r ON r.number = m.revision
        JOIN score s ON s.barcode = m.barcode AND s.key_version = r.key_version
        WHERE m.revision = :revision),
    shift AS (SELECT shift, avg(raw) AS mean, stddev_pop(raw) AS sd FROM marks GROUP BY shift),
    overall AS (SELECT avg(raw) AS mean, stddev_pop(raw) AS sd FROM marks)
    SELECT count(*) FROM marks JOIN shift USING (shift), overall
    WHERE abs(marks.normalised - CASE WHEN shift.sd = 0 THEN overall.mean
        ELSE (marks.raw - shift.mean) / shift.sd * overall.sd + overall.mean END) > 0.0050001
"""
