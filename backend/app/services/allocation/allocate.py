"""Seat allocation as a pure function: the same centres and candidates always give the same seats.

Order: candidates with accessibility needs first, then everyone else; within each group by
application time, then ID. Each candidate gets the first preferred district with a suitable
seat, in the least filled centre and shift there. If all three are full, the nearest other
district in the fixed list is used. Seats already in force are kept where they still work.
"""

import hashlib
import heapq
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from app.shared.districts import DISTRICTS

SHIFTS = (1, 2, 3)


@dataclass(frozen=True, slots=True)
class Centre:
    """Numbers are per shift. Seats 1..wheelchair_seats are the accessible ones."""

    id: str
    district: str
    capacity: int
    wheelchair_seats: int
    scribe_places: int


@dataclass(frozen=True, slots=True)
class Candidate:
    id: str
    applied_at: datetime
    preferences: tuple[str, ...]
    wheelchair: bool = False
    scribe: bool = False


@dataclass(frozen=True, slots=True)
class Seat:
    candidate_id: str
    centre_id: str
    shift: int
    seat_no: int
    preference: int  # 1 to 3, or 0 when outside the candidate's preferences


@dataclass(frozen=True, slots=True)
class Unseated:
    candidate_id: str
    reason: str


class _Slot:
    """One centre in one shift."""

    __slots__ = ("centre", "shift", "accessible_used", "regular_used", "scribes", "kept", "cursor")

    def __init__(self, centre: Centre, shift: int) -> None:
        self.centre = centre
        self.shift = shift
        self.accessible_used = 0
        self.regular_used = 0
        self.scribes = 0
        self.kept: set[int] = set()  # seat numbers already held by someone who stays
        self.cursor = [1, centre.wheelchair_seats + 1]  # next accessible and next regular number

    def _free(self, area: int) -> int:
        while self.cursor[area] in self.kept:
            self.cursor[area] += 1
        number = self.cursor[area]
        self.cursor[area] += 1
        return number

    def keep(self, candidate: Candidate, seat_no: int) -> bool:
        """Leaves a candidate where they are, if that seat still exists and still suits them."""
        accessible = self.centre.wheelchair_seats
        if seat_no > self.centre.capacity or seat_no in self.kept:
            return False
        if candidate.wheelchair and seat_no > accessible:
            return False
        if candidate.scribe and self.scribes >= self.centre.scribe_places:
            return False
        self.kept.add(seat_no)
        if seat_no <= accessible:
            self.accessible_used += 1
        else:
            self.regular_used += 1
        self.scribes += candidate.scribe
        return True

    @property
    def used(self) -> int:
        return self.accessible_used + self.regular_used

    def key(self) -> tuple[float, str, int]:
        return (self.used / self.centre.capacity, self.centre.id, self.shift)

    def suits(self, candidate: Candidate) -> bool:
        if candidate.scribe and self.scribes >= self.centre.scribe_places:
            return False
        if candidate.wheelchair:
            return self.accessible_used < self.centre.wheelchair_seats
        return self.used < self.centre.capacity

    def take(self, candidate: Candidate, preference: int) -> Seat:
        accessible = self.centre.wheelchair_seats
        # Ordinary candidates leave the accessible seats until nothing else is free.
        if not candidate.wheelchair and self.regular_used < self.centre.capacity - accessible:
            self.regular_used += 1
            seat_no = self._free(1)
        else:
            self.accessible_used += 1
            seat_no = self._free(0)
        self.scribes += candidate.scribe
        return Seat(candidate.id, self.centre.id, self.shift, seat_no, preference)


_POSITION = {name: index for index, name in enumerate(DISTRICTS)}


def district_order(preferences: tuple[str, ...]) -> list[str]:
    """The preferences, then every other district, nearest to the first preference first."""
    wanted = [name for name in preferences if name in _POSITION]
    home = _POSITION[wanted[0]] if wanted else 0
    size = len(DISTRICTS)

    def distance(name: str) -> tuple[int, int]:
        gap = abs(_POSITION[name] - home)
        return (min(gap, size - gap), _POSITION[name])

    return wanted + sorted((name for name in DISTRICTS if name not in wanted), key=distance)


def allocate(
    centres: Iterable[Centre], candidates: Iterable[Candidate], held: Mapping[str, Seat] | None = None
) -> tuple[list[Seat], list[Unseated]]:
    """`held` is the seating in force. Whoever can stay does, so only those who must move are moved."""
    slots: dict[str, list[_Slot]] = {name: [] for name in DISTRICTS}
    for centre in sorted(centres, key=lambda c: c.id):
        if centre.capacity > 0:
            slots[centre.district].extend(_Slot(centre, shift) for shift in SHIFTS)

    ordered = sorted(candidates, key=lambda c: (not (c.wheelchair or c.scribe), c.applied_at, c.id))
    seats: list[Seat] = []
    unseated: list[Unseated] = []
    staying: set[str] = set()
    if held:
        by_place = {(s.centre.id, s.shift): s for group in slots.values() for s in group}
        for candidate in ordered:
            seat = held.get(candidate.id)
            slot = by_place.get((seat.centre_id, seat.shift)) if seat else None
            if slot is None or not slot.keep(candidate, seat.seat_no):
                continue
            wanted = candidate.preferences
            district = slot.centre.district
            preference = wanted.index(district) + 1 if district in wanted else 0
            seats.append(Seat(candidate.id, slot.centre.id, slot.shift, seat.seat_no, preference))
            staying.add(candidate.id)
    orders: dict[tuple[str, ...], list[str]] = {}
    heaps: dict[str, list] | None = None

    for candidate in ordered:
        if candidate.id in staying:
            continue
        order = orders.get(candidate.preferences)
        if order is None:
            order = orders[candidate.preferences] = district_order(candidate.preferences)
        needs = candidate.wheelchair or candidate.scribe
        if not needs and heaps is None:
            # All candidates with needs are placed, so the queues of free slots can be built once.
            heaps = {
                name: [(*s.key(), s) for s in group if s.used < s.centre.capacity]
                for name, group in slots.items()
            }
            for heap in heaps.values():
                heapq.heapify(heap)

        for district in order:
            if needs:
                slot = min((s for s in slots[district] if s.suits(candidate)), key=_Slot.key, default=None)
            else:
                slot = heapq.heappop(heaps[district])[-1] if heaps[district] else None
            if slot is None:
                continue
            preference = candidate.preferences.index(district) + 1 if district in candidate.preferences else 0
            seats.append(slot.take(candidate, preference))
            if not needs and slot.used < slot.centre.capacity:
                heapq.heappush(heaps[district], (*slot.key(), slot))
            break
        else:
            what = "wheelchair accessible seat" if candidate.wheelchair else "seat"
            if candidate.scribe:
                what += " with a scribe place"
            unseated.append(Unseated(candidate.id, f"no {what} left"))
    return seats, unseated


def _digest(lines: Sequence[str]) -> str:
    digest = hashlib.sha256()
    for line in lines:
        digest.update(line.encode() + b"\n")
    return digest.hexdigest()


def input_hash(
    centres: Iterable[Centre], candidates: Iterable[Candidate], held: Mapping[str, Seat] | None = None
) -> str:
    rows = [
        f"C|{c.id}|{c.district}|{c.capacity}|{c.wheelchair_seats}|{c.scribe_places}"
        for c in sorted(centres, key=lambda c: c.id)
    ]
    rows += [
        f"A|{c.id}|{c.applied_at.timestamp():.6f}|{','.join(c.preferences)}|{c.wheelchair:d}{c.scribe:d}"
        for c in sorted(candidates, key=lambda c: c.id)
    ]
    rows += [f"K|{key}|{s.centre_id}|{s.shift}|{s.seat_no}" for key, s in sorted((held or {}).items())]
    return _digest(rows)


def output_hash(seats: Iterable[Seat]) -> str:
    return _digest(
        [
            f"{s.candidate_id}|{s.centre_id}|{s.shift}|{s.seat_no}"
            for s in sorted(seats, key=lambda s: s.candidate_id)
        ]
    )
