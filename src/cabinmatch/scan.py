"""The simulated ticket scan: whoever stands at the scanner becomes the next passenger on an invented list."""
import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import numpy as np

from cabinmatch import config
from cabinmatch.types import Box, Point, Track

PASSENGERS = Path(__file__).parent / "data" / "passengers.csv"


@dataclass(frozen=True)
class Passenger:
    id: str
    seat: str
    name: str
    booking: str


def load_passengers(path: Path = PASSENGERS, labels: Literal["invented", "neutral"] = "invented") -> list[Passenger]:
    """In the order in which they are handed out."""
    with open(path, newline="", encoding="utf-8") as f:
        rows = sorted(csv.DictReader(f), key=lambda r: int(r["order"]))
    return [Passenger(f"p{r['order']}", r["seat"], f"Passenger {r['order']}" if labels == "neutral" else r["name"],
                      r["booking"]) for r in rows]


def feet(b: Box) -> Point:
    return (b[0] + b[2]) / 2, b[3]


def holds(area: Box, p: Point) -> bool:
    return area[0] <= p[0] <= area[2] and area[1] <= p[1] <= area[3]


class ScanDesk:
    def __init__(self, scanner: Box, staff: Box | None, passengers: list[Passenger], aspect: float = 16 / 9):
        self.aspect = aspect  # width of the picture divided by its height
        self.scanner, self.staff = scanner, staff
        self._waiting = list(passengers)
        self._done: set[int] = set()
        self._stand: dict[int, tuple[float, Point, float]] = {}  # since when, where, last seen
        self._seen: dict[int, list[int]] = {}  # pictures in the staff area, pictures in all

    def update(self, t: float, people: list[Track]) -> list[tuple[int, Passenger | None]]:
        """New scans in this picture. None instead of a passenger when the list has run out."""
        scans = []
        for person in people:
            counts = self._seen.setdefault(person.id, [0, 0])
            middle = ((person.box[0] + person.box[2]) / 2, (person.box[1] + person.box[3]) / 2)
            counts[0] += bool(self.staff and holds(self.staff, middle))
            counts[1] += 1
            if person.id in self._done or self.is_staff(person.id):
                continue
            if self._standing(t, person) >= config.SCAN_SECONDS - 1e-6:
                self._done.add(person.id)
                scans.append((person.id, self._waiting.pop(0) if self._waiting else None))
        return scans

    def _standing(self, t: float, person: Track) -> float:
        """Seconds this person has stood in the scanner area."""
        at = feet(person.box)
        if not holds(self.scanner, at):
            self._stand.pop(person.id, None)
            return 0
        since, where, last = self._stand.get(person.id, (t, at, t))
        height = person.box[3] - person.box[1]
        if np.hypot((at[0] - where[0]) * self.aspect, at[1] - where[1]) > config.STANDING * height or t - last > config.KEEP_LOST:
            since, where = t, at
        self._stand[person.id] = since, where, t
        return t - since

    def is_staff(self, track_id: int) -> bool:
        inside, total = self._seen.get(track_id, (0, 0))
        return total > 0 and inside >= config.STAFF_SHARE * total
