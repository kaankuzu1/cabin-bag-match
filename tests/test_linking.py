import numpy as np
from walk import BLUE, RED, Walk, seen, times

from cabinmatch.linking import BagLinker, Link

ALIKE = RED + 0.4 * BLUE
ALIKE = ALIKE / np.linalg.norm(ALIKE)
PARTLY = (RED + 1.3 * BLUE) / np.linalg.norm(RED + 1.3 * BLUE)


def link(walks, until, start=0, linker=None):
    """Final link of every bag."""
    linker, out = linker or BagLinker(), {}
    for t in times(start, until):
        now = seen(walks, t)
        for x in linker.update(t, [k for k in now if k.kind == "person"], [k for k in now if k.kind == "bag"]):
            out[x.bag] = x
    return out


def pulled(id, owner, behind=0.06, **kw):
    return Walk(id, "bag", lambda t: owner.x(t) - behind, owner.y, start=owner.start, end=owner.end, **kw)


def test_pulled_suitcase_links_to_its_puller():
    p = Walk(1, "person", lambda t: 0.3 + 0.1 * t)
    other = Walk(2, "person", lambda t: 0.3 + 0.1 * t - 0.36)
    assert link([p, other, pulled(3, p)], 4) == {3: Link(3, 1, None, True)}


def test_backpack_links_to_its_wearer():
    p = Walk(1, "person", lambda t: 0.2 + 0.1 * t)
    pack = Walk(3, "bag", lambda t: p.x(t) - 0.03, lambda t: 0.6, "backpack", (0.04, 0.13))
    assert link([p, pack], 4)[3] == Link(3, 1, None, True)


def test_bag_passing_a_stranger_stays_with_owner():
    p = Walk(1, "person", lambda t: 0.1 + 0.12 * t)
    waiting = Walk(2, "person", lambda t: 0.5, lambda t: 0.78)
    assert link([p, waiting, pulled(3, p)], 6)[3].owner == 1
    assert link([p, waiting, pulled(3, p)], 6)[3].sure


def test_two_people_equally_close_is_unsure_with_runner_up():
    p = Walk(1, "person", lambda t: 0.2 + 0.1 * t)
    q = Walk(2, "person", lambda t: 0.2 + 0.1 * t, lambda t: 0.8, size=(0.09, 0.40))
    x = link([p, q, pulled(3, p)], 4)[3]
    assert {x.owner, x.runner_up} == {1, 2} and not x.sure


def test_couple_side_by_side_is_settled_once_they_part():
    p = Walk(1, "person", lambda t: 0.1 + 0.1 * t)
    q = Walk(2, "person", lambda t: 0.1 + 0.1 * min(t, 2), lambda t: 0.76)
    x = link([p, q, pulled(3, p)], 8)[3]
    assert x.owner == 1 and x.sure


def test_one_frame_never_decides():
    p = Walk(1, "person", lambda t: 0.2 + 0.1 * t)
    linker, decided, bag = BagLinker(), [], pulled(3, p)
    for n, t in enumerate(times(0, 3), 1):
        now = seen([p, bag], t)
        decided += [n for x in linker.update(t, now[:1], now[1:]) if x.sure]
    assert decided and decided[0] >= 8


def test_moving_together_beats_standing_close():
    p = Walk(1, "person", lambda t: 0.3 + 0.03 * t)
    still = Walk(2, "person", lambda t: 0.3, lambda t: 0.8)  # the bag starts right beside this one
    bag = Walk(3, "bag", lambda t: 0.25 + 0.03 * t)
    x = link([p, still, bag], 5)[3]
    assert x.owner == 1


def test_bag_nobody_is_near_has_no_owner():
    far = Walk(1, "person", lambda t: 0.8 + 0.02 * t)
    assert link([far, Walk(3, "bag", lambda t: 0.1)], 4) == {3: Link(3, None, None, False)}


def test_resting_bag_is_linked_to_the_nearest_person_but_never_surely():
    x = link([Walk(1, "person", lambda t: 0.5), Walk(3, "bag", lambda t: 0.44)], 4)[3]
    assert (x.owner, x.sure) == (1, False)


def test_bag_changing_hands_is_unsure_and_names_both():
    giver = Walk(1, "person", lambda t: 0.1 + 0.05 * min(t, 6))
    taker = Walk(2, "person", lambda t: 0.45 if t < 7 else 0.45 + 0.08 * (t - 7))
    bag = Walk(3, "bag", lambda t: giver.x(t) - 0.05 if t < 6 else 0.35 + 0.04 * min(t - 6, 1) + 0.08 * max(0, t - 7))
    linker = BagLinker()
    assert link([giver, taker, bag], 5, linker=linker)[3] == Link(3, 1, None, True)
    x = link([giver, taker, bag], 12, start=5.125, linker=linker)[3]
    assert {x.owner, x.runner_up} == {1, 2} and not x.sure


def pieces(look, gap=1.0, behind=0.06):
    p = Walk(1, "person", lambda t: 0.1 + 0.08 * t)
    first, second = pulled(3, p), pulled(4, p, behind=behind, look=look)
    first.end, second.start = 4, 4 + gap
    second.track.first = 4 + gap
    linker = BagLinker()
    link([p, first, second], 9, linker=linker)
    return linker.same_bag()


def test_broken_track_is_one_bag():
    assert pieces(ALIKE) == [(3, 4, True)]


def test_broken_track_with_another_look_is_unsure():
    assert pieces(PARTLY) == [(3, 4, False)]


def test_three_pieces_are_one_bag_when_each_looks_like_the_one_before():
    p = Walk(1, "person", lambda t: 0.1 + 0.05 * t)
    middle = (RED + BLUE) / np.linalg.norm(RED + BLUE)
    walks = [p] + [pulled(id, p, look=look) for id, look in ((3, RED), (4, middle), (5, BLUE))]
    for i, bag in enumerate(walks[1:]):
        bag.start, bag.end = 5 * i, 5 * i + 4
        bag.track.first = bag.start
    linker = BagLinker()
    link(walks, 14, linker=linker)
    assert linker.same_bag() == [(3, 4, True), (3, 5, True)]


def test_a_bag_found_twice_for_a_moment_is_one_bag():
    assert pieces(ALIKE, gap=-0.125) == [(3, 4, True)]


def test_two_alike_bags_side_by_side_for_a_moment_stay_two():
    assert pieces(ALIKE, gap=-0.125, behind=0.12) == []


def test_a_different_bag_is_not_joined():
    assert pieces(BLUE) == []


def test_two_alike_bags_seen_together_are_never_joined():
    assert pieces(RED, gap=-2.0) == []


def glimpse(look=ALIKE, back=2.0, moved=0.0):
    """A bag seen too briefly to have an owner, and one found soon after."""
    p = Walk(1, "person", lambda t: 0.1 + 0.08 * t)
    first, second = pulled(3, p), pulled(4, p, behind=0.06 - moved, look=look)
    first.end, second.start = 0.7, back
    second.track.first = back
    linker = BagLinker()
    link([p, first, second], 7, linker=linker)
    return linker.same_bag()


def test_bag_lost_before_it_had_an_owner_joins_the_piece_that_has_one():
    assert glimpse(back=1.0) == [(4, 3, True)]
    assert glimpse(PARTLY, back=1.0) == [(4, 3, False)]


def test_a_glimpse_of_another_bag_stays_on_the_record():
    assert glimpse(BLUE, back=1.0) == []
    assert glimpse(back=4.0) == []
