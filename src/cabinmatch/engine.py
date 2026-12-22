"""The live session: looks at the newest pictures of every view and reports what happens as events."""
import threading
import time
import traceback
from collections import deque
from collections.abc import Callable

import numpy as np

from cabinmatch import config, overlay
from cabinmatch.appearance import Looks, crop
from cabinmatch.door import DoorDesk, Known
from cabinmatch.events import BagLinked, BagSeen, BagsJoined, DoorSeen, Event, Left, SamePerson, Scanned, ViewState
from cabinmatch.linking import BagLinker
from cabinmatch.privacy import blur_heads
from cabinmatch.scan import ScanDesk, load_passengers
from cabinmatch.setup import Setup, ViewSetup
from cabinmatch.sources import Source
from cabinmatch.tracker import Tracker
from cabinmatch.types import Box, Detector, Frame, Track

FINISHED = "The recording has ended."
BROKEN = "Finding people and bags stopped working in this view. Close the app and open it again."
FAILURES = 5  # pictures in a row that couldn't be analysed before a view is given up


def grown(b: Box, share: float) -> Box:
    dx, dy = (b[2] - b[0]) * share / 2, (b[3] - b[1]) * share / 2
    return b[0] - dx, b[1] - dy, b[2] + dx, b[3] + dy


class _View:
    """One camera: from pictures to events, and back to pictures with outlines."""

    def __init__(self, setup: ViewSetup, labels: str, source: Source, looks: Looks):
        self.role, self.source = setup.role, source
        self.tracker, self.linker = Tracker(setup.role, looks), BagLinker()
        self.scan = ScanDesk(setup.scanner, setup.staff, load_passengers(labels=labels)) if setup.role == "gate" else None
        self.door = DoorDesk(setup.door_line, setup.inward) if setup.role == "door" else None
        self.state, self.last, self.failures = "", -1.0, 0
        self.seen: deque = deque(maxlen=40)  # (t, {id: (kind, box)}) of the last analysed pictures, for showing
        self.links: dict[int, int | None] = {}
        self.times: list[float] = []
        self._sent: dict[tuple[str, int], tuple[float, tuple]] = {}
        self._photos: dict[int, np.ndarray] = {}  # not reported yet
        self._joined: dict[tuple[int, int], bool] = {}
        self._gone: set[int] = set()
        self._same: set[int] = set()
        self._bags: set[int] = set()  # certainly bags

    def id(self, track: int | None) -> str | None:
        return None if track is None else f"{self.role}-{track}"

    # ----- analysing -----
    def analyse(self, frame: Frame, detector: Detector, known: Callable[[], list[Known]]) -> list[Event]:
        t = frame.t
        self.linker.aspect = frame.image.shape[1] / frame.image.shape[0]
        now = self.tracker.update(frame, detector.detect(frame.image))
        self.seen.append((t, {k.id: (k.kind, k.box) for k in now}))
        self.last = t
        self.times.append(t)
        people = [k for k in now if k.kind == "person" and self.tracker.settled(k, t)]
        bags = [k for k in now if k.kind == "bag" and self.tracker.settled(k, t) and self._steady(k, t)]
        out: list[Event] = []
        if self.scan:
            for track, passenger in self.scan.update(t, people):
                look = self.tracker.tracks[track].look
                out.append(Scanned(t, self.id(track), passenger and passenger.id, look))
                self._sent["person", track] = t, (id(look),)
            people = [p for p in people if not self.scan.is_staff(p.id)]
            for p in people:  # a better look at someone already scanned
                if ("person", p.id) in self._sent and self._news("person", p.id, t, (id(p.look),)):
                    out.append(Scanned(t, self.id(p.id), None, p.look))
        self._take_photos(frame, now)
        for bag in bags:
            out += self._bag_news(t, bag)
        links = self.linker.update(t, people, bags)
        for x in links:
            self.links[x.bag] = x.owner
            out.append(BagLinked(t, self.id(x.bag), self.id(x.owner), self.id(x.runner_up), x.sure))
        out += self._joins(t)
        for p in people:
            if p.unsure_same_as is not None and p.id not in self._same:
                self._same.add(p.id)
                out.append(SamePerson(t, self.id(p.id), self.id(p.unsure_same_as)))
        if self.door:
            out += self._boarding(t, self.door.update(t, people, bags, links, known()))
        return out + self._leaving(t)

    def _steady(self, bag: Track, t: float) -> bool:
        """Whether this really is a bag, not something taken for one now and then. Once it is, it stays one."""
        if bag.id not in self._bags:
            times = [x for x in self.times[-60:] if t - x < 1]
            found = sum(x in bag.boxes for x in times)
            if len(bag.boxes) >= config.BAG_PICTURES and found >= config.BAG_STEADY * len(times):
                self._bags.add(bag.id)
        return bag.id in self._bags

    def finish(self, known: Callable[[], list[Known]]) -> list[Event]:
        """The video is over: whoever was about to be recognised or to leave does so now."""
        t = self.last + config.GONE + 0.1
        boarding = self._boarding(t, self.door.update(t, [], [], [], known())) if self.door else []
        return boarding + self._leaving(t)

    def _news(self, kind: str, track: int, t: float, what: tuple) -> bool:
        """Whether this should be reported: it changed, and the last report wasn't just now."""
        when, before = self._sent.get((kind, track), (-config.RESEND, ()))
        if what == before or t - when < config.RESEND:
            return False
        self._sent[kind, track] = t, what
        return True

    def _take_photos(self, frame: Frame, now: list[Track]) -> None:
        """Blurred photos of the bags that have never been seen better than in this picture."""
        fresh = [k for k in now if k.photo_box and k.photo_at == frame.t]
        if fresh:
            blurred = blur_heads(frame.image, self._heads(frame.t))
            for bag in fresh:
                self._photos[bag.id] = crop(blurred, bag.photo_box, margin=0.06).copy()

    def _bag_news(self, t: float, bag: Track) -> list[Event]:
        color = self.tracker.color([bag.id, *(b for (a, b), sure in self._joined.items() if sure and a == bag.id)])
        if not self._news("bag", bag.id, t, (bag.label, color, id(bag.look), bag.photo_at)):
            return []
        return [BagSeen(t, self.id(bag.id), bag.label, color, bag.look, self._photos.pop(bag.id, None))]

    def _joins(self, t: float) -> list[Event]:
        now = {(kept, joined): sure for kept, joined, sure in self.linker.same_bag()}
        out = [BagsJoined(t, self.id(a), self.id(b), None) for a, b in self._joined if (a, b) not in now]
        out += [BagsJoined(t, self.id(a), self.id(b), sure) for (a, b), sure in now.items() if self._joined.get((a, b)) != sure]
        self._joined = now
        for kept in {a for (a, _), sure in now.items() if sure}:  # its later pieces may show its colour better
            if kept in self.tracker.tracks:
                out += self._bag_news(t, self.tracker.tracks[kept])
        return out

    def _boarding(self, t: float, results) -> list[Event]:
        out = []
        for r in results:
            for reason, bag in r.conflicts:
                if reason == "extra_bag":  # not on the record yet, so describe it first
                    b = self.tracker.tracks[int(bag.removeprefix("door-"))]
                    out.append(BagSeen(t, bag, b.label, b.color, b.look, self._photos.get(b.id)))
            out.append(DoorSeen(t, self.id(r.track), r))
            # These bags are aboard. One that looks the same and comes later is another one.
            self.tracker.closed.update(bag for bag, owner in self.links.items() if owner == r.track)
        return out

    def _leaving(self, t: float) -> list[Event]:
        out = []
        for k in self.tracker.tracks.values():
            if k.kind != "person":
                continue
            if t - k.last >= config.GONE and k.id not in self._gone and self.tracker.settled(k, k.last):
                self._gone.add(k.id)
                out.append(Left(k.last, self.id(k.id)))
            elif t - k.last < config.GONE:
                self._gone.discard(k.id)
        return out

    # ----- showing -----
    def _heads(self, t: float) -> list[Box]:
        """Where people are at time t, with room to spare where they weren't found just before and after."""
        near = [s for s in list(self.seen) if abs(s[0] - t) <= config.BLUR_NEARBY]
        between = self._between(t)
        out = [box for kind, box in between.values() if kind == "person"]
        nearest: dict[int, Box] = {}
        around: dict[int, list[Box]] = {}
        for when, tracks in sorted(near, key=lambda s: -abs(s[0] - t)):
            people = {k: box for k, (kind, box) in tracks.items() if kind == "person"}
            nearest.update(people)
            if abs(when - t) <= config.BLUR_AROUND:
                for k, box in people.items():
                    around.setdefault(k, []).append(box)
        out += [grown(box, config.BLUR_GROWN) for k, box in nearest.items() if k not in between]
        for boxes in around.values():
            x0, y0, x1, y1 = zip(*boxes)
            tall = [b - a for a, b in zip(y0, y1)]
            if max(tall) - min(tall) > config.BLUR_CHANGE * max(tall):
                out.append((min(x0), min(y0), max(x1), max(y1)))
        return out

    def _between(self, t: float) -> dict[int, tuple[str, Box]]:
        """Everything found both just before and just after time t, at its place in between."""
        seen = list(self.seen)
        before = next((s for s in reversed(seen) if s[0] <= t), None)
        after = next((s for s in seen if s[0] >= t), None)
        if not before or not after:
            return {}
        k = (t - before[0]) / (after[0] - before[0]) if after[0] > before[0] else 0
        return {id: (kind, tuple(a + k * (b - a) for a, b in zip(box, after[1][id][1])))
                for id, (kind, box) in before[1].items() if id in after[1]}

    def picture(self, frame: Frame, tags: dict[str, tuple[str, bool]]) -> bytes:
        image = overlay.smaller(frame.image)
        image = blur_heads(image, self._heads(frame.t))
        tracks, people, bags = self._between(frame.t), [], []
        for k, (kind, box) in tracks.items():
            text, check = tags.get(self.id(k), ("", False))
            if kind == "person":
                color = overlay.CHECK if check else overlay.PERSON
                if self.scan and self.scan.is_staff(k):
                    text, color = "Staff", overlay.OTHER
                elif self.scan and not text:
                    text, color = "No ticket yet", overlay.OTHER
                people.append(overlay.Outline(box, text, color))
            else:
                carrier = tracks.get(self.links.get(k), (None, None))[1]
                bags.append(overlay.Outline(box, "", overlay.CHECK if check else overlay.BAG, carrier))
        return overlay.jpeg(overlay.draw(image, people, bags))


class Engine:
    def __init__(self, setup: Setup, sources: list[Source], detector: Detector, looks: Looks, emit: Callable[[Event], None],
                 known: Callable[[], list[Known]] = list, tags: Callable[[], dict[str, tuple[str, bool]]] = dict):
        self._detector, self._emit, self._known, self._tags = detector, emit, known, tags
        self._views = {v.role: _View(v, setup.labels, s, looks) for v, s in zip(setup.views, sources)}
        self._stop, self._thread = threading.Event(), None
        self._began: float | None = None
        self._shown: dict[str, tuple[tuple, bytes]] = {}

    def start(self) -> None:
        self._began = time.monotonic()
        for v in self._views.values():
            v.source.start(self._began)
        self._thread = threading.Thread(target=self._run, name="analysis", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)
        for v in self._views.values():
            v.source.stop()

    def _run(self) -> None:
        while not self._stop.is_set():
            worked = False
            for v in self._views.values():  # taking turns, always the newest picture
                worked |= self._look(v)
            if not worked:
                self._stop.wait(0.005)

    def _look(self, v: _View) -> bool:
        state, message = ("failed", BROKEN) if v.failures >= FAILURES else (v.source.state, v.source.message)
        frame = v.source.latest() if state == "playing" else None
        if state != v.state:
            if state in ("finished", "failed") and v.last >= 0:
                self._send(v.finish(self._known))
            v.state = state
            self._emit(ViewState(max(v.last, 0), v.role, state, FINISHED if state == "finished" else message))
        if frame is None or frame.t <= v.last:
            return False
        try:
            self._send(v.analyse(frame, self._detector, self._known))
            v.failures = 0
        except Exception:  # one picture that goes wrong mustn't end the session
            traceback.print_exc()
            v.failures, v.last = v.failures + 1, frame.t
        return True

    def _send(self, events: list[Event]) -> None:
        for e in events:
            self._emit(e)

    # ----- for the screen and for scoring -----
    def picture(self, view: str) -> bytes | None:
        """The picture on show, as a JPEG. None until the first one is ready.

        Only pictures up to the last analysed one are shown: later ones may hold a head that isn't known yet.
        """
        v = self._views[view]
        if self._began is None or not v.seen:
            return None
        frame = v.source.at(min(time.monotonic() - self._began - config.SHOWN_BEHIND, v.seen[-1][0]))
        tags = self._tags()
        key = (frame and frame.t, hash(frozenset(tags.items())))
        before = self._shown.get(view)
        if frame is None or frame.t < v.seen[0][0] or (before and before[0] == key):
            return before and before[1]
        self._shown[view] = key, v.picture(frame, tags)
        return self._shown[view][1]

    def history(self) -> dict[str, dict[int, dict[float, Box]]]:
        return {role: {k.id: dict(k.boxes) for k in v.tracker.tracks.values()} for role, v in self._views.items()}

    def stats(self) -> dict[str, float]:
        """Analysed pictures per second in each view."""
        return {role: round((len(v.times) - 1) / (v.times[-1] - v.times[0]), 1) if len(v.times) > 1 else 0.0
                for role, v in self._views.items()}
