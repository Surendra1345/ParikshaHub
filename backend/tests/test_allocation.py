import random
from collections import Counter
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from app.services.allocation import runs
from app.services.allocation.allocate import SHIFTS, Candidate, Centre, allocate, output_hash
from app.services.allocation.demo import FULL_SEATS, demo_candidates, demo_centres
from app.services.allocation.models import Assignment, Run
from app.shared.consumer import handle_once
from app.shared.districts import DISTRICTS
from app.shared.events import Event
from app.shared.models import OutboxEvent

D1, D2, D3, D4 = DISTRICTS[:4]
OPENED = datetime(2026, 9, 1, tzinfo=UTC)


def candidate(name, minute=0, preferences=(D1, D2, D3), **needs):
    return Candidate(name, OPENED + timedelta(minutes=minute), preferences, **needs)


def assert_rules(centres, candidates, seats, unseated):
    """Invariants 2 and 3, checked from the outside."""
    by_centre = {c.id: c for c in centres}
    people = {c.id: c for c in candidates}
    assert sorted([s.candidate_id for s in seats] + [u.candidate_id for u in unseated]) == sorted(people)
    assert len({(s.centre_id, s.shift, s.seat_no) for s in seats}) == len(seats)
    scribes = Counter()
    for seat in seats:
        centre, person = by_centre[seat.centre_id], people[seat.candidate_id]
        assert seat.shift in SHIFTS and 1 <= seat.seat_no <= centre.capacity
        if person.wheelchair:
            assert seat.seat_no <= centre.wheelchair_seats
        scribes[seat.centre_id, seat.shift] += person.scribe
        if seat.preference:
            assert person.preferences[seat.preference - 1] == centre.district
        else:
            assert centre.district not in person.preferences
    assert all(count <= by_centre[centre_id].scribe_places for (centre_id, _), count in scribes.items())


def test_the_earlier_applicant_gets_the_preferred_district():
    centres = [Centre("A", D1, 1, 0, 0), Centre("B", D2, 5, 0, 0)]
    people = [candidate(f"p{i}", minute=i) for i in range(5)]
    seats, unseated = allocate(centres, people)
    first = {s.candidate_id for s in seats if s.centre_id == "A"}
    assert first == {"p0", "p1", "p2"}  # one seat in each of three shifts
    assert {s.preference for s in seats if s.centre_id == "B"} == {2}
    assert not unseated


def test_accessibility_needs_come_first_even_when_applied_last():
    centres = [Centre("A", D1, 2, 1, 1)]
    people = [candidate(f"p{i}", minute=i) for i in range(3)]
    people += [candidate("w", minute=99, wheelchair=True), candidate("s", minute=99, scribe=True)]
    seats, unseated = allocate(centres, people)
    assert_rules(centres, people, seats, unseated)
    assert not unseated
    assert next(s for s in seats if s.candidate_id == "w").seat_no == 1


def test_an_unmet_need_is_reported_never_downgraded():
    centres = [Centre("A", D1, 5, 0, 0)]
    seats, unseated = allocate(centres, [candidate("w", wheelchair=True), candidate("s", scribe=True)])
    assert not seats
    assert [u.candidate_id for u in unseated] == ["s", "w"]


def test_full_preferences_fall_back_to_another_district():
    centres = [Centre("A", D4, 1, 0, 0)]
    seats, _ = allocate(centres, [candidate("p")])
    assert seats[0].preference == 0


def test_shifts_fill_evenly():
    seats, _ = allocate([Centre("A", D1, 100, 0, 0)], [candidate(f"p{i:02d}", i) for i in range(30)])
    assert Counter(s.shift for s in seats) == {1: 10, 2: 10, 3: 10}


@pytest.mark.parametrize("seed", range(150))
def test_invariants_2_and_3_on_random_inputs(seed):
    rng = random.Random(seed)
    districts = DISTRICTS[:5]
    centres = []
    for i in range(rng.randrange(1, 8)):
        size = rng.randrange(0, 12)
        centres.append(
            Centre(f"C{i}", rng.choice(districts), size, rng.randrange(size + 1), rng.randrange(3))
        )
    people = [
        candidate(
            f"p{i}",
            minute=rng.randrange(10),
            preferences=tuple(rng.sample(districts, 3)),
            wheelchair=rng.random() < 0.2,
            scribe=rng.random() < 0.2,
        )
        for i in range(rng.randrange(0, 120))
    ]
    seats, unseated = allocate(centres, people)
    assert_rules(centres, people, seats, unseated)
    # An ordinary candidate is left out only when every seat is taken.
    ordinary = {p.id for p in people if not (p.wheelchair or p.scribe)}
    if ordinary & {u.candidate_id for u in unseated}:
        assert len(seats) == 3 * sum(c.capacity for c in centres)

    shuffled_centres, shuffled_people = centres[:], people[:]
    rng.shuffle(shuffled_centres)
    rng.shuffle(shuffled_people)
    assert output_hash(allocate(shuffled_centres, shuffled_people)[0]) == output_hash(seats)


@pytest.mark.parametrize("seed", range(150))
def test_only_those_who_must_move_are_moved(seed):
    rng = random.Random(seed)
    districts = DISTRICTS[:4]
    centres = []
    for i in range(rng.randrange(2, 7)):
        size = rng.randrange(1, 10)
        centres.append(
            Centre(f"C{i}", rng.choice(districts), size, rng.randrange(size + 1), rng.randrange(3))
        )
    people = [
        candidate(
            f"p{i:03d}",
            minute=rng.randrange(10),
            preferences=tuple(rng.sample(districts, 3)),
            wheelchair=rng.random() < 0.15,
            scribe=rng.random() < 0.15,
        )
        for i in range(rng.randrange(1, 90))
    ]
    first = {s.candidate_id: s for s in allocate(centres, people)[0]}
    assert {s.candidate_id: s for s in allocate(centres, people, first)[0]} == first

    closed = rng.choice(centres).id
    left = [Centre(c.id, c.district, 0, 0, 0) if c.id == closed else c for c in centres]
    late = people + [candidate("late", minute=99)]
    seats, unseated = allocate(left, late, first)
    assert_rules(left, late, seats, unseated)
    second = {s.candidate_id: s for s in seats}
    for name, seat in first.items():
        if seat.centre_id != closed:
            assert second[name] == seat


def test_demo_centres_match_the_brief():
    centres = demo_centres(7)
    assert len(centres) == 450
    assert all(200 <= c.capacity <= 1200 for c in centres)
    assert 3 * sum(c.capacity for c in centres) == FULL_SEATS


def fee_settled(person):
    return Event(
        type="FeeSettled",
        occurred_at=OPENED,
        aggregate_id=person.id,
        payload={
            "applicant_id": person.id,
            "applied_at": person.applied_at.isoformat(),
            "district_preferences": list(person.preferences),
            "needs_wheelchair_access": person.wheelchair,
            "needs_scribe": person.scribe,
        },
        trace_id="t",
    )


async def deliver(sessions, event, handler=runs.record_candidate, consumer="test"):
    await handle_once(sessions, consumer, event, handler)


def run_requested(run_id):
    return Event(
        type="AllocationRequested",
        occurred_at=OPENED,
        aggregate_id=str(run_id),
        payload={"run_id": str(run_id)},
        trace_id="t",
    )


async def run_once(sessions, event=None):
    run_id = await runs.request_run(sessions)
    event = event or run_requested(run_id)
    await deliver(sessions, event, runs.execute_run, "run")
    async with sessions() as session:
        return await session.get(Run, run_id), event


async def prepare(sessions, count=400):
    centres = demo_centres(1, 30)
    await runs.save_centres(sessions, centres)
    people = demo_candidates(1, count)
    for person in people:
        await deliver(sessions, fee_settled(person))
    return people


@pytest.mark.integration
async def test_scenario_2_rerun_gives_the_same_seats_and_one_run_is_active(sessions):
    people = await prepare(sessions)
    await deliver(sessions, fee_settled(people[0]))  # the same fact in a second message
    first, request = await run_once(sessions)
    second, _ = await run_once(sessions)
    await deliver(sessions, request, runs.execute_run, "run")  # redelivered request

    assert (first.status, first.seated, first.unseated) == ("COMPLETE", 400, 0)
    assert (second.input_hash, second.output_hash) == (first.input_hash, first.output_hash)
    async with sessions() as session:
        assert await session.scalar(select(func.count()).select_from(Assignment)) == 800
        assert set((await runs.check_run(session, first.id)).values()) == {0}

    await runs.activate(sessions, first.id)
    await runs.activate(sessions, second.id)
    await runs.activate(sessions, second.id)
    async with sessions() as session:
        states = {r.id: r.status for r in await session.scalars(select(Run))}
        events = await session.scalar(
            select(func.count()).select_from(OutboxEvent).where(OutboxEvent.type == "AllocationActivated")
        )
    assert states == {first.id: "SUPERSEDED", second.id: "ACTIVE"}
    assert events == 2


@pytest.mark.integration
async def test_a_crashed_run_leaves_nothing_and_succeeds_when_repeated(sessions):
    await prepare(sessions, 50)
    run_id = await runs.request_run(sessions)
    event = run_requested(run_id)

    async def dies(session, event):
        await runs.execute_run(session, event)
        raise RuntimeError("worker killed before commit")

    with pytest.raises(RuntimeError):
        await deliver(sessions, event, dies, "run")
    async with sessions() as session:
        assert (await session.get(Run, run_id)).status == "REQUESTED"
        assert await session.scalar(select(func.count()).select_from(Assignment)) == 0
    await deliver(sessions, event, runs.execute_run, "run")
    async with sessions() as session:
        assert (await session.get(Run, run_id)).seated == 50


@pytest.mark.integration
async def test_a_run_that_leaves_someone_out_or_no_longer_fits_cannot_be_activated(sessions):
    await runs.save_centres(sessions, [Centre("A", D1, 10, 0, 0)])
    await deliver(sessions, fee_settled(candidate(str(uuid4()))))
    good, _ = await run_once(sessions)
    await runs.save_centres(sessions, [Centre("A", D1, 0, 0, 0)])
    with pytest.raises(runs.NotActivatable):
        await runs.activate(sessions, good.id)
    short, _ = await run_once(sessions)
    assert (short.status, short.unseated) == ("INCOMPLETE", 1)
    with pytest.raises(runs.NotActivatable):
        await runs.activate(sessions, short.id)
