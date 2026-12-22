"""Recognises ticketed passengers when they cross the line at the aircraft door, and compares their bags."""
from dataclasses import dataclass, field

import numpy as np

from cabinmatch import config
from cabinmatch.appearance import similar
from cabinmatch.linking import Link
from cabinmatch.scan import feet
from cabinmatch.tracker import area, shared
from cabinmatch.types import Point, Track

ON_THE_FLOOR = ("suitcase",)  # the only bags that can't be hidden by the person carrying them


@dataclass(frozen=True)
class KnownBag:
    id: str
    label: str
    look: np.ndarray


@dataclass(frozen=True)
class Known:
    """A ticketed passenger who has not surely boarded yet."""

    passenger: str
    look: np.ndarray
    scanned_at: float
    bags: list[KnownBag] = field(default_factory=list)
    taken: bool = False  # someone else at the door has provisionally been matched with them


@dataclass(frozen=True)
class DoorResult:
    track: int
    passenger: str | None
    sure: bool
    candidates: list[str]
    seen: list[str]
    hidden: list[str]
    conflicts: list[tuple[str, str]]  # suitcase_missing, looks_different, extra_bag or with_someone_else; and the bag


def boarded_without_door(left_view: bool, scanned: bool) -> bool:
    """With no camera at the aircraft door, a passenger counts as boarded once they walk on after the scan."""
    return scanned and left_view


class DoorDesk:
    def __init__(self, line: tuple[Point, Point], inward: str):
        self.line, self.inward = line, 1 if inward == "right" else -1
        self._before: dict[int, Point] = {}
        self._crossed: dict[int, tuple[float, Track]] = {}
        self._done: set[int] = set()
        self._full_view: dict[int, int] = {}
        self._links: dict[int, Link] = {}
        self._bags: dict[int, Track] = {}

    def update(self, t: float, people: list[Track], bags: list[Track], links: list[Link], known: list[Known]) -> list[DoorResult]:
        """People recognised in this picture. Call it for every picture, also when nobody is in view."""
        self._links.update({x.bag: x for x in links})
        self._bags.update({b.id: b for b in bags})
        for person in people:
            self._full_view[person.id] = self._full_view.get(person.id, 0) + self._in_full_view(person, people)
            at, before = feet(person.box), self._before.get(person.id)
            self._before[person.id] = at
            if before is None or person.id in self._done:
                continue
            way = self._crossing(before, at)
            if way == self.inward:
                self._crossed.setdefault(person.id, (t, person))
            elif way:
                self._crossed.pop(person.id, None)  # turned round
        results, here, known = [], {p.id for p in people}, list(known)
        for id, (when, person) in list(self._crossed.items()):
            if t - when >= config.DOOR_WAIT or (id not in here and t - person.last > 0.25):
                del self._crossed[id]
                self._done.add(id)
                result = self._recognise(person, known)
                results.append(result)
                if result.sure:
                    known = [k for k in known if k.passenger != result.passenger]
        return results

    # ----- the line -----
    def _side(self, p: Point) -> float:
        (ax, ay), (bx, by) = self.line
        return (bx - ax) * (p[1] - ay) - (by - ay) * (p[0] - ax)  # above 0 on the right, seen in the picture

    def _crossing(self, before: Point, now: Point) -> int:
        """1 for left to right, -1 for right to left, 0 for no crossing of the line itself."""
        a, b = self._side(before), self._side(now)
        if a == b or (a > 0) == (b > 0):
            return 0
        k = a / (a - b)
        hit = np.array(before) + k * (np.array(now) - np.array(before))
        start, along = np.array(self.line[0]), np.array(self.line[1]) - np.array(self.line[0])
        place = float((hit - start) @ along / (along @ along))
        return (1 if b > 0 else -1) if -0.25 <= place <= 1.25 else 0

    @staticmethod
    def _in_full_view(person: Track, people: list[Track]) -> bool:
        """The person and the floor around their feet can be seen, so a suitcase would be too."""
        x0, y0, x1, y1 = person.box
        reach = 0.12 * (y1 - y0)
        if x0 - reach < 0 or x1 + reach > 1 or y0 < config.CLEAR_EDGE or y1 + reach > 1:
            return False
        covered = sum(shared(person.box, p.box) for p in people if p is not person)
        return covered <= 0.15 * area(person.box)

    # ----- who -----
    def _recognise(self, person: Track, known: list[Known]) -> DoorResult:
        nobody = DoorResult(person.id, None, False, [], [], [], [])
        if person.look is None or not known:
            return nobody
        first = sorted(known, key=lambda k: k.scanned_at)
        steps = max(1, len(first) - 1)
        scores = {k.passenger: similar(person.look, k.look) + config.DOOR_ORDER * (1 - i / steps) for i, k in enumerate(first)}
        order = sorted(first, key=lambda k: scores[k.passenger], reverse=True)
        best = scores[order[0].passenger]
        if best < config.DOOR_MAYBE:
            return nobody
        close = [k for k in order if best - scores[k.passenger] < config.DOOR_MARGIN and scores[k.passenger] >= config.DOOR_MAYBE]
        match = next((k for k in close if not k.taken), close[0])
        sure = bool(best >= config.DOOR_MIN and len(close) == 1 and not match.taken)
        seen, hidden, conflicts = self._compare_bags(person, match, known)
        return DoorResult(person.id, match.passenger, sure, [] if sure else [k.passenger for k in close],
                          seen, hidden, conflicts if sure else [])

    # ----- their bags -----
    def _compare_bags(self, person: Track, match: Known, known: list[Known]):
        carried = [self._bags[x.bag] for x in self._links.values()
                   if x.owner == person.id and self._bags.get(x.bag) and self._bags[x.bag].look is not None]
        seen, conflicts, left = [], [], {b.id: b for b in match.bags}
        pairs = sorted(((similar(c.look, b.look), c.id, b.id) for c in carried for b in match.bags if self._same_type(c, b)),
                       reverse=True)
        found = set()
        for alike, c, b in pairs:
            if alike >= config.DOOR_BAG_MIN and c not in found and b in left:
                found.add(c)
                seen.append(b)
                del left[b]
        for c in carried:
            if c.id in found or not self._links[c.id].sure:
                continue
            others = [(similar(c.look, b.look), b.id) for k in known if k is not match for b in k.bags if self._same_type(c, b)]
            alike, other = max(others, default=(0, None))
            own_alike, own = max(((similar(c.look, b.look), b.id) for b in left.values() if self._same_type(c, b)), default=(0, None))
            if alike >= config.DOOR_BAG_MIN and alike - own_alike >= config.DOOR_MARGIN:
                conflicts.append(("with_someone_else", other))
            elif own_alike >= config.DOOR_BAG_MAYBE:  # one question, rather than one bag missing and another too many
                conflicts.append(("looks_different", own))
                del left[own]
            else:
                conflicts.append(("with_someone_else", other) if alike >= config.DOOR_BAG_MIN else ("extra_bag", f"door-{c.id}"))
        hidden = []
        for b in left.values():
            if b.label in ON_THE_FLOOR and self._full_view.get(person.id, 0) >= config.DOOR_FULL_VIEW:
                conflicts.append(("suitcase_missing", b.id))
            else:
                hidden.append(b.id)
        return seen, hidden, conflicts

    @staticmethod
    def _same_type(c: Track, b: KnownBag) -> bool:
        return (c.label in ON_THE_FLOOR) == (b.label in ON_THE_FLOOR)
