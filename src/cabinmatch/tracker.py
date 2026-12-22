"""Follows people and bags from picture to picture in one view."""
from collections import Counter

import numpy as np
from scipy.optimize import linear_sum_assignment

from cabinmatch import config
from cabinmatch.appearance import Looks, color_name, similar
from cabinmatch.privacy import head_area
from cabinmatch.types import Box, Detection, Frame, Track

FAR = 1e3


def area(b: Box) -> float:
    return max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])


def shared(a: Box, b: Box) -> float:
    return area((max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])))


def overlap(a: Box, b: Box) -> float:
    both = shared(a, b)
    return both / (area(a) + area(b) - both) if both else 0.0


def center(b: Box) -> np.ndarray:
    return np.array([(b[0] + b[2]) / 2, (b[1] + b[3]) / 2])


def _foot(b: Box) -> np.ndarray:
    """The middle of the lower edge."""
    return np.array([(b[0] + b[2]) / 2, b[3]])


def inside_picture(b: Box) -> bool:
    e = config.CLEAR_EDGE
    return b[0] > e and b[1] > e and b[2] < 1 - e and b[3] < 1 - e


def reachable(old: Track, new: Track) -> bool:
    """Nobody crosses the picture in a moment: allow about two body heights a second."""
    start = new.boxes[new.first]
    size = max(old.box[3] - old.box[1], start[3] - start[1])
    return np.linalg.norm(center(old.box) - center(start)) <= size * (0.5 + 2 * (new.first - old.last))


class _Memory:
    """What the tracker needs to know about a track besides the track itself."""

    def __init__(self):
        self.speed = np.zeros(2)
        self.labels: Counter = Counter()
        self.colors: Counter = Counter()
        self.looked = -FAR
        self.looks = 0
        self.photo_size = 0.0
        self.perhaps: Track | None = None  # an earlier track this one resembles


class Tracker:
    def __init__(self, view: str, looks: Looks):
        self.view, self.looks = view, looks
        self.tracks: dict[int, Track] = {}
        self.closed: set[int] = set()  # tracks that can't come back
        self._memory: dict[int, _Memory] = {}
        self._next = 1

    def update(self, frame: Frame, found: list[Detection]) -> list[Track]:
        """Tracks seen in this picture.

        A track that isn't settled yet may still turn out to be an earlier one and change its id.
        """
        seen = []
        for kind in ("person", "bag"):
            here = [d for d in found if d.kind == kind]
            seen += self._follow(frame, kind, here)
        height, width = frame.image.shape[:2]
        heads = [(x0 / width, y0 / height, x1 / width, y1 / height)
                 for x0, y0, x1, y1 in (head_area(d.box, (height, width)) for d in found if d.kind == "person")]
        for track, detection in seen:
            self._look(frame, track, [d for _, d in seen if d is not detection and d.kind == track.kind], heads)
        return self._rejoin(frame, [track for track, _ in seen])

    @staticmethod
    def settled(track: Track, t: float) -> bool:
        return track.look is not None or t - track.first > config.SETTLE

    def color(self, pieces: list[int]) -> str:
        """The colour that these pieces of one bag had most often."""
        seen = sum((self._memory[k].colors for k in pieces if k in self._memory), Counter())
        return seen.most_common(1)[0][0] if seen else ""

    # ----- place -----
    def _expected(self, track: Track, t: float) -> Box:
        ahead = min(t - track.last, 0.5)
        dx, dy = self._memory[track.id].speed * ahead
        x0, y0, x1, y1 = track.box
        return x0 + dx, y0 + dy, x1 + dx, y1 + dy

    def _follow(self, frame: Frame, kind: str, found: list[Detection]) -> list[tuple[Track, Detection]]:
        alive = [k for k in self.tracks.values() if k.kind == kind and frame.t - k.last <= config.KEEP_LOST]
        pairs, taken = [], set()
        if alive and found:
            cost = np.array([[self._cost(self._expected(k, frame.t), d, frame.t - k.last) for d in found] for k in alive])
            for i, j in zip(*linear_sum_assignment(cost)):
                if cost[i, j] < FAR:
                    self._move(alive[i], found[j], frame.t)
                    pairs.append((alive[i], found[j]))
                    taken.add(j)
        for j, d in enumerate(found):
            if j not in taken and d.score >= config.NEW_TRACK_MIN:
                track = Track(self._next, kind, d.label, {frame.t: d.box}, first=frame.t, last=frame.t)
                self._next += 1
                self.tracks[track.id], self._memory[track.id] = track, _Memory()
                self._memory[track.id].labels[d.label] += d.score
                pairs.append((track, d))
        return pairs

    @staticmethod
    def _cost(expected: Box, d: Detection, gap: float) -> float:
        """0 for a perfect fit. Boxes that don't overlap may still fit when they are close for their size."""
        size = max(expected[2] - expected[0], expected[3] - expected[1], 0.02)
        away = float(np.linalg.norm(center(expected) - center(d.box))) / size
        fit = overlap(expected, d.box)
        if fit < 0.1 and away > 0.35 + 0.4 * gap:
            return FAR
        return 1 - fit + 0.5 * away

    def _move(self, track: Track, d: Detection, t: float) -> None:
        memory, before = self._memory[track.id], track.box
        if t > track.last:
            # Of the feet or wheels: the top of a box jumps when a handle or a head is found only now and then.
            speed = (_foot(d.box) - _foot(before)) / (t - track.last)
            memory.speed = 0.6 * memory.speed + 0.4 * speed if len(track.boxes) > 1 else speed
        track.boxes[t], track.last = d.box, t
        memory.labels[d.label] += d.score
        track.label = memory.labels.most_common(1)[0][0]

    # ----- appearance -----
    def _look(self, frame: Frame, track: Track, others: list[Detection], heads: list[Box]) -> None:
        memory = self._memory[track.id]
        covered = sum(shared(track.box, o.box) for o in others) / max(area(track.box), 1e-9)
        if not inside_picture(track.box) or covered > config.CLEAR_COVERED:
            return
        # Heads are blurred in the photo, and a blurred bag helps nobody: rather a small one that shows the bag.
        blurred = min(0.95, sum(shared(track.box, h) for h in heads) / max(area(track.box), 1e-9))
        size = area(track.box) * (1 - covered) * (1 - blurred) ** 3
        if track.kind == "bag" and size > memory.photo_size * 1.1:
            memory.photo_size, track.photo_box, track.photo_at = size, track.box, frame.t
        if frame.t - memory.looked < config.LOOK_EVERY:
            return
        memory.looked = frame.t
        look = self.looks.of(frame.image, track.box, track.kind)
        mixed = look if track.look is None else track.look * memory.looks + look
        memory.looks += 1
        track.look = mixed / np.linalg.norm(mixed)
        if track.kind == "bag":
            memory.colors[color_name(frame.image, track.box)] += 1
            track.color = memory.colors.most_common(1)[0][0]

    # ----- coming back -----
    def _rejoin(self, frame: Frame, seen: list[Track]) -> list[Track]:
        """A new track that looks like one lost a while ago continues it, or is marked as perhaps the same."""
        out = []
        for track in seen:
            memory = self._memory[track.id]
            if memory.looked == frame.t and memory.looks == 1:
                track = self._same_as_before(track, seen) or track
            elif memory.looked == frame.t and memory.perhaps and memory.looks <= config.REJOIN_LOOKS:
                if similar(track.look, memory.perhaps.look) < config.REJOIN_MAYBE:
                    memory.perhaps = None  # on a closer look, somebody else
                elif memory.looks == config.REJOIN_LOOKS:
                    track.unsure_same_as = memory.perhaps.id
            out.append(track)
        return out

    def _same_as_before(self, track: Track, seen: list[Track]) -> Track | None:
        gone = [k for k in self.tracks.values()
                if k.kind == track.kind and k.look is not None and k not in seen and k.id not in self.closed
                and k.last < track.first and track.first - k.last <= config.REJOIN_WITHIN and reachable(k, track)]
        ranked = sorted(((similar(track.look, k.look), k.id, k) for k in gone), reverse=True)
        if not ranked or ranked[0][0] < config.REJOIN_MAYBE:
            return None
        best, old = ranked[0][0], ranked[0][2]
        clear = len(ranked) == 1 or best - ranked[1][0] >= config.REJOIN_MARGIN
        if best < config.REJOIN_MIN or not clear or track.last - track.first > config.SETTLE:
            self._memory[track.id].perhaps = old
            return None
        mine, theirs = self._memory.pop(track.id), self._memory[old.id]
        del self.tracks[track.id]
        old.boxes.update(track.boxes)
        old.last = track.last
        weight = old.look * theirs.looks + track.look
        old.look = weight / np.linalg.norm(weight)
        theirs.looks += 1
        theirs.looked, theirs.speed = mine.looked, mine.speed
        theirs.labels.update(mine.labels)
        theirs.colors.update(mine.colors)
        if mine.photo_size > theirs.photo_size:
            theirs.photo_size = mine.photo_size
            old.photo_box, old.photo_at = track.photo_box, track.photo_at
        old.label = theirs.labels.most_common(1)[0][0]
        if theirs.colors:
            old.color = theirs.colors.most_common(1)[0][0]
        return old
