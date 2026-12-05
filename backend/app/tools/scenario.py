"""Runs a scenario against the running system, injects its faults and checks the result.

docker compose run --rm --build scenario 1 --seed 42
"""

import argparse
import asyncio
import hashlib
import os
import random
import sys
import time
from datetime import timedelta
from uuid import UUID

import httpx
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.services.allocation.card_pdf import signature
from app.services.allocation.demo import demo_candidates
from app.services.allocation.runs import CHECKS
from app.shared.broker import Publisher
from app.shared.clock import SharedClock
from app.shared.districts import DISTRICTS
from app.shared.events import Event
from app.shared.storage import S3Storage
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


async def scenario_1(args: argparse.Namespace, report: Report) -> None:
    """The gateway times out, then sends the success callback twice, one of them an hour late."""
    rng = random.Random(args.seed)
    clock = SharedClock(Redis.from_url(os.environ["REDIS_URL"]))
    async with (
        httpx.AsyncClient(base_url=os.environ["GATEWAY_URL"], timeout=30) as api,
        httpx.AsyncClient(base_url=os.environ["PAYMENT_GATEWAY_URL"], timeout=30) as gateway,
    ):

        async def call(client, method, path, **kwargs):
            response = await client.request(method, path, **kwargs)
            response.raise_for_status()
            return response.json()

        application = await call(
            api,
            "POST",
            "/registration/applications",
            json={
                "name": f"Demo Candidate {rng.randrange(100000)}",
                "guardian_name": "Demo Guardian",
                "gender": rng.choice(["female", "male", "other"]),
                "mobile": f"90000{rng.randrange(100000):05d}",
                "email": "candidate@example.com",
                "address": "1 Demo Street",
                "pincode": "500001",
                "home_district": rng.choice(DISTRICTS),
                "qualification": "graduate",
                "declaration": True,
                "post_preferences": ["D01-OF", "D01-JA"],
                "date_of_birth": f"{rng.randrange(1985, 2006)}-{rng.randrange(1, 13):02d}-15",
                "district_preferences": rng.sample(DISTRICTS, 3),
            },
        )
        applicant = application["applicant_id"]
        base = f"/registration/applications/{applicant}"
        headers = {"x-applicant-token": application["token"]}

        print("fault: gateway charges but answers too late, and sends no callback yet")
        await call(gateway, "PUT", f"/faults/{applicant}", json={"response_delay": 5, "callbacks": 0})
        first = await call(api, "POST", f"{base}/payment", headers=headers)
        report.check("payment is pending after the timeout", first["status"], "PENDING")
        again = await call(api, "POST", f"{base}/payment", headers=headers)
        report.check("paying again reuses the order", again["order_id"], first["order_id"])

        order = f"/admin/orders/{first['order_id']}/callback"
        print("fault: first success callback")
        await call(gateway, "POST", order)
        print("fault: the same callback again, an hour later")
        try:
            await clock.set(await clock.now() + timedelta(hours=1))
            late = await call(gateway, "POST", order)
        finally:
            await clock.reset()
        report.check("late callback is accepted", late["delivered_status"], 200)

        state = await call(api, "GET", base, headers=headers)
        ledger = await call(gateway, "GET", f"/admin/references/{applicant}")
        report.check("application is confirmed", state["status"], "CONFIRMED")
        report.check("payment states", [p["status"] for p in state["payments"]], ["CAPTURED"])
        report.check("both callbacks recorded", sum(s["source"] == "callback" for s in state["signals"]), 2)
        report.check("FeeSettled events", state["fee_settled_events"], 1)
        report.check("invariant 1: charges at the gateway", ledger["charges"], 1)
        report.check("refunds", ledger["refunds"], 0)


async def scenario_2(args: argparse.Namespace, report: Report) -> None:
    """Seats are allocated: no centre overfilled, needs met, and a rerun gives the same result."""
    rng = random.Random(args.seed)
    database = create_async_engine(os.environ["ALLOCATION_DATABASE_URL"])
    people = demo_candidates(args.seed, args.bulk or args.applicants)
    ids = [UUID(p.id) for p in people]

    async def scalar(query: str, **values):
        async with database.connect() as connection:
            return await connection.scalar(text(query), values)

    async def present() -> int:
        return await scalar("SELECT count(*) FROM candidate WHERE applicant_id = ANY(:ids)", ids=ids)

    started = time.monotonic()
    if args.bulk:
        print(f"loading {len(people)} paid candidates straight into the allocation database")
        await bulk_load(database, people)
    else:
        print(f"fault: {len(people)} FeeSettled events, shuffled, one in ten sent twice")
        events = [fee_settled(p) for p in people]
        events += rng.sample(events, len(events) // 10)
        rng.shuffle(events)
        publisher = Publisher(os.environ["RABBITMQ_URL"])
        for event in events:
            await publisher.publish(event)
        await publisher.close()
    await wait_for(lambda: present(), lambda count: count == len(people), "candidates to arrive")
    print(f"  candidates ready after {time.monotonic() - started:.1f}s")

    async with httpx.AsyncClient(
        base_url=os.environ["GATEWAY_URL"] + "/allocation",
        headers={"x-staff-token": os.environ["STAFF_TOKEN"]},
        timeout=180,
    ) as api:

        async def call(method, path, **kwargs):
            response = await api.request(method, path, **kwargs)
            response.raise_for_status()
            return response.json()

        total = await scalar("SELECT count(*) FROM candidate")
        # 30 centres hold about 63,000 seats; the full 450 hold 9,45,000.
        count = min(450, max(30, total * 105 // 100 // 2100 + 1))
        await call("POST", "/centres/demo", json={"seed": args.seed, "count": count})

        async def run() -> dict:
            started = time.monotonic()
            run_id = (await call("POST", "/runs"))["run_id"]
            result = await wait_for(
                lambda: call("GET", f"/runs/{run_id}"), lambda r: r["status"] != "REQUESTED", "the run"
            )
            print(f"  run {run_id[:8]} {result['status']} in {time.monotonic() - started:.1f}s")
            return result

        first = await run()
        second = await run()
        report.check(
            "run completes with everyone seated", (first["status"], first["unseated"]), ("COMPLETE", 0)
        )
        report.check("seated equals paid candidates", first["seated"], total)
        report.check("rerun has the same input", second["input_hash"], first["input_hash"])
        report.check("rerun gives the same seats", second["output_hash"], first["output_hash"])
        await call("POST", f"/runs/{second['id']}/activate")

    active = "run_id = (SELECT id FROM allocation_run WHERE status = 'ACTIVE')"
    report.check(
        "invariant 3: one active run",
        await scalar("SELECT count(*) FROM allocation_run WHERE status = 'ACTIVE'"),
        1,
    )
    report.check(
        "invariant 3: candidates without exactly one seat",
        await scalar(
            f"SELECT count(*) FROM candidate c WHERE (SELECT count(*) FROM assignment WHERE {active} "
            "AND applicant_id = c.applicant_id) <> 1"
        )
        if total <= 100_000
        else total - await scalar(f"SELECT count(DISTINCT applicant_id) FROM assignment WHERE {active}"),
        0,
    )
    async with database.connect() as connection:
        for name, query in CHECKS.items():
            broken = await connection.scalar(text(query), {"run": second["id"]})
            report.check(f"invariant 2 and needs: {name}", broken, 0)
    print(f"  seated outside all three preferences: {second['outside_preference']} of {total}")
    await database.dispose()


async def bulk_load(database, people) -> None:
    columns = "applicant_id, applied_at, district_preferences, needs_wheelchair_access, needs_scribe"
    async with database.begin() as connection:
        raw = await connection.get_raw_connection()
        async with raw.driver_connection.cursor() as cursor:
            await cursor.execute("CREATE TEMP TABLE incoming (LIKE candidate) ON COMMIT DROP")
            async with cursor.copy(f"COPY incoming ({columns}) FROM STDIN") as copy:
                for p in people:
                    await copy.write_row((p.id, p.applied_at, list(p.preferences), p.wheelchair, p.scribe))
            await cursor.execute("INSERT INTO candidate SELECT * FROM incoming ON CONFLICT DO NOTHING")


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


async def scenario_4(args: argparse.Namespace, report: Report) -> None:
    """A worker is killed halfway through generating admit cards. No gaps and no duplicates."""
    rng = random.Random(args.seed)
    database = create_async_engine(os.environ["ALLOCATION_DATABASE_URL"])
    redis = Redis.from_url(os.environ["REDIS_URL"])
    storage = S3Storage(os.environ["STORAGE_URL"], "admit-cards")
    people = demo_candidates(args.seed, args.applicants if args.applicants_given else 1000)
    ids = [UUID(p.id) for p in people]

    async def rows(query: str, **values):
        async with database.connect() as connection:
            return (await connection.execute(text(query), values)).all()

    async def scalar(query: str, **values):
        return (await rows(query, **values))[0][0]

    publisher = Publisher(os.environ["RABBITMQ_URL"])
    for p in people:
        await publisher.publish(fee_settled(p))
    await publisher.close()
    await wait_for(
        lambda: scalar("SELECT count(*) FROM candidate WHERE applicant_id = ANY(:ids)", ids=ids),
        lambda count: count == len(people),
        "candidates to arrive",
    )
    total = await scalar("SELECT count(*) FROM candidate")
    if total > 50_000:
        raise SystemExit(
            f"RESULT: NOT RUN ({total} candidates are stored; cards for all of them would take hours. "
            "Reset with `docker compose down -v` first.)"
        )

    async with httpx.AsyncClient(
        base_url=os.environ["GATEWAY_URL"] + "/allocation",
        headers={"x-staff-token": os.environ["STAFF_TOKEN"]},
        timeout=180,
    ) as api:

        async def call(method, path, **kwargs):
            response = await api.request(method, path, **kwargs)
            response.raise_for_status()
            return response.json()

        await call("POST", "/centres/demo", json={"seed": args.seed, "count": 30})
        run_id = (await call("POST", "/runs"))["run_id"]
        await wait_for(
            lambda: call("GET", f"/runs/{run_id}"), lambda r: r["status"] != "REQUESTED", "the run"
        )
        crashes = rng.randrange(2, 4)
        print(f"fault: the next {crashes} workers to reach the middle of a batch are killed")
        await redis.set(f"fault:admitcard:{run_id}", crashes, ex=3600)
        await call("POST", f"/runs/{run_id}/activate")
        await call("POST", "/cards/generate")
        started = time.monotonic()
        done = await wait_for(
            lambda: call("GET", "/cards/progress"), lambda p: p["queued"] == 0, "all cards", 600
        )
        print(f"  {done['issued']} cards issued after {time.monotonic() - started:.1f}s")
        repeat = await call("POST", "/cards/generate")
        left = int(await redis.get(f"fault:admitcard:{run_id}"))
        report.check("workers actually killed", crashes - max(left, 0), crashes)
        report.check("asking again queues nothing", repeat["queued"], 0)
        report.check(
            "gaps: seated candidates without an issued card",
            await scalar(
                "SELECT count(*) FROM assignment a WHERE a.run_id = :run AND NOT EXISTS (SELECT 1 FROM "
                "admit_card c WHERE c.run_id = a.run_id AND c.applicant_id = a.applicant_id "
                "AND c.status = 'ISSUED')",
                run=run_id,
            ),
            0,
        )
        report.check(
            "duplicates: candidates with more than one live card",
            await scalar(
                "SELECT count(*) FROM (SELECT applicant_id FROM admit_card WHERE status <> 'REVOKED' "
                "GROUP BY applicant_id HAVING count(*) > 1) x"
            ),
            0,
        )
        report.check("cards issued equals candidates", done["issued"], total)

        sample = await rows(
            "SELECT id, sha256 FROM admit_card WHERE run_id = :run ORDER BY id LIMIT 25", run=run_id
        )
        intact = 0
        for card_id, digest in sample:
            pdf = await storage.get(f"{card_id}.pdf")
            intact += pdf is not None and hashlib.sha256(pdf).hexdigest() == digest
        report.check("sampled files exist and match", intact, len(sample))
        sig = signature(os.environ["CARD_SECRET"], str(sample[0][0]))
        check = await call("GET", "/cards/verify", params={"card": str(sample[0][0]), "sig": sig})
        report.check("QR check accepts a live card", check["valid"], True)
        old = await rows("SELECT id FROM admit_card WHERE status = 'REVOKED' LIMIT 1")
        if old:
            sig = signature(os.environ["CARD_SECRET"], str(old[0][0]))
            check = await call("GET", "/cards/verify", params={"card": str(old[0][0]), "sig": sig})
            report.check("invariant 8: QR check refuses a replaced card", check["valid"], False)
    await storage.close()
    await database.dispose()


SCENARIOS = {1: scenario_1, 2: scenario_2, 4: scenario_4}


def main() -> None:
    parser = argparse.ArgumentParser(description="ParikshaHub scenario runner")
    parser.add_argument("scenario", type=int, choices=sorted(SCENARIOS))
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--applicants", type=int, help="scenarios 2 and 4: sent as events")
    parser.add_argument("--bulk", type=int, help="scenario 2: load this many straight into the database")
    args = parser.parse_args()
    args.applicants_given = args.applicants is not None
    args.applicants = args.applicants or 3000
    report = Report()
    print(f"scenario {args.scenario}, seed {args.seed}: {SCENARIOS[args.scenario].__doc__}")
    asyncio.run(SCENARIOS[args.scenario](args, report))
    print("RESULT: FAILED" if report.failed else "RESULT: PASSED")
    sys.exit(1 if report.failed else 0)


if __name__ == "__main__":
    main()
