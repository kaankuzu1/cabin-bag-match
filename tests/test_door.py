import numpy as np
import pytest
from walk import Walk, seen, times

from cabinmatch.door import DoorDesk, Known, KnownBag, boarded_without_door
from cabinmatch.linking import BagLinker

LINE = ((0.6, 0.5), (0.6, 1.0))  # going down the picture; its left-hand side is further right


def look(*parts):
    v = np.array(parts, float)
    return v / np.linalg.norm(v)


ANA, BEN, CARL = look(1, 0.3, 0), look(0.1, 1, 0), look(0, 0.3, 1)
NEAR_ANA = look(1, 0.42, 0.05)
SILVER, GREEN, PACK = look(1, 0, 0, 0.1), look(0, 1, 0, 0.1), look(0, 0, 1, 0.1)


def walker(id, look, start=0.0, **kw):
    return Walk(id, "person", lambda t: 0.2 + 0.2 * (t - start), start=start, end=start + 3.2, look=look, **kw)


def behind(id, owner, look, label="suitcase"):
    if label == "backpack":
        return Walk(id, "bag", lambda t: owner.x(t) - 0.02, lambda t: 0.6, label, (0.04, 0.13), owner.start, owner.end, look)
    return Walk(id, "bag", lambda t: owner.x(t) - 0.06, owner.y, label, start=owner.start, end=owner.end, look=look)


def door(walks, known, until=8):
    desk, linker, out = DoorDesk(LINE, "left"), BagLinker(), []
    for t in times(0, until):
        now = seen(walks, t)
        people, bags = [k for k in now if k.kind == "person"], [k for k in now if k.kind == "bag"]
        results = desk.update(t, people, bags, linker.update(t, people, bags), known)
        out += results
        known = [k for k in known if k.passenger not in {r.passenger for r in results if r.sure}]
    return out


def test_clear_match_boards_the_right_person_out_of_order():
    known = [Known("ana", ANA, 1), Known("ben", BEN, 2), Known("carl", CARL, 3)]
    r, = door([walker(1, BEN)], known)
    assert (r.passenger, r.sure, r.candidates) == ("ben", True, [])


def test_two_dressed_alike_is_unsure_with_both_candidates():
    r, = door([walker(1, ANA)], [Known("ana", ANA, 1), Known("anna", NEAR_ANA, 2), Known("carl", CARL, 3)])
    assert not r.sure and set(r.candidates) == {"ana", "anna"}


def test_second_lookalike_is_unsure_too():
    """If the first of two was matched wrongly, being sure about the second would hide the mistake."""
    r, = door([walker(1, ANA)], [Known("ana", ANA, 1, taken=True), Known("anna", NEAR_ANA, 2)])
    assert (r.passenger, r.sure) == ("anna", False)


def test_order_breaks_a_near_tie_only_when_looks_agree():
    a, b = look(1, 0.30, 0), look(1, 0.31, 0)
    r, = door([walker(1, look(1, 0.32, 0))], [Known("late", b, 9), Known("early", a, 1)])
    assert r.passenger == "early" and not r.sure
    r, = door([walker(1, BEN)], [Known("early", ANA, 1), Known("late", BEN, 9)])
    assert r.passenger == "late"


def test_nobody_similar_gives_no_passenger():
    r, = door([walker(1, look(0, 0, 1))], [Known("ana", ANA, 1), Known("ben", BEN, 2)])
    assert (r.passenger, r.sure, r.candidates) == (None, False, [])


def test_boarded_person_is_not_a_candidate():
    results = door([walker(1, ANA), walker(2, ANA, start=4)], [Known("ana", ANA, 1), Known("carl", CARL, 2)])
    assert [r.passenger for r in results] == ["ana", None]


def test_walking_out_across_the_line_is_ignored():
    out = Walk(1, "person", lambda t: 0.9 - 0.2 * t, end=3, look=ANA)
    assert door([out], [Known("ana", ANA, 1)]) == []


def test_unseen_backpack_is_hidden_not_conflict():
    r, = door([walker(1, ANA)], [Known("ana", ANA, 1, [KnownBag("b1", "backpack", PACK)])])
    assert (r.sure, r.hidden, r.conflicts) == (True, ["b1"], [])


def test_own_bags_are_seen():
    p = walker(1, ANA)
    bags = [KnownBag("b1", "suitcase", SILVER), KnownBag("b2", "backpack", PACK)]
    r, = door([p, behind(5, p, SILVER), behind(6, p, PACK, "backpack")], [Known("ana", ANA, 1, bags)])
    assert (set(r.seen), r.hidden, r.conflicts) == ({"b1", "b2"}, [], [])


def test_missing_suitcase_in_full_view_is_conflict():
    known = [Known("ana", ANA, 1, [KnownBag("b1", "suitcase", SILVER)])]
    r, = door([walker(1, ANA)], known)
    assert r.conflicts == [("suitcase_missing", "b1")]


@pytest.mark.parametrize("why", ["cut off", "covered"])
def test_missing_suitcase_without_full_view_is_hidden(why):
    known = [Known("ana", ANA, 1, [KnownBag("b1", "suitcase", SILVER)]), Known("ben", BEN, 2)]
    walks = [walker(1, ANA)]
    if why == "cut off":
        walks = [walker(1, ANA, size=(0.09, 0.42))]
        walks[0].y = lambda t: 0.98
    else:
        walks.append(Walk(2, "person", lambda t: 0.23 + 0.2 * t, lambda t: 0.82, end=3.2, look=BEN))
    r = next(r for r in door(walks, known) if r.passenger == "ana")
    assert (r.hidden, r.conflicts) == (["b1"], [])


def test_suitcase_with_someone_else_flags_both_people():
    known = [Known("ana", ANA, 1, [KnownBag("b1", "suitcase", GREEN)]), Known("ben", BEN, 2)]
    ana, ben = walker(1, ANA), walker(2, BEN, start=4)
    results = door([ana, ben, behind(5, ben, GREEN)], known)
    assert results[0].conflicts == [("suitcase_missing", "b1")]
    assert results[1].passenger == "ben" and results[1].conflicts == [("extra_bag", "door-5")]
    # ... and when the owner has not boarded yet
    results = door([ben, behind(5, ben, GREEN)], known)
    assert results[0].conflicts == [("with_someone_else", "b1")]


def test_own_suitcase_that_looks_different_is_one_question():
    known = [Known("ana", ANA, 1, [KnownBag("b1", "suitcase", look(0.32, 0, 0.95))]), Known("ben", BEN, 2, [KnownBag("b2", "suitcase", look(0.4, 0, 0.92))])]
    p = walker(1, ANA)
    r, = door([p, behind(5, p, look(1, 0, 0))], known)
    assert r.conflicts == [("looks_different", "b1")]  # and not that Ben's, which is hardly more alike, came with her


def test_quite_another_suitcase_is_still_two_conflicts():
    p = walker(1, ANA)
    r, = door([p, behind(5, p, look(1, 0, 0))], [Known("ana", ANA, 1, [KnownBag("b1", "suitcase", look(0, 0, 1))])])
    assert r.conflicts == [("extra_bag", "door-5"), ("suitcase_missing", "b1")]


def test_no_door_view_boards_when_leaving_the_gate_view():
    assert boarded_without_door(left_view=True, scanned=True)
    assert not boarded_without_door(left_view=False, scanned=True)
    assert not boarded_without_door(left_view=True, scanned=False)
