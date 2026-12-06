"""Plays the examination and the district scanning hub for candidates who hold an admit card.

Each named candidate "writes" a paper: made-up answers are drawn on a sheet image, declared in a
manifest and uploaded through the gateway, exactly as a hub would send them.

    docker compose run --rm exam-day --all
    docker compose run --rm exam-day PH26-1A2B3C4D --faint 7
"""

import argparse
import asyncio
import hashlib
import os
import random
import sys

import httpx

from app.services.exam.sheet_image import BLANK, OPTIONS, QUESTIONS
from app.simulators.scan_hub.sheets import draw

HUB = "hub-exam-day"


def paper(registration_no: str, faint: tuple[int, ...] = ()) -> str:
    """The same candidate always gives the same answers. A faintly marked question is left unfilled."""
    rng = random.Random(f"paper:{registration_no}")
    answers = rng.choices([*OPTIONS, BLANK], weights=[23, 23, 23, 23, 8], k=QUESTIONS)
    for question in faint:
        answers[question - 1] = BLANK
    return "".join(answers)


def sample_key() -> str:
    """A made-up answer key to paste into the expert's screen."""
    rng = random.Random("sample-key")
    return " ".join(rng.choices(OPTIONS, k=QUESTIONS))


async def candidates(api: httpx.AsyncClient, wanted: list[str]) -> list[tuple[dict, dict]]:
    """The named applicants, or every paid one, each with seat and card."""
    found = []
    for search in wanted or [""]:
        page = 1
        while True:
            answer = await api.get(
                "/registration/staff/applicants",
                params={"search": search, "fee": "all" if search else "paid", "page": page},
            )
            answer.raise_for_status()
            listed = answer.json()["applicants"]
            matching = [a for a in listed if a["registration_no"]]
            if search:
                matching = [a for a in matching if a["registration_no"] == search.upper()]
                if not matching:
                    print(f"{search}: no application with this registration number")
            found += matching
            if search or len(listed) < answer.json()["page_size"]:
                break
            page += 1
    states: dict = {}
    for start in range(0, len(found), 100):
        ids = [a["applicant_id"] for a in found[start : start + 100]]
        answer = await api.post("/allocation/cards/status", json={"applicant_ids": ids})
        answer.raise_for_status()
        states.update(answer.json())
    return [(a, states[a["applicant_id"]]) for a in found]


async def sit(api: httpx.AsyncClient, applicant: dict, state: dict, faint: tuple[int, ...]) -> bool:
    number, seat = applicant["registration_no"], state["seat"]
    if state["card"] != "ISSUED" or seat is None:
        print(f"{number}: no released admit card, so cannot sit the examination")
        return False
    barcode = f"{number}-S{seat['shift']}"
    sheet = draw(barcode, paper(number, faint), faint)
    digest = hashlib.sha256(sheet).hexdigest()
    declared = await api.post(
        "/exam/batches",
        json={
            "batch_id": f"day-{barcode}",
            "hub_id": HUB,
            "sheets": [
                {
                    "barcode": barcode,
                    "applicant_id": applicant["applicant_id"],
                    "shift": seat["shift"],
                    "sha256": digest,
                }
            ],
        },
    )
    if declared.status_code == 409:
        print(f"{number}: a different sheet is already declared ({declared.json()['detail']})")
        return False
    declared.raise_for_status()
    sent = await api.post(f"/exam/sheets/{barcode}/image", content=sheet, headers={"x-sha256": digest})
    sent.raise_for_status()
    note = f", faint marks on {list(faint)} for the scanning operator" if faint else ""
    print(
        f"{number}: centre {seat['centre_id']}, shift {seat['shift']}, seat {seat['seat_no']}: "
        f"sheet {barcode} {sent.json()['outcome']}{note}"
    )
    return True


async def run(args: argparse.Namespace) -> int:
    async with httpx.AsyncClient(
        base_url=os.environ["GATEWAY_URL"], headers={"x-staff-token": os.environ["STAFF_TOKEN"]}, timeout=60
    ) as api:
        people = await candidates(api, [] if args.all else args.registration)
        sat = 0
        for applicant, state in people:
            sat += await sit(api, applicant, state, tuple(args.faint))
    print(f"{sat} answer sheets sent")
    if sat:
        print("Answer key to try on the expert's screen (made up):")
        print(sample_key())
    return 0 if sat else 1


def question(value: str) -> int:
    number = int(value)
    if not 1 <= number <= QUESTIONS:
        raise argparse.ArgumentTypeError(f"questions are numbered 1 to {QUESTIONS}")
    return number


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Candidates sit the examination; the hub uploads their sheets"
    )
    parser.add_argument("registration", nargs="*", help="registration numbers, such as PH26-1A2B3C4D")
    parser.add_argument("--all", action="store_true", help="everyone who paid and holds an admit card")
    parser.add_argument(
        "--faint", type=question, action="append", default=[], help="mark this question faintly (repeatable)"
    )
    args = parser.parse_args()
    if bool(args.registration) == args.all:
        parser.error("give registration numbers, or --all")
    sys.exit(asyncio.run(run(args)))


if __name__ == "__main__":
    main()
