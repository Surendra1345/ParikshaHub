"""Runs a scenario against the running system, injects its faults and checks the result.

docker compose run --rm --build scenario 1 --seed 42
"""

import argparse
import asyncio
import os
import random
import sys
from datetime import timedelta

import httpx
from redis.asyncio import Redis

from app.services.registration.districts import DISTRICTS
from app.shared.clock import SharedClock


class Report:
    def __init__(self) -> None:
        self.failed = False

    def check(self, label: str, actual, expected) -> None:
        ok = actual == expected
        self.failed |= not ok
        print(
            f"  {'PASS' if ok else 'FAIL'}  {label}: {actual!r}" + ("" if ok else f" (expected {expected!r})")
        )


async def scenario_1(seed: int, report: Report) -> None:
    """The gateway times out, then sends the success callback twice, one of them an hour late."""
    rng = random.Random(seed)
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


SCENARIOS = {1: scenario_1}


def main() -> None:
    parser = argparse.ArgumentParser(description="ParikshaHub scenario runner")
    parser.add_argument("scenario", type=int, choices=sorted(SCENARIOS))
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args()
    report = Report()
    print(f"scenario {args.scenario}, seed {args.seed}: {SCENARIOS[args.scenario].__doc__}")
    asyncio.run(SCENARIOS[args.scenario](args.seed, report))
    print("RESULT: FAILED" if report.failed else "RESULT: PASSED")
    sys.exit(1 if report.failed else 0)


if __name__ == "__main__":
    main()
