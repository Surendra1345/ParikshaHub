"""Marking, normalisation and merit as pure functions.

Raw marks are whole quarter-marks, so no rounding creeps in: +4 correct, -1 wrong, 0 blank.
A dropped question gives +4 to everyone. Marking more than one option counts as wrong.
Normalised = (raw - shift mean) / shift deviation * overall deviation + overall mean, rounded
half up to two places once, at the end. Deviations are of the whole population scored.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from statistics import fmean, pstdev

from app.services.exam.sheet_image import BLANK, OPTIONS, QUESTIONS
from app.shared.posts import BY_CODE

DROPPED = "X"


def valid_key(key: Sequence[str]) -> bool:
    return len(key) == QUESTIONS and all(
        k == DROPPED or (k and len(set(k)) == len(k) and set(k) <= set(OPTIONS)) for k in key
    )


@dataclass(frozen=True)
class Mark:
    correct: int
    wrong: int
    blank: int
    dropped: int
    quarters: int


def question_quarters(answer: str, key: str) -> int:
    if key == DROPPED:
        return 4
    if answer == BLANK:
        return 0
    return 4 if len(answer) == 1 and answer in key else -1


def mark(answers: str, key: Sequence[str]) -> Mark:
    correct = wrong = blank = dropped = quarters = 0
    for answer, accepted in zip(answers, key, strict=True):
        value = question_quarters(answer, accepted)
        quarters += value
        if accepted == DROPPED:
            dropped += 1
        elif value > 0:
            correct += 1
        elif value < 0:
            wrong += 1
        else:
            blank += 1
    return Mark(correct, wrong, blank, dropped, quarters)


@dataclass(frozen=True)
class Scored:
    applicant_id: str
    shift: int
    quarters: int
    wrong: int
    date_of_birth: str  # ISO; empty when unknown, which ranks last
    posts: tuple[str, ...] = ()


@dataclass(frozen=True)
class Ranked:
    applicant_id: str
    normalised: Decimal
    rank: int
    post: str | None


def two_places(value: float) -> Decimal:
    return Decimal(f"{value:.9f}").quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def statistics_by_shift(scored: Sequence[Scored], left_out: frozenset[str] = frozenset()) -> dict:
    def describe(group):
        marks = [s.quarters / 4 for s in group]
        return {"count": len(marks), "mean": fmean(marks), "deviation": pstdev(marks)}

    counted = [s for s in scored if s.applicant_id not in left_out]
    if not counted:
        return {}
    shifts = {
        str(n): describe([s for s in counted if s.shift == n]) for n in sorted({s.shift for s in counted})
    }
    return {"overall": describe(counted), **shifts}


def merit(scored: Sequence[Scored], left_out: frozenset[str] = frozenset()) -> tuple[list[Ranked], dict]:
    """Order: normalised marks, then fewer wrong answers, then the older candidate, then ID.

    Posts: down the merit list, each candidate takes their highest preference with a vacancy.
    """
    # left_out: candidates who are still ranked but whose marks do not shape their shift's statistics.
    stats = statistics_by_shift(scored, left_out)
    normalised = {}
    for s in scored:
        shift, overall = stats[str(s.shift)], stats["overall"]
        if shift["deviation"] == 0:
            value = overall["mean"]
        else:
            value = (s.quarters / 4 - shift["mean"]) / shift["deviation"] * overall["deviation"] + overall[
                "mean"
            ]
        normalised[s.applicant_id] = two_places(value)
    ordered = sorted(
        scored,
        key=lambda s: (-normalised[s.applicant_id], s.wrong, s.date_of_birth or "9999", s.applicant_id),
    )
    left = {code: post.vacancies for code, post in BY_CODE.items()}
    ranked = []
    for position, s in enumerate(ordered, start=1):
        post = next((code for code in s.posts if left.get(code, 0) > 0), None)
        if post:
            left[post] -= 1
        ranked.append(Ranked(s.applicant_id, normalised[s.applicant_id], position, post))
    return ranked, stats
