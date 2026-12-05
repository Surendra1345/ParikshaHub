"""Loads made-up demo data into an empty platform, through the same interfaces people use:
centres, two applicant accounts, paid applications, one allocation and released admit cards.

Run once on each start by the demo-data service. A platform that already holds an allocation or
real numbers of candidates is left alone.
"""

import asyncio
import os
import random
import re
import time
from pathlib import Path

import httpx

from app.shared.districts import DISTRICTS

ACCOUNT = "demo@example.com"  # has paid and holds an admit card
UNPAID = "demo2@example.com"  # has applied and not paid yet
OTHERS = 20
DONE = Path("/tmp/demo-data-ready")


def application(number: int, email: str) -> dict:
    rng = random.Random(f"demo:{number}")
    districts = rng.sample(DISTRICTS, 3)
    return {
        "name": f"Demo Candidate {number}",
        "guardian_name": "Demo Guardian",
        "date_of_birth": f"{rng.randrange(1988, 2005)}-{rng.randrange(1, 13):02d}-15",
        "gender": rng.choice(["female", "male", "other"]),
        "mobile": f"90000{number:05d}",
        "email": email,
        "address": "1 Demo Street",
        "pincode": "500001",
        "home_district": districts[0],
        "qualification": "graduate",
        "needs_wheelchair_access": number == 3,
        "district_preferences": districts,
        "post_preferences": rng.sample(["D01-OF", "D01-JA", "D04-OF", "D06-OF"], 2),
        "declaration": True,
    }


class Seed:
    def __init__(self, api: httpx.AsyncClient, mail: httpx.AsyncClient, payments: httpx.AsyncClient) -> None:
        self.api, self.mail, self.payments = api, mail, payments
        self.staff = {"x-staff-token": os.environ["STAFF_TOKEN"]}
        self.password = os.environ["DEMO_PASSWORD"]

    async def call(self, method: str, path: str, **kwargs):
        response = await self.api.request(method, path, **kwargs)
        if response.is_error:
            raise RuntimeError(f"{method} {path} answered {response.status_code}: {response.text[:300]}")
        return response.json()

    async def until(self, what: str, read, done, limit: float = 180):
        deadline = time.monotonic() + limit
        while True:
            value = await read()
            if done(value):
                return value
            if time.monotonic() > deadline:
                raise RuntimeError(f"gave up waiting for {what}")
            await asyncio.sleep(1)

    async def code_for(self, email: str) -> str:
        async def newest() -> str:
            response = await self.mail.get("/api/v1/search", params={"query": f"to:{email} subject:code"})
            response.raise_for_status()
            found = response.json()["messages"]
            match = re.search(r"\b\d{6}\b", found[0]["Snippet"]) if found else None
            return match.group() if match else ""

        return await self.until("the mailed code", newest, bool, 30)

    async def account(self, email: str, number: int) -> dict:
        """Signs in, creating the account and its application if they are not there yet."""
        found = await self.api.post(
            "/registration/accounts/login", json={"email": email, "password": self.password}
        )
        if found.status_code == 401:
            await self.call(
                "POST", "/registration/accounts/code", json={"email": email, "purpose": "register"}
            )
            code = await self.code_for(email)
            body = {"email": email, "password": self.password, "code": code}
            signed = await self.call("POST", "/registration/accounts", json=body)
        else:
            found.raise_for_status()
            signed = found.json()
        if signed["application"]:
            return signed["application"]
        header = {"x-account-token": signed["session"]}
        return await self.call(
            "POST", "/registration/account/application", json=application(number, email), headers=header
        )

    async def pay(self, who: dict) -> None:
        path = f"/registration/applications/{who['applicant_id']}"
        owner = {"x-applicant-token": who["token"]}
        if (await self.call("GET", path, headers=owner))["status"] == "CONFIRMED":
            return
        order = (await self.call("POST", f"{path}/payment", headers=owner))["order_id"]
        (await self.payments.post(f"/checkout/{order}", json={"outcome": "SUCCESS"})).raise_for_status()
        await self.until(
            "a payment", lambda: self.call("GET", path, headers=owner), lambda a: a["status"] == "CONFIRMED"
        )

    async def load(self) -> str:
        summary = await self.call("GET", "/allocation/summary", headers=self.staff)
        if summary["runs"] or summary["candidates"] > OTHERS + 1:
            return "the platform already holds data; nothing added"
        await self.pay(await self.account(ACCOUNT, 1))
        await self.account(UNPAID, 2)
        for number in range(3, 3 + OTHERS):
            body = application(number, f"candidate{number}@example.com")
            await self.pay(
                await self.call("POST", "/registration/applications", json=body, headers=self.staff)
            )
        await self.until(
            "candidates at the seat desk",
            lambda: self.call("GET", "/allocation/summary", headers=self.staff),
            lambda s: s["candidates"] >= OTHERS + 1,
        )
        if not summary["centres"]:
            await self.call(
                "POST", "/allocation/centres/demo", json={"seed": 1, "count": 30}, headers=self.staff
            )
        run = (await self.call("POST", "/allocation/runs", headers=self.staff))["run_id"]
        await self.until(
            "the allocation",
            lambda: self.call("GET", f"/allocation/runs/{run}", headers=self.staff),
            lambda r: r["status"] != "REQUESTED",
        )
        await self.call("POST", f"/allocation/runs/{run}/activate", headers=self.staff)
        await self.call("POST", "/allocation/cards/generate", headers=self.staff)
        await self.until(
            "admit cards",
            lambda: self.call("GET", "/allocation/cards/progress", headers=self.staff),
            lambda p: p["queued"] == 0,
        )
        return f"demo data loaded: {OTHERS + 1} paid applicants with admit cards, 1 unpaid"


async def run() -> None:
    async with (
        httpx.AsyncClient(base_url=os.environ["GATEWAY_URL"], timeout=60) as api,
        httpx.AsyncClient(base_url=os.environ["MAIL_API_URL"], timeout=30) as mail,
        httpx.AsyncClient(base_url=os.environ["PAYMENT_GATEWAY_URL"], timeout=30) as payments,
    ):
        print(await Seed(api, mail, payments).load(), flush=True)


def main() -> None:
    if os.environ.get("DEMO_DATA", "true") == "true":
        # Services that have just started may refuse the first requests.
        for attempt in range(1, 6):
            try:
                asyncio.run(run())
                break
            except (httpx.HTTPError, RuntimeError) as error:
                print(f"demo data not loaded yet (attempt {attempt}): {error!r}", flush=True)
                time.sleep(10)
        else:
            print("ALERT demo data could not be loaded; the platform runs without it", flush=True)
    else:
        print("demo data is switched off", flush=True)
    DONE.touch()
    # Stays up so that starting the platform waits until the data is there.
    while True:
        time.sleep(3600)


if __name__ == "__main__":
    main()
