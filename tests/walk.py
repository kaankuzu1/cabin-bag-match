"""Made-up tracks: people and bags moving along straight lines, sampled 8 times a second."""
import numpy as np

from cabinmatch.types import Track

STEP = 0.125
RED, BLUE = np.array([1.0, 0, 0]), np.array([0, 1.0, 0])


class Walk:
    """x and y are the middle of the feet (or wheels) as functions of time."""

    def __init__(self, id, kind, x, y=lambda t: 0.8, label=None, size=None, start=0.0, end=99.0, look=RED):
        self.track = Track(id, kind, label or ("person" if kind == "person" else "suitcase"), first=start, look=look)
        self.x, self.y, self.start, self.end = x, y, start, end
        self.w, self.h = size or ((0.09, 0.42) if kind == "person" else (0.05, 0.14))

    def at(self, t):
        if not self.start <= t <= self.end:
            return None
        x, y = self.x(t), self.y(t)
        self.track.boxes[t], self.track.last = (x - self.w / 2, y - self.h, x + self.w / 2, y), t
        return self.track


def times(start, end):
    return [i * STEP for i in range(round(start / STEP), round(end / STEP) + 1)]


def seen(walks, t):
    return [k for k in (w.at(t) for w in walks) if k]
