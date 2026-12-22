"""Everything the vision side tells the rest of the program. Times are seconds since the session began.

People and bags have ids like "gate-4": the view, and the number of the track in it. The same event may be sent
again for the same id when something is known better.
"""
from dataclasses import dataclass

import numpy as np

from cabinmatch.door import DoorResult


@dataclass(frozen=True)
class Scanned:
    t: float
    person: str
    passenger: str | None  # None when the passenger list has run out
    look: np.ndarray | None = None


@dataclass(frozen=True)
class Left:
    """Someone walked out of view."""

    t: float
    person: str


@dataclass(frozen=True)
class BagSeen:
    t: float
    bag: str
    label: str
    color: str
    look: np.ndarray | None = None
    photo: np.ndarray | None = None  # with every head blurred; None when it hasn't changed


@dataclass(frozen=True)
class BagLinked:
    t: float
    bag: str
    owner: str | None
    runner_up: str | None
    sure: bool


@dataclass(frozen=True)
class BagsJoined:
    t: float
    kept: str
    joined: str
    sure: bool | None  # None: no longer thought to be one bag


@dataclass(frozen=True)
class DoorSeen:
    t: float
    person: str
    result: DoorResult


@dataclass(frozen=True)
class SamePerson:
    """`person` may be `other`, seen again."""

    t: float
    person: str
    other: str


@dataclass(frozen=True)
class ViewState:
    t: float
    view: str
    state: str
    message: str


Event = Scanned | Left | BagSeen | BagLinked | BagsJoined | DoorSeen | SamePerson | ViewState
