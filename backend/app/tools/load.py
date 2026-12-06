"""Load test of result lookups, the busiest public read.

docker compose run --rm --build loadtest --rows 900000 --seconds 30

Fills the results database with a published test revision, reads random candidates through the web
server and gateway over kept-alive connections, reports throughput and latency, then removes the rows.
"""

import argparse
import asyncio
import hashlib
import os
import random
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from urllib.parse import urlsplit
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

REVISION = 900_000_001  # far above any real revision
TOKEN = "load-test-token"
NEEDED_PER_SECOND = 2_000_000 / 3600  # 20 lakh lookups in the first hour

SEED = (
    """INSERT INTO publication (revision, reason, release_at, total, received, announced)
       VALUES (:revision, 'load test', now() - interval '1 day', :rows, :rows, true)""",
    """INSERT INTO result_row (revision, applicant_id, token_hash, result)
       SELECT :revision, md5('load-' || i)::uuid, :hash,
              jsonb_build_object('rank', i, 'normalised', '50.00')
       FROM generate_series(0, :rows - 1) AS i""",
)
REMOVE = (
    "DELETE FROM result_row WHERE revision = :revision",
    "DELETE FROM publication WHERE revision = :revision",
)


def candidate(index: int) -> UUID:
    return UUID(hashlib.md5(f"load-{index}".encode()).hexdigest())


async def reader(host: str, port: int, rows: int, until: float, times: list[float], errors: list[str]):
    """One browser: asks again as soon as it is answered."""
    connection = None
    while time.monotonic() < until:
        started = time.monotonic()
        try:
            if connection is None:
                connection = await asyncio.open_connection(host, port)
            source, sink = connection
            sink.write(
                f"GET /api/results/results/{candidate(random.randrange(rows))} HTTP/1.1\r\n"
                f"Host: {host}\r\nx-applicant-token: {TOKEN}\r\n\r\n".encode()
            )
            head = (await asyncio.wait_for(source.readuntil(b"\r\n\r\n"), 30)).decode().lower()
            length = int(head.split("content-length:")[1].split("\r\n")[0])
            body = await asyncio.wait_for(source.readexactly(length), 30)
            if not head.startswith("http/1.1 200") or b'"published":true' not in body:
                errors.append(head.split("\r\n")[0])
            else:
                times.append(time.monotonic() - started)
            if "connection: close" in head:
                sink.close()
                connection = None
        except (OSError, TimeoutError, asyncio.IncompleteReadError, IndexError) as error:
            errors.append(type(error).__name__)
            connection = None


def worker(job: tuple) -> tuple[list[float], list[str]]:
    target, rows, seconds, readers = job
    url = urlsplit(target)
    times: list[float] = []
    errors: list[str] = []

    async def run() -> None:
        until = time.monotonic() + seconds
        await asyncio.gather(
            *(reader(url.hostname, url.port or 80, rows, until, times, errors) for _ in range(readers))
        )

    asyncio.run(run())
    return times, errors


async def database(statements: tuple[str, ...], **values) -> None:
    engine = create_async_engine(os.environ["RESULTS_DATABASE_URL"])
    async with engine.begin() as connection:
        for statement in statements:
            await connection.execute(text(statement), values)
    async with engine.connect() as connection:
        autocommit = await connection.execution_options(isolation_level="AUTOCOMMIT")
        await autocommit.execute(text("ANALYZE publication, result_row"))
    await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", type=int, default=900_000)
    parser.add_argument("--seconds", type=int, default=30)
    parser.add_argument("--readers", type=int, default=100, help="concurrent connections")
    parser.add_argument("--processes", type=int, default=2)
    parser.add_argument("--warmup", type=int, default=15, help="unmeasured seconds first")
    args = parser.parse_args()

    asyncio.run(database(REMOVE, revision=REVISION))
    print(f"adding {args.rows:,} published results")
    token_hash = hashlib.sha256(TOKEN.encode()).hexdigest()
    asyncio.run(database(SEED, revision=REVISION, rows=args.rows, hash=token_hash))
    try:
        print(f"reading with {args.readers} connections for {args.seconds}s")
        job = (os.environ["TARGET_URL"], args.rows, args.seconds, args.readers // args.processes)
        # Unlike multiprocessing.Pool this fails, rather than waits forever, if a process is killed.
        with ProcessPoolExecutor(args.processes) as pool:
            if args.warmup:
                list(pool.map(worker, [(job[0], job[1], args.warmup, job[3])] * args.processes))
            outcomes = list(pool.map(worker, [job] * args.processes))
    finally:
        asyncio.run(database(REMOVE, revision=REVISION))

    times = sorted(t for part, _ in outcomes for t in part)
    errors = [e for _, part in outcomes for e in part]
    if not times:
        sys.exit(f"no successful lookup; first errors: {errors[:5]}")
    at = lambda share: times[min(int(len(times) * share), len(times) - 1)] * 1000  # noqa: E731
    rate = len(times) / args.seconds
    print(f"  lookups answered   {len(times):,}")
    print(f"  failed             {len(errors):,} {sorted(set(errors))[:5]}")
    print(f"  per second         {rate:,.0f}  (needed on average: {NEEDED_PER_SECOND:,.0f})")
    print(f"  latency ms         p50 {at(0.5):.0f}  p95 {at(0.95):.0f}  p99 {at(0.99):.0f}")
    sys.exit(0 if not errors and rate >= NEEDED_PER_SECOND else 1)


if __name__ == "__main__":
    main()
