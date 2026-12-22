"""Shapes passed between the parts of the pipeline."""
from dataclasses import dataclass, field
from typing import Literal, Protocol

import numpy as np

Box = tuple[float, float, float, float]  # x0, y0, x1, y1 as fractions of the picture
Point = tuple[float, float]


@dataclass(frozen=True)
class Frame:
    view: str
    t: float
    image: np.ndarray  # RGB uint8


@dataclass(frozen=True)
class Detection:
    kind: Literal["person", "bag"]
    label: str
    box: Box
    score: float


class Detector(Protocol):
    def detect(self, image: np.ndarray) -> list[Detection]: ...


@dataclass
class Track:
    """One person or bag in one view, followed over time."""

    id: int
    kind: str
    label: str
    boxes: dict[float, Box] = field(default_factory=dict)  # by time
    look: np.ndarray | None = None  # average over clear views
    photo_box: Box | None = None  # bags only: where and when it was seen best
    photo_at: float = 0
    color: str = ""
    first: float = 0
    last: float = 0
    unsure_same_as: int | None = None  # may be this earlier track, seen again

    @property
    def box(self) -> Box:
        return self.boxes[self.last]
