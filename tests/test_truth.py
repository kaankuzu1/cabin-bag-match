"""The answer sheet the 3D scene writes about itself must match the plan."""
import json
import subprocess
from pathlib import Path

import pytest

OUT = Path(__file__).parents[1] / "scene" / "out"
VIDEOS = [OUT / "gate.mp4", OUT / "door.mp4"]
SCAN_ORDER = ["P1", "P2", "P4", "P5", "P6", "P7", "P8", "P3"]
OWNERS = {"P1": ["B1"], "P2": ["B2", "B3"], "P3": [], "P4": ["B4"], "P5": ["B5"], "P6": ["B6"], "P7": ["B7"], "P8": ["B8"]}


@pytest.fixture(scope="module")
def truth():
    return json.loads((OUT / "truth.json").read_text())


def people(truth):
    return {p["id"]: p for p in truth["people"]}


def seen_together(truth, view, a, b):
    """Boxes of a and b at the times both are visible."""
    boxes = truth["boxes"][view]
    second = {row[0]: row[1:] for row in boxes[b]}
    return [(row[1:], second[row[0]]) for row in boxes[a] if row[0] in second]


def test_eight_people_and_eight_bags(truth):
    assert len(truth["people"]) == 8
    assert {p["id"]: p["bags"] for p in truth["people"]} == OWNERS
    assert {b["id"]: (b["kind"], b["color"]) for b in truth["bags"]} == {
        "B1": ("suitcase", "silver"), "B2": ("suitcase", "black"), "B3": ("backpack", "red"), "B4": ("backpack", "navy"),
        "B5": ("suitcase", "blue"), "B6": ("suitcase", "black"), "B7": ("suitcase", "black"), "B8": ("suitcase", "green"),
    }


def test_scan_order(truth):
    assert [p["id"] for p in sorted(truth["people"], key=lambda p: p["scan_order"])] == SCAN_ORDER
    assert sorted(p["scan_order"] for p in truth["people"]) == list(range(1, 9))


def test_p2_overtakes_p1_before_the_door(truth):
    assert sorted(p["door_order"] for p in truth["people"]) == list(range(1, 9))
    assert people(truth)["P2"]["door_order"] < people(truth)["P1"]["door_order"]


def test_agent_is_not_a_passenger(truth):
    everyone = {p["id"] for p in truth["people"]} | {b["id"] for b in truth["bags"]}
    assert everyone == {f"P{i}" for i in range(1, 9)} | {f"B{i}" for i in range(1, 9)}
    for view in ("gate", "door"):
        assert set(truth["boxes"][view]) <= everyone


def test_everyone_and_every_bag_is_seen_at_the_gate(truth):
    for name in list(people(truth)) + [b["id"] for b in truth["bags"]]:
        assert len(truth["boxes"]["gate"].get(name, [])) >= 5, name


def test_everyone_is_seen_at_the_door(truth):
    for name in people(truth):
        assert len(truth["boxes"]["door"].get(name, [])) >= 5, name


def test_boxes_are_in_time_order_and_inside_the_picture(truth):
    for view in truth["boxes"].values():
        for rows in view.values():
            assert [r[0] for r in rows] == sorted({r[0] for r in rows})
            for _, x0, y0, x1, y1 in rows:
                assert 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1


def test_the_green_suitcase_changes_hands_between_the_views(truth):
    def gap(view, person):
        pairs = seen_together(truth, view, "B8", person)
        assert pairs, f"B8 and {person} are never seen together at the {view}"
        apart = sorted(abs((a[0] + a[2]) - (b[0] + b[2])) / 2 for a, b in pairs)
        return apart[len(apart) // 2]

    assert gap("gate", "P8") < 0.12
    assert gap("door", "P3") < 0.25
    last_at_gate = truth["boxes"]["gate"]["B8"][-1][0]
    first_at_door = truth["boxes"]["door"]["B8"][0][0]
    assert last_at_gate < first_at_door


def test_planned_and_allowed_flags(truth):
    assert truth["planned_flags"] == [{"moment": 6, "people": ["P8", "P3"], "bags": ["B8"], "kind": "door_conflict"}]
    assert truth["allowed_flags"] == [{"moment": 4, "people": ["P4", "P5"]}, {"moment": 5, "people": ["P6", "P7"]}]


@pytest.mark.skipif(not all(v.exists() for v in VIDEOS), reason="the videos have not been rendered yet")
def test_videos_run_together():
    def stream(video):
        told = subprocess.run(
            ["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v", "-of", "json", "-show_entries",
             "stream=width,height,r_frame_rate,avg_frame_rate,start_time,duration,nb_read_packets", str(video)],
            check=True, capture_output=True, text=True).stdout
        return json.loads(told)["streams"][0]

    gate, door = map(stream, VIDEOS)
    for video in (gate, door):
        assert (video["width"], video["height"]) == (1280, 720)
        assert video["r_frame_rate"] == video["avg_frame_rate"] == "15/1"
        assert float(video["start_time"]) == 0
    assert gate["nb_read_packets"] == door["nb_read_packets"]
    assert abs(float(gate["duration"]) - float(door["duration"])) < 0.1
