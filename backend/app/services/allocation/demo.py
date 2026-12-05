"""Seeded made-up centres and candidates."""

import random
from datetime import UTC, datetime, timedelta
from uuid import UUID

from app.services.allocation.allocate import Candidate, Centre
from app.shared.districts import DISTRICTS

FULL_SEATS = 945_000  # 450 centres, 700 seats on average, 3 shifts
SMALLEST, LARGEST = 200, 1200


def demo_centres(seed: int, count: int = 450) -> list[Centre]:
    """Centres spread evenly over the districts, 200 to 1200 seats each, 700 on average."""
    rng = random.Random(seed)
    sizes: list[int] = []
    while len(sizes) < count:
        size = rng.randrange(SMALLEST, LARGEST + 1)
        sizes.append(size)
        if len(sizes) < count:
            sizes.append(SMALLEST + LARGEST - size)  # pairs average exactly 700
        else:
            sizes[-1] = 700
    return [
        Centre(
            id=f"C{number:03d}",
            district=DISTRICTS[number % len(DISTRICTS)],
            capacity=size,
            wheelchair_seats=size * 3 // 100,
            scribe_places=size * 3 // 100,
        )
        for number, size in enumerate(sizes)
    ]


def demo_candidates(seed: int, count: int) -> list[Candidate]:
    """About 1% need a wheelchair, 1% a scribe. Early districts are wanted more than late ones."""
    rng = random.Random(seed)
    opened = datetime(2026, 9, 1, tzinfo=UTC)
    weights = [3 if i < 5 else 1 for i in range(len(DISTRICTS))]
    candidates = []
    for _ in range(count):
        preferences: list[str] = []
        while len(preferences) < 3:
            pick = rng.choices(DISTRICTS, weights)[0]
            if pick not in preferences:
                preferences.append(pick)
        candidates.append(
            Candidate(
                id=str(UUID(int=rng.getrandbits(128), version=4)),
                applied_at=opened + timedelta(seconds=rng.randrange(30 * 86400)),
                preferences=tuple(preferences),
                wheelchair=rng.random() < 0.01,
                scribe=rng.random() < 0.01,
            )
        )
    return candidates
