"""Scenarios about scoring failures, result day and notices: 11, 12, 13 and 16."""

import asyncio
import json
import os
import random
import time
from dataclasses import replace
from datetime import date, timedelta
from uuid import UUID, uuid4

import aio_pika
import httpx
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.services.allocation.demo import demo_candidates
from app.services.exam.marking import mark
from app.services.exam.sheet_image import QUESTIONS
from app.shared.broker import SHEET_INGEST, Publisher
from app.shared.clock import SharedClock
from app.shared.departments import NAMES
from app.shared.events import Event
from app.shared.lookup import lookup_hash
from app.shared.trace import use_trace_id
from app.simulators.scan_hub.sheets import draw, random_answers
from app.tools.runner import INDEPENDENT_NORMALISATION, Report, fee_settled, sha, wait_for


def _client(base: str, token: bool = True, timeout: float = 120) -> httpx.AsyncClient:
    headers = {"x-staff-token": os.environ["STAFF_TOKEN"]} if token else {}
    # Idle connections are dropped before the server does it (5 s), so none is reused while closing.
    limits = httpx.Limits(max_connections=100, keepalive_expiry=2)
    return httpx.AsyncClient(base_url=base, headers=headers, timeout=timeout, limits=limits)


async def _call(client: httpx.AsyncClient, method: str, path: str, **kwargs):
    response = await client.request(method, path, **kwargs)
    response.raise_for_status()
    return response.json()


async def _scalar(database, query: str, **values):
    async with database.connect() as connection:
        return await connection.scalar(text(query), values)


async def _load_read_sheets(database, rng: random.Random, count: int, token: str) -> dict:
    """Puts sheets that have already been read straight into the exam database, with their owners.
    Uploading and reading hundreds of thousands of images is scenario 7's business, not this one's;
    these sheets have no image file.
    """
    run = uuid4().hex[:8]
    batch = f"bulk-{run}"
    people = [(uuid4(), f"B{run}-{i:07d}", random_answers(rng)) for i in range(count)]
    posts = [f"{code}-OF" for code in NAMES]
    async with database.begin() as connection:
        raw = await connection.get_raw_connection()
        async with raw.driver_connection.cursor() as cursor:
            await cursor.execute(
                "INSERT INTO upload_batch (id, hub_id, created_at) VALUES (%s, 'hub-bulk', now())", (batch,)
            )
            columns = "applicant_id, date_of_birth, post_preferences, token_hash, lookup_hash"
            async with cursor.copy(f"COPY exam_candidate ({columns}) FROM STDIN") as copy:
                for applicant, barcode, _ in people:
                    born = date(rng.randrange(1985, 2006), rng.randrange(1, 13), 15)
                    wanted = rng.sample(posts, 3)
                    found = lookup_hash(barcode, born)
                    await copy.write_row((applicant, born.isoformat(), wanted, sha(token.encode()), found))
            columns = (
                "barcode, batch_id, applicant_id, shift, expected_sha256, stored_sha256, status, answers"
            )
            async with cursor.copy(f"COPY sheet ({columns}) FROM STDIN") as copy:
                for applicant, barcode, answers in people:
                    digest = sha(barcode.encode())
                    shift = rng.randrange(1, 4)
                    await copy.write_row((barcode, batch, applicant, shift, digest, digest, "READ", answers))
    return {applicant: (barcode, answers) for applicant, barcode, answers in people}


async def _publish_key(api, database, answers: list[str], reason: str) -> tuple[int, float]:
    started = time.monotonic()
    version = (await _call(api, "POST", "/exam/keys", json={"answers": answers, "reason": reason}))["version"]
    return version, started


async def _merit_list(database, version: int, limit: float = 3600) -> int:
    return await wait_for(
        lambda: _scalar(database, "SELECT number FROM result_revision WHERE key_version = :k", k=version),
        lambda number: number is not None,
        "the merit list",
        limit,
    )


async def scenario_11(args, report: Report) -> None:
    """A scoring worker crashes halfway through re-scoring. Nothing is lost or scored twice."""
    rng = random.Random(args.seed)
    count = args.applicants if args.applicants_given else 20_000
    database = create_async_engine(os.environ["EXAM_DATABASE_URL"])
    redis = Redis.from_url(os.environ["REDIS_URL"])
    print(f"loading {count} read sheets straight into the exam database (use --applicants 300000 for all)")
    sheets = await _load_read_sheets(database, rng, count, f"token-{uuid4().hex}")
    total = await _scalar(database, "SELECT count(*) FROM sheet WHERE status = 'READ'")
    async with _client(os.environ["GATEWAY_URL"], timeout=600) as api:
        first = [rng.choice("ABCD") for _ in range(QUESTIONS)]
        key, started = await _publish_key(api, database, first, "provisional key")
        await _merit_list(database, key)
        print(f"  {total} sheets scored the first time in {time.monotonic() - started:.1f}s")

        revised = list(first)
        for q in rng.sample(range(QUESTIONS), 3):
            revised[q] = rng.choice([c for c in "ABCD" if c != first[q]])
        key, started = await _publish_key(api, database, revised, "3 answers corrected")

        def scored():
            return _scalar(database, "SELECT count(*) FROM score WHERE key_version = :k", k=key)

        deadline = time.monotonic() + 1800
        while (done := await scored()) < total // 2 and time.monotonic() < deadline:
            await asyncio.sleep(0.1)
        kills = 3
        print(f"fault: with {done} of {total} sheets re-scored, the next {kills} batches kill their worker")
        await redis.set(f"fault:scoring:{key}", kills, ex=3600)
        revision = await _merit_list(database, key)
        print(f"  merit list {revision} after {time.monotonic() - started:.1f}s")

    left = max(int(await redis.get(f"fault:scoring:{key}") or 0), 0)
    report.check("workers actually killed", kills - left, kills)
    report.check("invariant 4: sheets with a score for the new key", await scored(), total)
    report.check(
        "invariant 4: sheets scored twice",
        await _scalar(
            database,
            "SELECT count(*) FROM (SELECT barcode FROM score WHERE key_version = :k "
            "GROUP BY barcode HAVING count(*) > 1) x",
            k=key,
        ),
        0,
    )
    report.check(
        "one merit list for the key, with every sheet once",
        await _scalar(
            database, "SELECT count(DISTINCT applicant_id) FROM merit WHERE revision = :r", r=revision
        ),
        total,
    )
    sample = rng.sample(list(sheets.values()), min(2000, count))
    answers = dict(sample)
    async with database.connect() as connection:
        rows = await connection.execute(
            text("SELECT barcode, quarters FROM score WHERE key_version = :k AND barcode = ANY(:b)"),
            {"k": key, "b": list(answers)},
        )
        wrong = sum(quarters != mark(answers[barcode], revised).quarters for barcode, quarters in rows)
    report.check(f"marks that differ from an independent count ({len(answers)} sampled)", wrong, 0)
    report.check(
        "normalised marks that differ from SQL's own calculation",
        await _scalar(database, INDEPENDENT_NORMALISATION, revision=revision),
        0,
    )
    await database.dispose()


async def scenario_12(args, report: Report) -> None:
    """Results go live at the announced minute, and lookups keep working with scoring down."""
    rng = random.Random(args.seed)
    count = args.applicants if args.applicants_given else 3000
    database = create_async_engine(os.environ["EXAM_DATABASE_URL"])
    results = create_async_engine(os.environ["RESULTS_DATABASE_URL"])
    clock = SharedClock(Redis.from_url(os.environ["REDIS_URL"]))
    token = f"token-{uuid4().hex}"
    sheets = await _load_read_sheets(database, rng, count, token)
    sample = rng.sample(list(sheets), min(200, count))
    every_department = sorted(NAMES)

    async with (
        _client(os.environ["GATEWAY_URL"]) as api,
        _client(os.environ["GATEWAY_URL"], token=False) as public,
        _client(os.environ["DEPARTMENT_URL"], token=False) as departments,
    ):
        key, _ = await _publish_key(
            api, database, [rng.choice("ABCD") for _ in range(QUESTIONS)], "final key"
        )
        revision = await _merit_list(database, key)
        release = await clock.now() + timedelta(hours=2)
        await _call(
            api, "POST", f"/exam/revisions/{revision}/publish", json={"release_at": release.isoformat()}
        )
        await wait_for(
            lambda: _scalar(
                results, "SELECT received = total FROM publication WHERE revision = :r", r=revision
            ),
            bool,
            "the prepared results",
            600,
        )

        async def shows_new(applicant: UUID) -> bool:
            response = await public.get(f"/results/results/{applicant}", headers={"x-applicant-token": token})
            response.raise_for_status()
            return response.json().get("revision") == revision

        async def visible() -> int:
            return sum(await asyncio.gather(*map(shows_new, sample)))

        try:
            print("fault: every department's server is down, and the exam service stops answering")
            await _call(departments, "PUT", "/faults", json={"down": every_department})
            await _call(api, "PUT", "/test/faults/exam", json={"down": True})
            report.check("the exam service is refusing", (await api.get("/exam/overview")).status_code, 503)
            await clock.set(release - timedelta(seconds=30))
            report.check("invariant 6: visible half a minute early", await visible(), 0)
            print("moving the test clock to the announced minute")
            await clock.set(release + timedelta(seconds=1))
            report.check("visible to everyone sampled at once", await visible(), len(sample))

            lookups = max(2000, count)
            queue = [rng.choice(list(sheets)) for _ in range(lookups)]
            slots = asyncio.Semaphore(50)

            async def one(applicant: UUID) -> bool:
                async with slots:
                    try:
                        return await shows_new(applicant)
                    except httpx.HTTPError:
                        return False

            started = time.monotonic()
            answered = sum(await asyncio.gather(*map(one, queue)))
            took = time.monotonic() - started
            report.check("lookups answered with scoring down (50 at a time)", answered, lookups)
            print(f"  {lookups / took:.0f} lookups a second here (the peak to survive averages 556)")

            def notices():
                return _call(api, "GET", "/results/department-notices")

            async def mine() -> list[dict]:
                return [n for n in await notices() if n["revision"] == revision]

            queued = await wait_for(mine, bool, "department notices", 120)
            report.check(
                "no notice arrived while departments were down", {n["status"] for n in queued}, {"PENDING"}
            )
            print(f"  {len(queued)} departments are waiting; their servers come back")
            await _call(departments, "PUT", "/faults", json={"down": []})
            moment = await clock.now()
            for _ in range(40):
                if all(n["status"] == "DELIVERED" for n in await mine()):
                    break
                moment += timedelta(hours=1)  # past the longest wait between attempts
                await clock.set(moment)
                await asyncio.sleep(3)
            delivered = await mine()
            report.check(
                "invariant 7: every affected department has the revision",
                sum(n["status"] == "DELIVERED" for n in delivered),
                len(queued),
            )
            kept = [
                await _call(departments, "GET", f"/departments/{n['department_code']}/notices")
                for n in delivered
            ]
            report.check(
                "each department's server holds the notice once, with a valid signature",
                sum(sum(m["revision"] == revision for m in k["notices"]) for k in kept),
                len(queued),
            )
        finally:
            await departments.put("/faults", json={"down": []})
            await api.put("/test/faults/exam", json={"down": False})
            await clock.reset()
    await database.dispose()
    await results.dispose()


async def scenario_13(args, report: Report) -> None:
    """Notices go through an SMS vendor that takes 100 a second and silently drops 2%."""
    count = args.applicants if args.applicants_given else 2000
    database = create_async_engine(os.environ["NOTIFY_DATABASE_URL"])
    clock = SharedClock(Redis.from_url(os.environ["REDIS_URL"]))
    ids = [uuid4() for _ in range(count)]
    revision = 1_000_000 + random.SystemRandom().randrange(1_000_000)  # not any real result
    async with database.begin() as connection:
        raw = await connection.get_raw_connection()
        async with raw.driver_connection.cursor() as cursor:
            async with cursor.copy(
                "COPY contact (applicant_id, mobile, email, token_hash) FROM STDIN"
            ) as copy:
                for i, applicant in enumerate(ids):
                    await copy.write_row(
                        (applicant, "9000000000", f"n{i}-{applicant.hex[:8]}@example.com", "")
                    )

    async def tally(query: str) -> int:
        return await _scalar(database, query, r=revision, ids=ids)

    mine = "kind = 'result' AND revision = :r AND applicant_id = ANY(:ids)"
    async with _client(os.environ["MESSAGING_URL"], token=False) as vendor:
        before = await _call(vendor, "GET", "/ledger")
        try:
            print("fault: WhatsApp delivers nothing, so everyone depends on SMS (100 a second, 2% lost)")
            await _call(vendor, "PUT", "/faults", json={"whatsapp_loss_percent": 100})
            publisher = Publisher(os.environ["RABBITMQ_URL"])
            for start in range(0, count, 500):
                await publisher.publish(
                    Event(
                        type="ResultPublished",
                        occurred_at=await clock.now(),
                        aggregate_id=str(revision),
                        trace_id=use_trace_id(),
                        payload={
                            "revision": revision,
                            "applicant_ids": [str(i) for i in ids[start : start + 500]],
                        },
                    )
                )
            await publisher.close()
            started = time.monotonic()
            settled = (
                f"SELECT count(*) FROM notification WHERE {mine} AND channel = 'sms' "
                "AND status IN ('DELIVERED', 'UNCONFIRMED')"
            )
            moment = await clock.now()
            deadline = time.monotonic() + max(600, count / 20)
            while (done := await tally(settled)) < count and time.monotonic() < deadline:
                moment = max(moment, await clock.now()) + timedelta(seconds=40)
                await clock.set(moment)  # past the wait for a receipt
                await asyncio.sleep(3)
            took = time.monotonic() - started
            print(f"  {done} SMS settled in {took:.0f}s")
            mails = (
                f"SELECT count(*) FROM notification WHERE {mine} AND channel = 'mail' AND status = 'PENDING'"
            )
            await wait_for(lambda: tally(mails), lambda n: n == 0, "the mails", max(600, count / 10))
            ledger = await _call(vendor, "GET", "/ledger")
        finally:
            await vendor.put("/faults", json={})
            await clock.reset()

    lost = await tally(
        f"SELECT count(*) FROM notification WHERE {mine} AND channel = 'sms' AND status = 'UNCONFIRMED'"
    )
    print(f"  the vendor silently lost {lost} SMS ({100 * lost / count:.1f}%)")
    report.check("some SMS were really lost", lost > 0, True)
    report.check("never more than 100 SMS in a second", ledger["most_in_a_second"]["sms"] <= 100, True)
    report.check(
        "invariant 9: candidates reached on no channel at all",
        count
        - await tally(
            f"SELECT count(DISTINCT applicant_id) FROM notification WHERE {mine} "
            "AND status IN ('DELIVERED', 'MAILED')"
        ),
        0,
    )
    report.check(
        "invariant 9: messages sent twice on one channel",
        ledger["sent_more_than_once"] - before["sent_more_than_once"],
        0,
    )
    print(
        f"  at this pace 900,000 SMS take about {900_000 / 95 / 3600:.1f} hours; WhatsApp has to carry most"
    )
    await database.dispose()


async def scenario_16(args, report: Report) -> None:
    """A corrupt sheet image enters the queue. Nothing behind it waits, and someone is told."""
    rng = random.Random(args.seed)
    count = args.applicants if args.applicants_given else 60
    database = create_async_engine(os.environ["EXAM_DATABASE_URL"])
    run = f"{args.seed}-{uuid4().hex[:8]}"
    batch = f"s16-{run}"
    truth = {f"C{run}-{i:04d}": random_answers(rng) for i in range(count)}
    files = {barcode: draw(barcode, answers) for barcode, answers in truth.items()}
    bad = sorted(files)[2]  # early, so that most of the batch is behind it
    good_scan = files[bad]
    files[bad] = b"P5\n not an image at all"
    people = [replace(p, id=str(uuid4())) for p in demo_candidates(args.seed, count)]
    publisher = Publisher(os.environ["RABBITMQ_URL"])
    for p in people:
        await publisher.publish(fee_settled(p))
    await publisher.close()
    ids = [UUID(p.id) for p in people]
    await wait_for(
        lambda: _scalar(
            database, "SELECT count(*) FROM exam_candidate WHERE applicant_id = ANY(:ids)", ids=ids
        ),
        lambda n: n == count,
        "the roll",
    )

    broker = await aio_pika.connect(os.environ["RABBITMQ_URL"])
    channel = await broker.channel()

    async def dead() -> int:
        queue = await channel.declare_queue(SHEET_INGEST.dead_letter_queue, passive=True)
        return queue.declaration_result.message_count

    before = await dead()
    print("fault: a message that is not an event is put at the head of the ingest queue")
    await channel.default_exchange.publish(
        aio_pika.Message(body=json.dumps({"broken": True}).encode()), routing_key=SHEET_INGEST.queue
    )
    print(f"fault: sheet {bad} arrives intact but is not a readable image")
    async with _client(os.environ["GATEWAY_URL"] + "/exam") as api:
        manifest = {
            "batch_id": batch,
            "hub_id": "hub-sim",
            "sheets": [
                {"barcode": b, "applicant_id": p.id, "shift": rng.randrange(1, 4), "sha256": sha(files[b])}
                for b, p in zip(sorted(files), people, strict=True)
            ],
        }
        await _call(api, "POST", "/batches", json=manifest)

        async def send(barcode: str, content: bytes) -> None:
            await _call(
                api, "POST", f"/sheets/{barcode}/image", content=content, headers={"x-sha256": sha(content)}
            )

        for barcode in sorted(files):
            await send(barcode, files[barcode])

        def state():
            return _call(api, "GET", f"/batches/{batch}")

        settled = await wait_for(state, lambda s: not s["counts"].get("UPLOADED"), "sheets to be read", 300)
        report.check("every sheet behind it was read", settled["counts"].get("READ"), count - 1)
        report.check("only the corrupt one asks for a new scan", settled["rescan"], [bad])
        await wait_for(dead, lambda n: n > before, "the dead-letter queue", 60)
        report.check("the broken message is set aside, not lost", await dead() - before, 1)

        async with _client(os.environ["MAIL_API_URL"], token=False) as mail:

            def told():
                query = f"to:{os.environ['ALERT_EMAIL']} subject:{bad}"
                return _call(mail, "GET", "/api/v1/search", params={"query": query})

            found = await wait_for(told, lambda r: r["messages"], "the alert mail", 120)
            report.check("scanning staff are told by mail", len(found["messages"]), 1)
        await send(bad, good_scan)
        final = await wait_for(state, lambda s: s["counts"].get("READ") == count, "the new scan", 120)
        report.check("a new scan completes the batch", final["counts"], {"READ": count})
    await broker.close()
    await database.dispose()
