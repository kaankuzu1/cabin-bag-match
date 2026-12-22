import copy

import pytest

from cabinmatch.score import score


def rows(x, start=0):
    return [[start + i * 0.2, x + i * 0.01, 0.4, x + 0.1 + i * 0.01, 0.9] for i in range(20)]


def track(x, start=0):
    return {start + i * 0.1: (x + i * 0.005, 0.4, x + 0.1 + i * 0.005, 0.9) for i in range(40)}


TRUTH = {
    "people": [{"id": "P1", "scan_order": 1, "bags": ["B1"]}, {"id": "P2", "scan_order": 2, "bags": ["B2"]},
               {"id": "P3", "scan_order": 3, "bags": []}],
    "bags": [{"id": "B1"}, {"id": "B2"}],
    "planned_flags": [{"moment": 6, "people": ["P1", "P2"], "bags": ["B1"], "kind": "door_conflict"}],
    "allowed_flags": [{"moment": 4, "people": ["P2", "P3"]}],
    "boxes": {"gate": {"P1": rows(0.1), "B1": rows(0.3), "P2": rows(0.1, 10), "B2": rows(0.3, 10), "P3": rows(0.6, 10)},
              "door": {"P1": rows(0.1, 30), "P2": rows(0.4, 30), "P3": rows(0.7, 30)}}}
HISTORY = {"gate": {1: track(0.1), 2: track(0.3), 3: track(0.1, 10), 4: track(0.3, 10), 5: track(0.6, 10)},
           "door": {1: track(0.1, 30), 2: track(0.4, 30), 3: track(0.7, 30)}}


def check(kind, passengers, bag=None, person=None):
    return {"id": f"{kind}:{bag}:{person}:{passengers}", "kind": kind, "passengers": passengers, "bag": bag, "person": person, "text": kind}


PLANNED = check("door_conflict", ["p1", "p2"], "gate-2")


@pytest.fixture
def snapshot():
    return copy.deepcopy({
        "passengers": [{"id": "p1", "person": "gate-1", "door_person": "door-1"}, {"id": "p2", "person": "gate-3", "door_person": "door-2"},
                       {"id": "p3", "person": "gate-5", "door_person": "door-3"}, {"id": "p4", "person": None, "door_person": None}],
        "bags": [{"id": "gate-2", "owner": "p1"}, {"id": "gate-4", "owner": "p2"}], "checks": [PLANNED]})


def test_everything_right(snapshot):
    r = score(snapshot, HISTORY, TRUTH)
    assert r.ready and len(r.links.correct) == 2 and len(r.doors.correct) == 3 and r.unplanned_flags == []


def test_wrong_unflagged_link(snapshot):
    snapshot["bags"][1]["owner"] = "p3"
    r = score(snapshot, HISTORY, TRUTH)
    assert not r.ready and r.links.wrong_unflagged == ["B2 -> P3"]


def test_flagged_wrong_link_is_no_error(snapshot):
    snapshot["bags"][1]["owner"] = "p3"
    snapshot["checks"].append(check("owner_unsure", ["p3", "p2"], "gate-4"))
    r = score(snapshot, HISTORY, TRUTH)
    assert r.ready and r.links.flagged == ["B2 -> P3"] and r.unplanned_flags == []  # P2 and P3 are allowed to be unclear


def test_bags_are_paired_by_place_not_by_name(snapshot):
    history = copy.deepcopy(HISTORY)
    history["gate"][2], history["gate"][4] = history["gate"][4], history["gate"][2]
    assert len(score(snapshot, history, TRUTH).links.wrong_unflagged) == 2


def test_missed_bag_and_bag_recorded_twice(snapshot):
    snapshot["bags"][1]["id"] = "gate-9"
    history = copy.deepcopy(HISTORY)
    history["gate"][9] = track(0.3)
    r = score(snapshot, history, TRUTH)
    assert r.bags_missed == ["B2"] and "recorded twice" in r.links.wrong_unflagged[0] and not r.ready


def test_missing_planned_flag(snapshot):
    snapshot["checks"] = [check("door_conflict", ["p1", "p2"], "gate-4")]
    r = score(snapshot, HISTORY, TRUTH)
    assert r.planned_flags_missing == ["moment 6"] and not r.ready


@pytest.mark.parametrize("extra, ready", [(2, True), (3, False)])
def test_two_unplanned_flags_are_accepted(snapshot, extra, ready):
    snapshot["checks"] += [check("owner_unsure", ["p1"], "gate-2") for _ in range(extra)]
    r = score(snapshot, HISTORY, TRUTH)
    assert len(r.unplanned_flags) == extra and r.ready is ready


def test_wrong_person_at_the_door(snapshot):
    p1, p2 = snapshot["passengers"][:2]
    p1["door_person"], p2["door_person"] = p2["door_person"], p1["door_person"]
    r = score(snapshot, HISTORY, TRUTH)
    assert not r.ready and r.doors.wrong_unflagged == ["P1 as P2", "P2 as P1"]
    snapshot["checks"] += [check("door_unsure", ["p1", "p2"], person=p) for p in ("door-1", "door-2")]
    assert score(snapshot, HISTORY, TRUTH).ready


def test_someone_who_boarded_unseen(snapshot):
    snapshot["passengers"][2]["door_person"] = None
    assert score(snapshot, HISTORY, TRUTH).doors.wrong_unflagged == ["P3 as nobody"]


def test_ticket_given_to_the_agent(snapshot):
    snapshot["passengers"][3]["person"] = "gate-77"
    r = score(snapshot, HISTORY, TRUTH)
    assert r.tickets_wrong == ["p4 went to nobody in the scene"] and not r.ready
