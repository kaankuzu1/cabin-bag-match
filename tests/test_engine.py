import time

import numpy as np
import pytest
from walk import STEP, Walk, seen, times

from cabinmatch.engine import FINISHED, Engine, _View
from cabinmatch.events import BagLinked, BagSeen, DoorSeen, Left, Scanned, ViewState
from cabinmatch.record import Record
from cabinmatch.setup import Setup, ViewSetup
from cabinmatch.types import Detection, Frame

GATE = ViewSetup("gate", "gate.mp4", scanner=(0.4, 0.7, 0.6, 0.9), staff=(0.7, 0.1, 0.95, 0.4))
DOOR = ViewSetup("door", "door.mp4", door_line=((0.6, 0.5), (0.6, 1.0)), inward="left")
CHECKS = np.repeat((((np.indices((360, 640)) // 2).sum(0) % 2) * 255).astype(np.uint8)[..., None], 3, 2)
STYLES = {1: (1, 0, 0, 0), 2: (0, 1, 0, 0), 5: (0, 0, 1, 0), 6: (0, 0, 0, 1), 9: (1, 1, 1, 1)}


class Stage:
    """Plays walks: it is the detector, the appearance model and the video at once."""

    def __init__(self, *walks, slow=0.0):
        self.walks, self.slow, self.t = walks, slow, 0.0

    def detect(self, image):
        time.sleep(self.slow)
        return [Detection(k.kind, k.label, k.box, 0.9) for k in seen(self.walks, self.t)]

    def of(self, image, box, kind="person"):
        middle = (box[0] + box[2]) / 2
        near = min(seen(self.walks, self.t), key=lambda k: (k.kind != kind, abs((k.box[0] + k.box[2]) / 2 - middle)))
        v = np.array(STYLES[near.id], np.float32)
        return v / np.linalg.norm(v)


class FakeSource:
    def __init__(self, view, stage=None, length=99.0, fails=False):
        self.view, self.stage, self.length, self.fails = view, stage, length, fails
        self.message, self.began, self.stopped = "This video couldn't be opened." if fails else "", None, False

    @property
    def state(self):
        if self.fails or self.began is None:
            return "failed" if self.fails else "ready"
        return "playing" if time.monotonic() - self.began < self.length else "finished"

    def start(self, began):
        self.began = began

    def stop(self):
        self.stopped = True

    def at(self, t):
        return Frame(self.view, t, CHECKS) if t >= 0 else None

    def latest(self):
        t = round((time.monotonic() - self.began) / 0.05) * 0.05
        self.stage.t = t
        return Frame(self.view, t, CHECKS)


def stops_at_scanner(start):
    return lambda t: 0.5 + 0.15 * min(0, t - start - 2) + 0.15 * max(0, t - start - 4)


def passenger(id, start, bag=None):
    p = Walk(id, "person", stops_at_scanner(start), start=start, end=start + 6.5)
    return [p] + ([Walk(bag, "bag", lambda t: p.x(t) - 0.06, p.y, start=p.start, end=p.end)] if bag else [])


def play(view, stage, known=list, until=12.0, record=None):
    out = []
    for t in times(0, until):
        stage.t = t
        events = view.analyse(Frame(view.role, t, CHECKS), stage, known)
        for e in events:
            if record:
                record.apply(e)
        out += events
    return out


def test_a_full_walk_from_ticket_check_to_door(tmp_path):
    record = Record(tmp_path / "s", Setup("T", [GATE, DOOR], "invented"))
    gate = Stage(*passenger(1, 0, bag=5), *passenger(2, 5))
    events = play(_View(GATE, "invented", None, gate), gate, record=record)
    scans = [e for e in events if isinstance(e, Scanned) and e.passenger]
    assert [e.passenger for e in scans] == ["p1", "p2"] and [e.t for e in events if not isinstance(e, Left)] == sorted(
        e.t for e in events if not isinstance(e, Left))
    assert any(isinstance(e, BagSeen) for e in events) and any(isinstance(e, BagLinked) and e.sure for e in events)

    ana = Walk(1, "person", lambda t: 0.2 + 0.2 * t, end=3.4)
    bag = Walk(5, "bag", lambda t: ana.x(t) - 0.06, end=3.4)
    ben = Walk(2, "person", lambda t: 0.2 + 0.2 * (t - 5), start=5, end=8.4)
    door = Stage(ben, ana, bag)
    results = [e.result for e in play(_View(DOOR, "invented", None, door), door, record.known, record=record) if isinstance(e, DoorSeen)]
    assert [(r.passenger, r.sure, r.conflicts) for r in results] == [("p1", True, []), ("p2", True, [])]
    snapshot = record.snapshot()
    assert [p["status"] for p in snapshot["passengers"][:3]] == ["boarded", "boarded", "expected"]
    assert len(snapshot["bags"]) == 1 and snapshot["bags"][0]["owner"] == "p1" and snapshot["bags"][0]["at_door"] == "seen"
    assert snapshot["checks"] == [] and snapshot["bags"][0]["photo"]


def test_a_flicker_is_not_a_bag():
    steady = passenger(1, 0, bag=5)
    class Flicker(Stage):
        def detect(self, image):
            return [d for d in super().detect(image) if d.kind == "person" or round(self.t / STEP) % 4 == 0]
    stage = Flicker(*steady)
    assert not any(isinstance(e, (BagSeen, BagLinked)) for e in play(_View(GATE, "invented", None, stage), stage))


def test_the_same_kind_of_bag_later_at_the_door_is_another_bag(tmp_path):
    """Two people with bags that look exactly alike, the second one soon after the first."""
    def walks(first, second, x):
        out = []
        for id, start in ((1, first), (2, second)):
            p = Walk(id, "person", x(start), start=start, end=start + 3.4)
            out += [p, Walk(5, "bag", lambda t, p=p: p.x(t) - 0.06, start=start, end=start + 3.4)]
        return out
    stage = Stage(*walks(0, 5, lambda s: lambda t: 0.2 + 0.2 * (t - s)))
    view = _View(DOOR, "invented", None, stage)
    play(view, stage)
    assert len([k for k in view.tracker.tracks.values() if k.kind == "bag"]) == 2


def test_staff_never_become_passengers_or_owners():
    agent = Walk(9, "person", lambda t: 0.82, lambda t: 0.38, size=(0.06, 0.2))
    stage = Stage(agent, *passenger(1, 0, bag=5))
    view = _View(GATE, "invented", None, stage)
    events = play(view, stage, until=7)
    staff = next(view.id(k.id) for k in view.tracker.tracks.values() if k.box[1] < 0.3)
    assert staff not in {getattr(e, "person", None) for e in events if isinstance(e, Scanned)}
    assert staff not in {x for e in events if isinstance(e, BagLinked) for x in (e.owner, e.runner_up)}


def test_someone_in_the_doorway_when_the_video_ends_still_boards(tmp_path):
    ana = Walk(1, "person", lambda t: 0.2 + 0.2 * t)
    stage = Stage(ana)
    from cabinmatch.door import Known
    known = lambda: [Known("p1", np.array([1, 0, 0, 0], np.float32), 1.0)]
    view = _View(DOOR, "invented", None, stage)
    assert not any(isinstance(e, DoorSeen) for e in play(view, stage, known, until=2.25))
    assert [e.result.passenger for e in view.finish(known) if isinstance(e, DoorSeen)] == ["p1"]


@pytest.fixture
def engine():
    made = []

    def make(sources, stage, setup=Setup("T", [GATE, DOOR], "invented")):
        events = []
        made.append(Engine(setup, sources, stage, stage, events.append))
        made[-1].start()
        return made[-1], events
    yield make
    for e in made:
        e.stop()


def test_a_failed_view_leaves_the_other_running(engine):
    stage = Stage(Walk(1, "person", lambda t: 0.5))
    e, events = engine([FakeSource("gate", stage), FakeSource("door", fails=True)], stage)
    time.sleep(1.6)
    assert ViewState(0, "door", "failed", "This video couldn't be opened.") in events
    assert any(isinstance(x, Scanned) for x in events) and e.picture("gate") and e.picture("door") is None


def test_a_picture_that_goes_wrong_does_not_end_the_session(engine, capsys):
    stage = Stage(Walk(1, "person", lambda t: 0.5))
    right, wrong = stage.detect, [True] * 3
    stage.detect = lambda image: (_ for _ in ()).throw(RuntimeError("no memory")) if wrong and wrong.pop() else right(image)
    e, events = engine([FakeSource("gate", stage), FakeSource("door", fails=True)], stage)
    time.sleep(1.8)
    assert any(isinstance(x, Scanned) for x in events) and "no memory" in capsys.readouterr().err


def test_a_slow_detector_skips_pictures_and_keeps_up(engine):
    stage = Stage(Walk(1, "person", lambda t: 0.5), slow=0.2)
    source = FakeSource("gate", stage)
    e, _ = engine([source, FakeSource("door", fails=True)], stage)
    time.sleep(1.5)
    analysed = list(e.history()["gate"][1])
    assert len(analysed) <= 9 and time.monotonic() - source.began - analysed[-1] < 0.5
    assert 3 < e.stats()["gate"] < 6


def test_finished_view_says_so(engine):
    stage = Stage(Walk(1, "person", lambda t: 0.5))
    _, events = engine([FakeSource("gate", stage, length=0.5), FakeSource("door", fails=True)], stage)
    time.sleep(0.8)
    last = events[-1]
    assert (last.view, last.state, last.message) == ("gate", "finished", FINISHED)
    assert isinstance(events[-2], Left)


def sharp(part):
    return np.abs(np.diff(part.astype(int), axis=1)).mean()


def head_of(jpeg, box):
    import io
    from PIL import Image
    image = np.asarray(Image.open(io.BytesIO(jpeg)).convert("L"))
    h, w = image.shape
    x0, y0, x1, _ = box
    return image[int((y0 + 0.02) * h):int((y0 + 0.08) * h), int((x0 + 0.015) * w):int((x1 - 0.015) * w)]


def test_heads_are_blurred_even_where_the_person_was_missed():
    person = Walk(1, "person", lambda t: 0.5)
    stage = Stage(person)
    view = _View(GATE, "invented", None, stage)
    play(view, stage, until=1)
    stage.walks = ()  # not found for a moment
    for i in range(1, 4):
        stage.t = 1 + i * STEP
        view.analyse(Frame("gate", stage.t, CHECKS), stage, list)
    for t in (0.5, 0.56, 1.0, 1.06, 1.25):
        assert sharp(head_of(view.picture(Frame("gate", t, CHECKS), {}), person.track.boxes[1.0])) < 12, t
    assert sharp(head_of(view.picture(Frame("gate", 0.5, CHECKS), {}), (0.1, 0.3, 0.2, 0.6))) > 60


def test_the_head_of_someone_coming_into_view_is_blurred():
    """First only an arm low in the picture is found, a moment later the whole person. The head shows in between."""
    view = _View(GATE, "invented", None, None)
    arm, person = (0.0, 0.8, 0.12, 1.0), (0.0, 0.2, 0.2, 1.0)
    view.seen.extend([(1.0, {1: ("person", arm)}), (1.1, {1: ("person", person)}), (1.2, {1: ("person", person)})])
    for t in (0.9, 1.0, 1.03, 1.07):
        assert sharp(head_of(view.picture(Frame("gate", t, CHECKS), {}), person)) < 12, t


def test_the_true_answers_are_never_opened(monkeypatch):
    import builtins
    import pathlib
    opened = []
    for module, name in ((builtins, "open"), (pathlib.Path, "open"), (pathlib.Path, "read_text")):
        real = getattr(module, name)
        monkeypatch.setattr(module, name, lambda *a, _real=real, **k: (opened.append(str(a[0])), _real(*a, **k))[1])
    stage = Stage(*passenger(1, 0, bag=5))
    play(_View(GATE, "invented", None, stage), stage, until=6)
    assert opened and not any("truth" in p for p in opened)
