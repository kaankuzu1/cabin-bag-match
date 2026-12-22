from types import SimpleNamespace

import numpy as np

from cabinmatch.detector import RFDETRDetector, tidy
from cabinmatch.types import Detection

BOX = (0.1, 0.1, 0.3, 0.4)
ELSEWHERE = (0.6, 0.1, 0.8, 0.4)


def bag(label, score, box=BOX):
    return Detection("bag", label, box, score)


def test_one_bag_reported_as_two_kinds_is_kept_once():
    kept = tidy([bag("backpack", 0.4), bag("suitcase", 0.9)])
    assert [d.label for d in kept] == ["suitcase"]


def test_backpacks_use_a_lower_cutoff():
    kept = tidy([bag("backpack", 0.30), bag("suitcase", 0.30, ELSEWHERE)])
    assert [d.label for d in kept] == ["backpack"]


def test_other_objects_are_ignored():
    assert tidy([bag("chair", 0.99)]) == []


def test_a_person_and_the_bag_in_front_of_them_are_both_kept():
    kept = tidy([Detection("person", "person", BOX, 0.9), bag("suitcase", 0.8)])
    assert [d.kind for d in kept] == ["person", "bag"]


def test_two_bags_side_by_side_are_both_kept():
    assert len(tidy([bag("suitcase", 0.9), bag("suitcase", 0.8, ELSEWHERE)])) == 2


def test_a_weak_part_of_a_bag_is_not_a_second_bag():
    whole, part = bag("backpack", 0.57, (0.187, 0.447, 0.262, 0.582)), bag("backpack", 0.38, (0.185, 0.448, 0.220, 0.581))
    assert tidy([part, whole]) == [whole]


def test_a_bag_partly_behind_another_is_kept_when_it_scores_well():
    front, behind = bag("suitcase", 0.9, (0.3, 0.5, 0.4, 0.8)), bag("suitcase", 0.7, (0.34, 0.45, 0.44, 0.75))
    assert tidy([front, behind]) == [front, behind]


def test_detect_gives_boxes_as_fractions_of_the_picture():
    found = SimpleNamespace(
        xyxy=np.array([[20.0, 10.0, 60.0, 50.0], [-2.0, 0.0, 205.0, 101.0]]),
        data={"class_name": np.array(["suitcase", "person"])},
        confidence=np.array([0.9, 0.8]),
    )
    detector = object.__new__(RFDETRDetector)  # skips loading the model
    detector._predictor = SimpleNamespace(predict=lambda image, **_: found)

    suitcase, person = detector.detect(np.zeros((100, 200, 3), np.uint8))

    assert (suitcase.kind, suitcase.label) == ("bag", "suitcase")
    assert suitcase.box == (0.1, 0.1, 0.3, 0.5)
    assert person.kind == "person"
    assert person.box == (0.0, 0.0, 1.0, 1.0)
