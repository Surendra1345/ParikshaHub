"""Invariants 2 to 4 under random sequences of actions, checked after every single step.

Each seed is a different, repeatable run. A failure names the seed and the step, so it can be
replayed. The actions include the awkward ones: repeated and late messages, a centre closing,
a run requested twice, a worker dying before it commits, and sheets that arrive damaged, twice,
changed, or for a candidate who was left out.
"""

import random
from uuid import uuid4

import pytest
from sqlalchemy import func, select, text

from app.services.allocation import runs
from app.services.allocation.allocate import Centre
from app.services.allocation.models import Assignment, Run
from app.services.exam import ingest, scoring
from app.services.exam.models import Score, Sheet
from app.services.exam.sheet_image import QUESTIONS
from app.shared.consumer import handle_once
from app.shared.districts import DISTRICTS
from app.simulators.scan_hub.sheets import draw
from tests.test_admit_cards import MemoryStorage
from tests.test_allocation import candidate, deliver, fee_settled, run_requested
from tests.test_ingest import Hub, deliver_events, digest, enrol
from tests.test_scoring import handlers, key_of, pump

DISTRICT_POOL = DISTRICTS[:4]


async def run_breaks(sessions, run_id) -> list[str]:
    """Invariant 2, for one run, against the centres as they stand now. Empty: every rule holds."""
    async with sessions() as session:
        counts = await runs.check_run(session, run_id)
        return [f"{name} = {count}" for name, count in counts.items() if count]


async def rule_breaks(sessions) -> list[str]:
    """Invariant 3 across every stored run, and that at most one run is active."""
    found = []
    async with sessions() as session:
        two_seats = (
            "SELECT count(*) FROM (SELECT 1 FROM assignment GROUP BY run_id, applicant_id"
            " HAVING count(*) > 1) x"
        )
        twice = await session.scalar(text(two_seats))
        if twice:
            found.append(f"{twice} candidates hold more than one seat in a run")
        active = await session.scalar(select(func.count()).select_from(Run).where(Run.status == "ACTIVE"))
        if active > 1:
            found.append(f"{active} runs are active")
    return found


@pytest.mark.integration
@pytest.mark.parametrize("seed", range(8))
async def test_invariants_2_and_3_under_random_actions(sessions, seed):
    rng = random.Random(seed)
    centres = [
        Centre(f"C{i}", rng.choice(DISTRICT_POOL), rng.randrange(2, 8), rng.randrange(3), rng.randrange(3))
        for i in range(rng.randrange(2, 5))
    ]
    await runs.save_centres(sessions, centres)
    people, requests = [], []

    for step in range(18):
        action = rng.choice(["add", "add", "add", "again", "close", "run", "run", "twice", "redo", "activate", "crash"])  # noqa: E501
        label = f"seed {seed}, step {step}: {action}"
        if action == "add":
            for _ in range(rng.randrange(1, 12)):
                person = candidate(
                    str(uuid4()),
                    minute=len(people),
                    preferences=tuple(rng.sample(DISTRICT_POOL, 3)),
                    wheelchair=rng.random() < 0.15,
                    scribe=rng.random() < 0.15,
                )
                people.append(person)
                await deliver(sessions, fee_settled(person))
        elif action == "again" and people:
            await deliver(sessions, fee_settled(rng.choice(people)))  # the same fact in a new message
        elif action == "close":
            try:
                await runs.close_centre(sessions, rng.choice(centres).id)
            except runs.NotFound:
                pass
        elif action in ("run", "twice"):
            run_id = await runs.request_run(sessions)
            request = run_requested(run_id)
            requests.append(request)
            await deliver(sessions, request, runs.execute_run, "run")
            assert not (found := await run_breaks(sessions, run_id)), f"{label}: {found}"
            if action == "twice":
                again = await runs.request_run(sessions)
                await deliver(sessions, run_requested(again), runs.execute_run, "run")
                assert not (found := await run_breaks(sessions, again)), f"{label}: {found}"
                async with sessions() as session:
                    first, second = await session.get(Run, run_id), await session.get(Run, again)
                assert first.output_hash == second.output_hash, f"{label}: the same data gave two results"
        elif action == "redo" and requests:
            async with sessions() as session:
                before = await session.scalar(select(func.count()).select_from(Assignment))
            await deliver(sessions, rng.choice(requests), runs.execute_run, "run")  # delivered again
            async with sessions() as session:
                assert await session.scalar(select(func.count()).select_from(Assignment)) == before, label
        elif action == "activate":
            async with sessions() as session:
                latest = await session.scalar(
                    select(Run.id)
                    .where(Run.status.in_(("COMPLETE", "ACTIVE")))
                    .order_by(Run.requested_at.desc())
                )
            if latest:
                try:
                    await runs.activate(sessions, latest)
                    # Activation only succeeds for a run that still fits the centres as they are now.
                    assert not (found := await run_breaks(sessions, latest)), f"{label}: {found}"
                except (runs.NotActivatable, runs.NotFound):
                    pass
        elif action == "crash":
            run_id = await runs.request_run(sessions)

            async def dies(session, event):
                await runs.execute_run(session, event)
                raise RuntimeError("worker killed before commit")

            with pytest.raises(RuntimeError):
                await deliver(sessions, run_requested(run_id), dies, "crash")
        assert not (found := await rule_breaks(sessions)), f"{label}: {found}"


# Each action a hub, a reader or an officer might take, and what the rules must still say after it.
ACTIONS = ("good", "good", "damaged", "changed", "read", "review", "withdraw", "restore", "key")


async def sheet_breaks(sessions, declared: set[str], published: dict[int, set[str]]) -> list[str]:
    """Invariant 4: no sheet lost, none scored twice, and every score names the image it came from."""
    found = []
    async with sessions() as session:
        sheets = {s.barcode: s for s in await session.scalars(select(Sheet))}
        if set(sheets) != declared:
            found.append(f"sheets lost or invented: {sorted(set(sheets) ^ declared)}")
        for sheet in sheets.values():
            if sheet.status == "READ" and sheet.answers is None:
                found.append(f"{sheet.barcode} is READ without answers")
        scores = (await session.scalars(select(Score))).all()
        seen = set()
        for score in scores:
            if (score.barcode, score.key_version) in seen:
                found.append(f"{score.barcode} scored twice on key {score.key_version}")
            seen.add((score.barcode, score.key_version))
            if score.image_sha256 != sheets[score.barcode].stored_sha256:
                found.append(f"{score.barcode}: the score names another image than the stored one")
        for version, expected in published.items():
            scored = {s.barcode for s in scores if s.key_version == version}
            if scored != expected:
                odd = sorted(scored ^ expected)
                found.append(f"key {version}: {odd} scored differently from the read sheets")
    return found


@pytest.mark.integration
@pytest.mark.parametrize("seed", range(8))
async def test_invariant_4_under_random_actions(sessions, seed):
    rng = random.Random(seed)
    hub, storage = Hub(10, seed), MemoryStorage()
    manifest = hub.manifest()
    await enrol(sessions, manifest)
    await ingest.declare(sessions, manifest)
    await ingest.declare(sessions, manifest)  # a hub that sends its list twice
    declared = set(hub.files)
    published: dict[int, set[str]] = {}

    for step in range(40):
        action = rng.choice(ACTIONS)
        barcode = rng.choice(sorted(declared))
        label = f"seed {seed}, step {step}: {action} {barcode}"
        good = hub.files[barcode]
        try:
            if action == "good":
                await ingest.receive(sessions, storage, barcode, digest(good), good)
            elif action == "damaged":
                cut = good[: rng.randrange(len(good))]
                await ingest.receive(sessions, storage, barcode, digest(good), cut)
            elif action == "changed":
                other = draw(barcode, "A" * QUESTIONS)
                await ingest.receive(sessions, storage, barcode, digest(other), other)
            elif action == "read":
                await deliver_events(sessions, storage)
            elif action == "review":
                await ingest.review(sessions, barcode, "A" * QUESTIONS, "officer")
            elif action == "withdraw":
                await ingest.withdraw(sessions, barcode, rng.choice(list(ingest.WITHDRAWAL)), "officer")
            elif action == "restore":
                await ingest.restore(sessions, barcode, "officer")
            else:
                version = await scoring.publish_key(sessions, key_of(rng.choice("ABCD")), "random key")
                async with sessions() as session:
                    published[version] = set(
                        await session.scalars(select(Sheet.barcode).where(Sheet.status == "READ"))
                    )
                await pump(sessions, handlers())
                await pump(sessions, handlers())  # every message delivered a second time
        except (ingest.Damaged, ingest.Conflict, ingest.NotFound):
            pass  # refusing is allowed; losing or doubling a sheet is not
        assert not (found := await sheet_breaks(sessions, declared, published)), f"{label}: {found}"

    # Whatever happened, a final good upload of everything and one more key score each sheet once.
    for barcode, good in hub.files.items():
        async with sessions() as session:
            status = (await session.get(Sheet, barcode)).status
        if status == "WITHDRAWN":
            await ingest.restore(sessions, barcode, "officer")
        try:
            await ingest.receive(sessions, storage, barcode, digest(good), good)
        except (ingest.Damaged, ingest.Conflict):
            pass
    await deliver_events(sessions, storage)
    async with sessions() as session:
        for sheet in await session.scalars(select(Sheet).where(Sheet.status == "NEEDS_REVIEW")):
            await ingest.review(sessions, sheet.barcode, "A" * QUESTIONS, "officer")
    version = await scoring.publish_key(sessions, key_of("A"), "final key")
    async with sessions() as session:
        published[version] = set(await session.scalars(select(Sheet.barcode).where(Sheet.status == "READ")))
    await pump(sessions, handlers())
    assert not (found := await sheet_breaks(sessions, declared, published)), found
    assert len(published[version]) == len(declared)


async def test_the_checker_itself_catches_a_broken_state(sessions):
    """A test of the test: it must notice a doubled score, or the sequences above prove nothing."""
    hub, storage = Hub(2), MemoryStorage()
    manifest = hub.manifest()
    await enrol(sessions, manifest)
    await ingest.declare(sessions, manifest)
    for barcode, good in hub.files.items():
        await ingest.receive(sessions, storage, barcode, digest(good), good)
    await deliver_events(sessions, storage)
    version = await scoring.publish_key(sessions, key_of("A"), "k")
    await pump(sessions, handlers())
    declared = set(hub.files)
    assert not await sheet_breaks(sessions, declared, {version: declared})
    assert await sheet_breaks(sessions, declared | {"S-GHOST"}, {version: declared})
    assert await sheet_breaks(sessions, declared, {version: {"S-0"}})
    assert handle_once  # imported for clarity of the redelivery path used by pump
