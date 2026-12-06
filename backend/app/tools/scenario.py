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
from collections import Counter
from dataclasses import replace
from datetime import timedelta
from uuid import UUID, uuid4

import httpx
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.services.allocation.card_pdf import signature
from app.services.allocation.demo import demo_candidates
from app.services.allocation.runs import CHECKS
from app.services.exam.marking import mark
from app.services.exam.sheet_image import QUESTIONS
from app.shared.broker import Publisher
from app.shared.clock import SharedClock
from app.shared.districts import DISTRICTS
from app.shared.storage import S3Storage
from app.simulators.scan_hub.sheets import draw, random_answers
from app.tools.result_day import scenario_11, scenario_12, scenario_13, scenario_16
from app.tools.runner import INDEPENDENT_NORMALISATION, Report, fee_settled, sha, wait_for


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
            headers={"x-staff-token": os.environ["STAFF_TOKEN"]},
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


async def put_on_roll(database, publisher_url: str, people) -> None:
    """Announces paid candidates and waits until the exam service knows them: it takes no other sheets."""
    publisher = Publisher(publisher_url)
    for p in people:
        await publisher.publish(fee_settled(p))
    await publisher.close()
    ids = [UUID(p.id) for p in people]

    async def known() -> int:
        async with database.connect() as connection:
            return await connection.scalar(
                text("SELECT count(*) FROM exam_candidate WHERE applicant_id = ANY(:ids)"), {"ids": ids}
            )

    await wait_for(known, lambda count: count == len(people), "the roll")


async def scenario_3(args: argparse.Namespace, report: Report) -> None:
    """A centre cancels before the exam: only its candidates move, get new cards and are told once."""
    database = create_async_engine(os.environ["ALLOCATION_DATABASE_URL"])
    notify = create_async_engine(os.environ["NOTIFY_DATABASE_URL"])
    clock = SharedClock(Redis.from_url(os.environ["REDIS_URL"]))
    people = [
        replace(p, id=str(uuid4()))
        for p in demo_candidates(args.seed, args.applicants if args.applicants_given else 900)
    ]
    ids = [UUID(p.id) for p in people]

    async def rows(query: str, **values):
        async with database.connect() as connection:
            return (await connection.execute(text(query), values)).all()

    publisher = Publisher(os.environ["RABBITMQ_URL"])
    for p in people:
        event = fee_settled(p)
        event.payload["mobile"] = "9000000000"
        await publisher.publish(event)
    await publisher.close()
    await wait_for(
        lambda: rows("SELECT count(*) FROM candidate WHERE applicant_id = ANY(:ids)", ids=ids),
        lambda found: found[0][0] == len(people),
        "candidates to arrive",
    )
    total = (await rows("SELECT count(*) FROM candidate"))[0][0]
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

        async def allocate_and_activate() -> None:
            run_id = (await call("POST", "/runs"))["run_id"]
            run = await wait_for(
                lambda: call("GET", f"/runs/{run_id}"), lambda r: r["status"] != "REQUESTED", "the run"
            )
            report.check("everyone is seated", run["status"], "COMPLETE")
            await call("POST", f"/runs/{run_id}/activate")

        async def release() -> None:
            await call("POST", "/cards/generate")
            await wait_for(lambda: call("GET", "/cards/progress"), lambda p: p["queued"] == 0, "cards", 900)

        async def seating() -> dict:
            found = await rows(
                "SELECT a.applicant_id, a.centre_id, a.shift, a.seat_no FROM assignment a "
                "JOIN allocation_run r ON r.id = a.run_id WHERE r.status = 'ACTIVE'"
            )
            return {row[0]: tuple(row[1:]) for row in found}

        async def live() -> dict:
            found = await rows("SELECT applicant_id, id, version FROM admit_card WHERE status = 'ISSUED'")
            return {row[0]: (row[1], row[2]) for row in found}

        await call("POST", "/centres/demo", json={"seed": args.seed, "count": 30})
        await allocate_and_activate()
        await release()
        before, old = await seating(), await live()
        centre, occupants = Counter(seat[0] for seat in before.values()).most_common(1)[0]
        there = {a for a, seat in before.items() if seat[0] == centre}
        print(f"fault: centre {centre} with {occupants} candidates cancels")
        await call("POST", f"/centres/{centre}/close")
        try:
            await allocate_and_activate()
            after = await seating()
            report.check(
                "only those who must move are moved",
                {a for a in before if after[a] != before[a]} == there,
                True,
            )
            report.check(
                "nobody is left at the cancelled centre", sum(s[0] == centre for s in after.values()), 0
            )
            await release()
            new = await live()
            report.check(
                "cards of everyone else are untouched",
                sum(new[a] != old[a] for a in old if a not in there),
                0,
            )
            report.check(
                "moved candidates hold a new version",
                sum(new[a][1] == old[a][1] + 1 for a in there),
                len(there),
            )
            sample = next(iter(there))
            sig = signature(os.environ["CARD_SECRET"], str(old[sample][0]))
            check = await call("GET", "/cards/verify", params={"card": str(old[sample][0]), "sig": sig})
            report.check("invariant 8: QR check refuses the old card", check["valid"], False)
            await release()  # pressed again: nothing more happens

            async def notices() -> tuple[int, int]:
                async with notify.connect() as connection:
                    found = (
                        await connection.execute(
                            text(
                                "SELECT count(*) FILTER (WHERE ok), count(*) FILTER (WHERE failed = 2) FROM ("
                                "SELECT bool_or(status = 'DELIVERED') AS ok, "
                                "count(*) FILTER (WHERE status = 'UNCONFIRMED') AS failed FROM notification "
                                "WHERE kind = 'card' AND channel IN ('whatsapp', 'sms') AND "
                                "(applicant_id, revision) IN (SELECT * FROM unnest("
                                "CAST(:ids AS uuid[]), CAST(:versions AS int[]))) "
                                "GROUP BY applicant_id) x"
                            ),
                            {"ids": list(there), "versions": [old[a][1] for a in there]},
                        )
                    ).one()
                return found[0], found[1]

            deadline = time.monotonic() + 300
            try:
                while sum(await notices()) < len(there) and time.monotonic() < deadline:
                    await clock.set(await clock.now() + timedelta(seconds=40))
                    await asyncio.sleep(3)
            finally:
                await clock.reset()
            reached, unreachable = await notices()
            print(f"  {reached} told; {unreachable} lost on both channels")
            report.check("each moved candidate is told once or listed", reached + unreachable, len(there))
            async with httpx.AsyncClient(base_url=os.environ["MESSAGING_URL"]) as vendor:
                ledger = (await vendor.get("/ledger")).json()
            report.check("invariant 9: messages sent twice on one channel", ledger["sent_more_than_once"], 0)
        finally:
            await call("POST", "/centres/demo", json={"seed": args.seed, "count": 30})
    await notify.dispose()
    await database.dispose()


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
        # Unchanged seats keep their cards, so earlier runs' cards are withdrawn to make a full set.
        async with database.begin() as connection:
            await connection.execute(
                text("UPDATE admit_card SET status = 'REVOKED' WHERE status IN ('QUEUED', 'ISSUED')")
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


async def scenario_5(args: argparse.Namespace, report: Report) -> None:
    """One card is reissued while the bulk run is still going. It is made first, and nothing else changes."""
    database = create_async_engine(os.environ["ALLOCATION_DATABASE_URL"])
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
        raise SystemExit(f"RESULT: NOT RUN ({total} candidates are stored; run `docker compose down -v`.)")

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
        async with database.begin() as connection:
            await connection.execute(
                text("UPDATE admit_card SET status = 'REVOKED' WHERE status IN ('QUEUED', 'ISSUED')")
            )
        await call("POST", f"/runs/{run_id}/activate")
        await call("POST", "/cards/generate")
        person = (
            await rows(
                "SELECT applicant_id FROM admit_card WHERE status = 'QUEUED' ORDER BY batch DESC LIMIT 1"
            )
        )[0][0]
        print("  the bulk run has started; reissuing the card of someone in its last batch")
        started = time.monotonic()
        answer = await call("POST", f"/cards/{person}/regenerate")
        await wait_for(
            lambda: rows(
                "SELECT status FROM admit_card WHERE id = :id", id=answer["card_id"]
            ),
            lambda r: r[0][0] == "ISSUED",
            "the reissued card",
            120,
        )
        waited = time.monotonic() - started
        progress = await call("GET", "/cards/progress")
        print(f"  reissued card ready after {waited:.1f}s; bulk cards still waiting: {progress['queued']}")
        report.check("new card is version 2 or later", answer["version"] >= 2, True)
        report.check("the bulk run was still going when it was ready", progress["queued"] > 0, True)
        await wait_for(
            lambda: call("GET", "/cards/progress"),
            lambda p: p["queued"] == 0,
            "the rest of the bulk run",
            900,
        )
        report.check(
            "everyone has exactly one live card",
            await scalar(
                "SELECT count(*) FROM (SELECT applicant_id FROM admit_card WHERE status <> 'REVOKED' "
                "GROUP BY applicant_id HAVING count(*) = 1) x"
            ),
            total,
        )
        report.check(
            "only one card was made on the urgent path",
            await scalar("SELECT count(*) FROM admit_card WHERE batch = -1"),
            1,
        )
        report.check(
            "the reissued card is one version after the card it replaced",
            answer["version"],
            await scalar(
                "SELECT max(version) FROM admit_card WHERE applicant_id = :p AND status = 'REVOKED'", p=person
            )
            + 1,
        )
    await database.dispose()


async def scenario_7(args: argparse.Namespace, report: Report) -> None:
    """A hub's uploads break off, arrive damaged and are repeated. No sheet lost or taken twice."""
    rng = random.Random(args.seed)
    database = create_async_engine(os.environ["EXAM_DATABASE_URL"])
    run = f"{args.seed}-{uuid4().hex[:8]}"
    batch = f"scenario-{run}"
    count = args.applicants if args.applicants_given else 300
    truth = {f"S{run}-{i:05d}": random_answers(rng) for i in range(count)}
    files = {barcode: draw(barcode, answers) for barcode, answers in truth.items()}
    torn = rng.sample(sorted(files), 3)  # scanned badly: declared and sent complete, but unreadable
    good_scans = {barcode: files[barcode] for barcode in torn}
    for barcode in torn:
        files[barcode] = files[barcode][: len(files[barcode]) // 2]
    people = [replace(p, id=str(uuid4())) for p in demo_candidates(args.seed, count)]
    await put_on_roll(database, os.environ["RABBITMQ_URL"], people)
    manifest = {
        "batch_id": batch,
        "hub_id": "hub-sim",
        "sheets": [
            {"barcode": b, "applicant_id": p.id, "shift": rng.randrange(1, 4), "sha256": sha(c)}
            for (b, c), p in zip(files.items(), people, strict=True)
        ],
    }

    async with httpx.AsyncClient(
        base_url=os.environ["GATEWAY_URL"] + "/exam",
        headers={"x-staff-token": os.environ["STAFF_TOKEN"]},
        timeout=60,
    ) as api:

        async def send(barcode: str, content: bytes, declared: str | None = None) -> int:
            headers = {"x-sha256": declared or sha(content)}
            return (await api.post(f"/sheets/{barcode}/image", content=content, headers=headers)).status_code

        async def state() -> dict:
            response = await api.get(f"/batches/{batch}")
            response.raise_for_status()
            return response.json()

        for _ in range(2):
            (await api.post("/batches", json=manifest)).raise_for_status()
        order = rng.sample(sorted(files), len(files))
        first_try = order[: len(order) * 6 // 10]
        damaged = set(rng.sample(first_try, len(first_try) // 10))
        print(
            f"fault: connection drops after {len(first_try)} of {count} files; "
            f"{len(damaged)} arrive cut short"
        )
        answers = []
        for barcode in first_try:
            content = files[barcode]
            if barcode in damaged:
                answers.append(await send(barcode, content[:100], sha(content)))
            else:
                await send(barcode, content)
        report.check("every damaged file is refused", set(answers), {422})
        missing = (await state())["missing"]
        report.check("hub is told what is missing", len(missing), count - len(first_try) + len(damaged))
        print(
            "fault: the hub resumes, sending the missing files and half of the others again, several at once"
        )
        resend = missing + rng.sample(first_try, len(first_try) // 2) + missing[: len(missing) // 3]
        rng.shuffle(resend)
        for start in range(0, len(resend), 8):
            await asyncio.gather(*(send(b, files[b]) for b in resend[start : start + 8]))

        settled = await wait_for(state, lambda s: not s["counts"].get("UPLOADED"), "sheets to be read", 300)
        report.check("unreadable scans are asked for again", settled["rescan"], sorted(torn))
        for barcode in torn:
            await send(barcode, good_scans[barcode])
        victim = next(b for b in order if b not in torn)
        print("fault: a different image arrives for a sheet already received")
        report.check("conflicting image is refused", await send(victim, draw(victim, "A" * QUESTIONS)), 409)
        final = await wait_for(state, lambda s: s["counts"].get("READ") == count, "all sheets read", 300)
        report.check("nothing missing, unreadable or waiting", final["counts"], {"READ": count})

    async with database.connect() as connection:
        stored = dict(
            (
                await connection.execute(
                    text("SELECT barcode, answers FROM sheet WHERE batch_id = :b"), {"b": batch}
                )
            ).all()
        )
        taken = await connection.scalar(
            text(
                "SELECT count(*) FROM (SELECT a.barcode FROM upload_attempt a "
                "JOIN sheet s ON s.barcode = a.barcode "
                "WHERE s.batch_id = :b AND a.outcome = 'stored' GROUP BY a.barcode HAVING count(*) > 1) x"
            ),
            {"b": batch},
        )
    report.check("invariant 4: sheets stored", len(stored), count)
    report.check(
        "invariant 4: sheets whose answers differ from the paper",
        sum(stored[b] != truth[b] for b in truth),
        0,
    )
    report.check("sheets accepted twice (only rescans may be)", taken, len(torn))
    await database.dispose()


async def scenario_10(args: argparse.Namespace, report: Report) -> None:
    """The revised key changes 3 answers and drops 1 question; a scoring worker is also killed."""
    rng = random.Random(args.seed)
    database = create_async_engine(os.environ["EXAM_DATABASE_URL"])
    redis = Redis.from_url(os.environ["REDIS_URL"])
    clock = SharedClock(redis)
    run = f"{args.seed}-{uuid4().hex[:8]}"
    count = args.applicants if args.applicants_given else 1200
    # Fresh IDs, so the scenario can be run again on the same database.
    people = [replace(p, id=str(uuid4())) for p in demo_candidates(args.seed, count)]
    token = f"token-{run}"
    publisher = Publisher(os.environ["RABBITMQ_URL"])
    for p in people:
        event = fee_settled(p)
        event.payload.update(
            token_hash=sha(token.encode()), mobile="9000000000", post_preferences=["D01-OF", "D01-JA"]
        )
        await publisher.publish(event)
    await publisher.close()

    async def scalar(query: str, **values):
        async with database.connect() as connection:
            return await connection.scalar(text(query), values)

    truth = {f"S{run}-{i:05d}": random_answers(rng) for i in range(count)}
    files = {barcode: draw(barcode, answers) for barcode, answers in truth.items()}
    owners = dict(zip(truth, people, strict=True))

    async with httpx.AsyncClient(
        base_url=os.environ["GATEWAY_URL"], headers={"x-staff-token": os.environ["STAFF_TOKEN"]}, timeout=120
    ) as api:

        async def call(method, path, **kwargs):
            response = await api.request(method, path, **kwargs)
            response.raise_for_status()
            return response.json()

        await wait_for(
            lambda: scalar(
                "SELECT count(*) FROM exam_candidate WHERE token_hash = :t", t=sha(token.encode())
            ),
            lambda n: n == count,
            "candidate details",
        )
        print(f"uploading {count} answer sheets")
        order = sorted(files)
        for start in range(0, count, 500):
            part = order[start : start + 500]
            await call(
                "POST",
                "/exam/batches",
                json={
                    "batch_id": f"s10-{run}-{start}",
                    "hub_id": "hub-sim",
                    "sheets": [
                        {
                            "barcode": b,
                            "applicant_id": owners[b].id,
                            "shift": rng.randrange(1, 4),
                            "sha256": sha(files[b]),
                        }
                        for b in part
                    ],
                },
            )

        async def upload(barcode: str) -> None:
            for attempt in range(1, 6):  # a hub sends again; the service takes a repeat once
                try:
                    await call(
                        "POST",
                        f"/exam/sheets/{barcode}/image",
                        content=files[barcode],
                        headers={"x-sha256": sha(files[barcode])},
                    )
                    return
                except httpx.HTTPError:
                    if attempt == 5:
                        raise
                    await asyncio.sleep(attempt)

        for start in range(0, count, 16):
            await asyncio.gather(*map(upload, order[start : start + 16]))
        overview = lambda: call("GET", "/exam/overview")  # noqa: E731
        await wait_for(
            overview, lambda o: set(o["sheets"]) <= {"READ", "WITHDRAWN"}, "every sheet to be read", 600
        )
        total = await scalar("SELECT count(*) FROM sheet WHERE status = 'READ'")

        async def score(answers: list[str], reason: str, crash: bool) -> tuple[int, int]:
            expected = 1 + len((await overview())["keys"])
            if crash:
                await redis.set(f"fault:scoring:{expected}", 2, ex=3600)
            version = (await call("POST", "/exam/keys", json={"answers": answers, "reason": reason}))[
                "version"
            ]
            started = time.monotonic()
            done = await wait_for(
                overview,
                lambda o: any(r["key_version"] == version for r in o["revisions"]),
                "the merit list",
                900,
            )
            print(f"  key {version}: merit list after {time.monotonic() - started:.1f}s")
            return version, next(r["number"] for r in done["revisions"] if r["key_version"] == version)

        provisional = [rng.choice("ABCD") for _ in range(QUESTIONS)]
        first_key, first = await score(provisional, "provisional key", crash=False)
        now = await clock.now()
        await call("POST", f"/exam/revisions/{first}/publish", json={"release_at": now.isoformat()})
        someone = order[0]
        path = f"/results/results/{owners[someone].id}"
        mine = {"x-applicant-token": token}

        async def result():
            response = await api.get(path, headers=mine)
            return response.json() if response.status_code == 200 else {}

        await wait_for(result, lambda r: r.get("revision") == first, "the provisional result", 300)

        revised = list(provisional)
        changed = sorted(rng.sample(range(QUESTIONS), 4))
        for q in changed[:3]:
            revised[q] = rng.choice([c for c in "ABCD" if c != provisional[q]])
        revised[changed[3]] = "X"
        print(
            f"fault: scoring workers are killed while rescoring; questions {[q + 1 for q in changed]} change"
        )
        key, second = await score(revised, "3 answers corrected, 1 question dropped", crash=True)
        report.check(
            "planned worker kills still waiting", max(int(await redis.get(f"fault:scoring:{key}") or 0), 0), 0
        )
        report.check(
            "invariant 4: every sheet scored exactly once with the new key",
            await scalar("SELECT count(*) FROM score WHERE key_version = :k", k=key),
            total,
        )
        async with database.connect() as connection:
            scores = (
                await connection.execute(
                    text("SELECT barcode, quarters FROM score WHERE key_version = :k AND barcode = ANY(:b)"),
                    {"k": key, "b": order},
                )
            ).all()
        report.check(
            "marks that differ from an independent count",
            sum(q != mark(truth[b], revised).quarters for b, q in scores),
            0,
        )
        report.check(
            "normalised marks that differ from SQL's own calculation",
            await scalar(INDEPENDENT_NORMALISATION, revision=second),
            0,
        )

        release = await clock.now() + timedelta(hours=1)
        await call("POST", f"/exam/revisions/{second}/publish", json={"release_at": release.isoformat()})
        results = create_async_engine(os.environ["RESULTS_DATABASE_URL"])

        async def arrived():
            async with results.connect() as connection:
                return await connection.scalar(
                    text("SELECT received = total FROM publication WHERE revision = :r"), {"r": second}
                )

        await wait_for(arrived, bool, "the revised rows", 300)
        report.check(
            "invariant 6: nothing new visible before the minute", (await result())["revision"], first
        )
        print("moving the test clock past the release time")
        try:
            await clock.set(release + timedelta(seconds=5))
            seen = await wait_for(result, lambda r: r.get("revision") == second, "the revised result", 120)
            report.check(
                "invariant 7: a numbered revision with its reason",
                seen["reason"],
                "3 answers corrected, 1 question dropped",
            )
            report.check(
                "candidate sees why: changed questions",
                [c["question"] for c in seen["result"]["changes"]],
                [q + 1 for q in changed],
            )
            report.check(
                "earlier revision still listed", [r["revision"] for r in seen["earlier_revisions"]][0], first
            )
            stranger = await api.get(path, headers={"x-applicant-token": "guess"})
            report.check("invariant 10: someone else's token sees nothing", stranger.status_code, 404)

            notify = create_async_engine(os.environ["NOTIFY_DATABASE_URL"])
            ids = [UUID(p.id) for p in people]

            async def outcomes() -> tuple[int, int]:
                """Candidates reached, and candidates both channels failed (listed for follow-up)."""
                async with notify.connect() as connection:
                    row = (
                        await connection.execute(
                            text(
                                "SELECT count(*) FILTER (WHERE ok), count(*) FILTER (WHERE failed = 2) FROM ("
                                "SELECT bool_or(status = 'DELIVERED') AS ok, "
                                "count(*) FILTER (WHERE status = 'UNCONFIRMED') AS failed FROM notification "
                                "WHERE kind = 'result' AND channel IN ('whatsapp', 'sms') "
                                "AND revision = :r AND applicant_id = ANY(:ids) "
                                "GROUP BY applicant_id) x"
                            ),
                            {"r": second, "ids": ids},
                        )
                    ).one()
                return row[0], row[1]

            # Move time on so overdue receipts are checked and the other channel is tried.
            deadline = time.monotonic() + 300
            while sum(await outcomes()) < count and time.monotonic() < deadline:
                await clock.set(await clock.now() + timedelta(seconds=40))
                await asyncio.sleep(3)
            reached, unreachable = await outcomes()
            print(f"  {reached} reached; {unreachable} lost on both channels")
            report.check(
                "invariant 9: every candidate reached or listed as unreachable", reached + unreachable, count
            )
            async with httpx.AsyncClient(base_url=os.environ["MESSAGING_URL"]) as vendor:
                ledger = (await vendor.get("/ledger")).json()
            report.check("invariant 9: messages sent twice on one channel", ledger["sent_more_than_once"], 0)
            await notify.dispose()
        finally:
            await clock.reset()
        await results.dispose()
    await database.dispose()


SCENARIOS = {
    1: scenario_1,
    2: scenario_2,
    3: scenario_3,
    4: scenario_4,
    5: scenario_5,
    7: scenario_7,
    10: scenario_10,
    11: scenario_11,
    12: scenario_12,
    13: scenario_13,
    16: scenario_16,
}


def main() -> None:
    parser = argparse.ArgumentParser(description="ParikshaHub scenario runner")
    parser.add_argument("scenario", type=int, choices=sorted(SCENARIOS))
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--applicants", type=int, help="number of candidates or sheets")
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
