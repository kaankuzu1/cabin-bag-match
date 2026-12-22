"""Works out whose bag is whose, from many pictures: nearness, and moving together.

Each analysed picture in which the bag or a person near it moves gives every person near it a score from 0 to 1:
closeness x (0.6 + 0.4 x how well their movements agree). One picture never decides a link.
"""
from collections import defaultdict
from dataclasses import dataclass, field

import numpy as np

from cabinmatch import config
from cabinmatch.appearance import similar
from cabinmatch.types import Box, Track

MOVING = 0.12  # body heights a second
LOOK_BACK = 0.5  # seconds over which movement is measured


@dataclass(frozen=True)
class Link:
    bag: int
    owner: int | None
    runner_up: int | None
    sure: bool


@dataclass
class _Evidence:
    total: dict[int, float] = field(default_factory=lambda: defaultdict(float))
    recent: dict[int, float] = field(default_factory=lambda: defaultdict(float))
    resting: dict[int, float] = field(default_factory=lambda: defaultdict(float))
    pictures: int = 0  # with evidence
    recent_pictures: float = 0
    seen: int = 0
    last: float = 0
    link: Link | None = None


def ranked(scores: dict[int, float]) -> tuple[int | None, float, int | None, float]:
    """Best and second best, with their shares of the two together."""
    order = sorted(((s, who) for who, s in scores.items() if s > 0), reverse=True)
    if not order:
        return None, 0, None, 0
    if len(order) == 1:
        return order[0][1], 1, None, 0
    both = order[0][0] + order[1][0]
    return order[0][1], order[0][0] / both, order[1][1], order[1][0] / both


class BagLinker:
    def __init__(self, aspect: float = 16 / 9):
        self.aspect = aspect  # width of the picture divided by its height
        self._evidence: dict[int, _Evidence] = {}
        self._bags: dict[int, Track] = {}

    def update(self, t: float, people: list[Track], bags: list[Track]) -> list[Link]:
        """Links that changed."""
        changed = []
        for bag in bags:
            e = self._evidence.setdefault(bag.id, _Evidence(last=t))
            self._bags[bag.id] = bag
            self._add(e, t, bag, people)
            link = self._decide(bag.id, e)
            if link and link != e.link:
                e.link = link
                changed.append(link)
        return changed

    # ----- evidence -----
    def _add(self, e: _Evidence, t: float, bag: Track, people: list[Track]) -> None:
        e.seen += 1
        fade = 0.5 ** ((t - e.last) / (config.RECENT / 2))
        e.last = t
        for who in e.recent:
            e.recent[who] *= fade
        e.recent_pictures *= fade
        counted = False
        for person in people:
            close = self._closeness(bag, person)
            if close <= 0:
                continue
            height = person.box[3] - person.box[1]
            mine, theirs = self._speed(bag, t) / height, self._speed(person, t) / height
            fastest = max(np.linalg.norm(mine), np.linalg.norm(theirs))
            if fastest < MOVING:
                e.resting[person.id] += close
                continue
            together = 1 - min(1, np.linalg.norm(mine - theirs) / fastest)
            score = close * (0.6 + 0.4 * together)
            e.total[person.id] += score
            e.recent[person.id] += score
            counted = True
        e.pictures += counted
        e.recent_pictures += counted

    def _closeness(self, bag: Track, person: Track) -> float:
        """1 where the owner of such a bag would be, 0 from half the person's height away."""
        b, p = self._square(bag.box), self._square(person.box)
        height = p[3] - p[1]
        gap = np.hypot(max(0, b[0] - p[2], p[0] - b[2]), max(0, b[1] - p[3], p[1] - b[3]))
        touching = max(0, 1 - gap / (0.5 * height))
        if bag.label == "backpack":  # worn, so mostly inside the person's outline
            wide = max(0, min(b[2], p[2]) - max(b[0], p[0])) / max(b[2] - b[0], 1e-6)
            tall = max(0, min(b[3], p[3]) - max(b[1], p[1])) / max(b[3] - b[1], 1e-6)
            return touching * (0.4 + 0.6 * wide * tall)
        # On the floor, so nearness shows in where the wheels and the feet are.
        apart = np.hypot((b[0] + b[2] - p[0] - p[2]) / 2, 2 * (b[3] - p[3]))
        return touching * (0.4 + 0.6 * max(0, 1 - apart / (0.9 * height)))

    def _square(self, b: Box) -> Box:
        return b[0] * self.aspect, b[1], b[2] * self.aspect, b[3]

    def _speed(self, track: Track, t: float) -> np.ndarray:
        """Movement of the bottom of the box, in picture heights a second."""
        now = self._square(track.box)
        old_t = next((at for at in reversed(track.boxes) if t - at >= LOOK_BACK - 0.02), track.first)
        if t - old_t < 0.05 or t - old_t > 3 * LOOK_BACK:
            return np.zeros(2)
        old = self._square(track.boxes[old_t])
        return np.array([now[0] + now[2] - old[0] - old[2], 2 * (now[3] - old[3])]) / 2 / (t - old_t)

    # ----- decision -----
    @staticmethod
    def _decide(bag: int, e: _Evidence) -> Link | None:
        if e.pictures < config.LINK_PICTURES:
            if e.seen < config.LINK_PICTURES:
                return e.link
            # hardly moved: only the nearest person to go by
            near = {who: e.resting.get(who, 0) + e.total.get(who, 0) for who in {*e.resting, *e.total}}
            owner, _, second, share = ranked(near)
            return Link(bag, owner, second if share >= config.RUNNER_UP else None, False)
        owner, share, second, second_share = ranked(e.total)
        needed = config.LINK_KEEP if e.link and e.link.sure and e.link.owner == owner else config.LINK_SHARE
        sure = bool(share >= needed and e.total[owner] / e.pictures >= config.LINK_WEAK)
        runner_up = second if second_share >= config.RUNNER_UP else None
        latest, latest_share, *_ = ranked(e.recent)
        if latest not in (None, owner) and latest_share >= config.LINK_SHARE and e.recent_pictures >= 0.6 * config.LINK_PICTURES:
            sure, runner_up = False, latest  # it may have changed hands
        return Link(bag, owner, runner_up, sure)

    def same_bag(self) -> list[tuple[int, int, bool]]:
        """(kept, joined, sure): pieces of one bag whose tracking broke. Same owner, alike, never seen together."""
        out, joined = [], set()
        bags = sorted((b for b in self._bags.values() if b.look is not None), key=lambda b: (b.first, b.id))
        for i, later in enumerate(bags):
            for earlier in reversed(bags[:i]):
                if earlier.id in joined or earlier.last >= later.first:
                    continue
                a, b = self._evidence[earlier.id].link, self._evidence[later.id].link
                if not (a and b and a.owner is not None and a.owner == b.owner):
                    continue
                alike = similar(earlier.look, later.look)
                if alike >= config.SAME_BAG_MAYBE:
                    sure = bool(alike >= config.SAME_BAG_MIN)
                    out.append((earlier.id, later.id, sure))
                    if sure:
                        joined.add(later.id)
                    break
        return out
