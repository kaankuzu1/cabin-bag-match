import numpy as np
import pytest

from cabinmatch.appearance import similar
from cabinmatch.tracker import Tracker
from cabinmatch.types import Detection, Frame

STEP = 0.125
IMAGE = np.zeros((90, 160, 3), np.uint8)


class FakeLooks:
    """What something looks like is decided by the test: `now` maps a box's left edge to a look."""

    def __init__(self):
        self.now = lambda box: np.array([1.0, 0, 0])

    def of(self, image, box, kind="person"):
        v = self.now(box)
        return v / np.linalg.norm(v)


RED, BLUE = np.array([1.0, 0, 0]), np.array([0, 1.0, 0])


def person(x, y=0.3, w=0.1, h=0.4):
    return Detection("person", "person", (x, y, x + w, y + h), 0.9)


def bag(x, label="suitcase", score=0.8, w=0.06, h=0.12, y=0.5):
    return Detection("bag", label, (x, y, x + w, y + h), score)


@pytest.fixture
def tracker():
    return Tracker("gate", FakeLooks())


def run(tracker, pictures, start=0.0):
    """The ids seen in each picture, left to right."""
    out = []
    for i, found in enumerate(pictures):
        seen = tracker.update(Frame("gate", start + i * STEP, IMAGE), found)
        out.append([k.id for k in sorted(seen, key=lambda k: k.box[0])])
    return out


def test_crossing_people_keep_their_ids(tracker):
    ids = run(tracker, [[person(0.1 + 0.02 * i), person(0.7 - 0.02 * i, y=0.36)] for i in range(30)])
    assert ids[0] == [1, 2] and ids[-1] == [2, 1]
    assert len(tracker.tracks) == 2


def test_flicker_of_three_frames_keeps_id(tracker):
    ids = run(tracker, [[person(0.1 + 0.02 * i)] if i not in (5, 6, 7) else [] for i in range(15)])
    assert ids[-1] == [1]


def test_person_and_bag_on_the_same_spot_stay_apart(tracker):
    run(tracker, [[person(0.3), bag(0.32)] for _ in range(5)])
    assert [k.kind for k in tracker.tracks.values()] == ["person", "bag"]


def test_lost_two_seconds_and_back_rejoins_by_look(tracker):
    run(tracker, [[person(0.2)] for _ in range(10)])
    ids = run(tracker, [[person(0.45)] for _ in range(3)], start=3.2)
    assert ids[-1] == [1] and list(tracker.tracks) == [1]
    assert tracker.tracks[1].first == 0 and tracker.tracks[1].last == 3.2 + 2 * STEP


def test_someone_else_coming_later_is_a_new_track(tracker):
    run(tracker, [[person(0.2)] for _ in range(10)])
    tracker.looks.now = lambda box: BLUE
    run(tracker, [[person(0.45)] for _ in range(3)], start=3.2)
    assert list(tracker.tracks) == [1, 2] and tracker.tracks[2].unsure_same_as is None


def test_return_with_unclear_look_sets_unsure_same_as(tracker):
    run(tracker, [[person(0.2)] for _ in range(10)])
    unclear = RED + 1.2 * BLUE
    assert 0.55 < similar(RED, unclear / np.linalg.norm(unclear)) < 0.72
    tracker.looks.now = lambda box: unclear
    run(tracker, [[person(0.45)] for _ in range(20)], start=3.2)
    assert list(tracker.tracks) == [1, 2] and tracker.tracks[2].unsure_same_as == 1


def test_two_lookalikes_gone_is_unsure(tracker):
    run(tracker, [[person(0.2), person(0.5)] for _ in range(10)])
    run(tracker, [[person(0.4)] for _ in range(20)], start=3.2)
    assert tracker.tracks[3].unsure_same_as in (1, 2)


def test_resemblance_that_fades_is_dropped(tracker):
    run(tracker, [[person(0.2)] for _ in range(10)])
    tracker.looks.now = lambda box: RED + 1.2 * BLUE
    run(tracker, [[person(0.45)] for _ in range(3)], start=3.2)
    tracker.looks.now = lambda box: BLUE
    run(tracker, [[person(0.45)] for _ in range(20)], start=3.575)
    assert list(tracker.tracks) == [1, 2] and tracker.tracks[2].unsure_same_as is None


def test_nobody_jumps_across_the_picture(tracker):
    run(tracker, [[person(0.88)] for _ in range(10)])
    run(tracker, [[person(0.02, h=0.2)] for _ in range(3)], start=9 * STEP + 0.2)
    assert len(tracker.tracks) == 2 and tracker.tracks[2].unsure_same_as is None


def test_photo_is_largest_clear_view(tracker):
    run(tracker, [[bag(0.4)], [bag(0.42, w=0.1, h=0.2)], [bag(0.44, w=0.2, h=0.502)]])  # the last one leaves the picture
    k = tracker.tracks[1]
    assert k.photo_box == pytest.approx((0.42, 0.5, 0.52, 0.7)) and k.photo_at == STEP


def test_photo_shows_the_bag_rather_than_a_blurred_head(tracker):
    """Half in the picture, the person's whole upper body is blurred, and the backpack with it."""
    worn = Detection("bag", "backpack", (0.32, 0.36, 0.42, 0.52), 0.8)
    half = Detection("person", "person", (0.3, 0.3, 0.5, 0.6), 0.9)
    clear = Detection("bag", "backpack", (0.36, 0.40, 0.43, 0.52), 0.8)
    whole = Detection("person", "person", (0.34, 0.2, 0.47, 0.9), 0.9)
    for i, found in enumerate(([half, worn], [half, worn], [whole, clear])):
        tracker.update(Frame("gate", i * STEP, IMAGE), found)
    assert next(k for k in tracker.tracks.values() if k.kind == "bag").photo_box == clear.box


def test_no_photos_of_people(tracker):
    run(tracker, [[person(0.4)] for _ in range(3)])
    assert tracker.tracks[1].photo_box is None


def test_label_is_the_most_supported(tracker):
    run(tracker, [[bag(0.4, "suitcase" if i in (0, 9) else "backpack")] for i in range(22)])
    assert tracker.tracks[1].label == "backpack"


def test_a_weak_second_box_on_the_same_bag_starts_nothing(tracker):
    pictures = [[bag(0.3 + 0.01 * i)] for i in range(20)]
    pictures[8].append(bag(0.41, score=0.3))
    assert {id for ids in run(tracker, pictures) for id in ids} == {1}


def test_a_weak_box_still_carries_on_what_is_followed(tracker):
    ids = run(tracker, [[bag(0.3 + 0.01 * i, score=0.8 if i < 3 else 0.3)] for i in range(12)])
    assert ids == [[1]] * 12


def test_a_suitcase_starting_to_roll_is_not_lost(tracker):
    """Boxes the detector really gave: the handle comes and goes, and two pictures have nothing."""
    boxes = [(.490, .531, .536, .783), (.488, .532, .536, .780), (.489, .549, .547, .775), (.490, .609, .543, .772), None, None,
             (.516, .602, .580, .761), (.524, .566, .614, .759), (.544, .555, .635, .758), (.555, .606, .615, .758)]
    pictures = [[Detection("bag", "suitcase", b, 0.8)] if b else [] for b in boxes]
    tracker.looks.now = lambda box: RED if box[0] < 0.5 else BLUE  # so that only place can hold it together
    for i, found in enumerate(pictures):
        tracker.update(Frame("gate", (i + i // 2) / 15, IMAGE), found)
    assert list(tracker.tracks) == [1]


def test_a_bag_is_named_after_the_colour_most_of_its_pieces_had():
    from collections import Counter

    from cabinmatch.tracker import _Memory
    tracker = Tracker("gate", None)
    for id, colors in ((1, {"Silver": 1}), (2, {"Navy": 3, "Silver": 1})):
        tracker._memory[id] = _Memory()
        tracker._memory[id].colors = Counter(colors)
    assert (tracker.color([1]), tracker.color([1, 2]), tracker.color([9])) == ("Silver", "Navy", "")
