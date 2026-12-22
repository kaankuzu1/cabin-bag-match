import pytest
from walk import Walk, seen, times

from cabinmatch.scan import Passenger, ScanDesk, load_passengers

SCANNER, STAFF = (0.45, 0.7, 0.6, 0.9), (0.4, 0.2, 0.6, 0.5)
LIST = [Passenger("p1", "14C", "A. Yilmaz", "AAAAAA"), Passenger("p2", "11A", "M. Okafor", "BBBBBB")]


@pytest.fixture
def desk():
    return ScanDesk(SCANNER, STAFF, LIST)


def scans(desk, walks, until, start=0):
    out = []
    for t in times(start, until):
        out += [(t, who, p and p.id) for who, p in desk.update(t, seen(walks, t))]
    return out


def stops(at, leaves):
    """Walks in, stands at x = 0.5 from `at` to `leaves`, walks on."""
    return lambda t: 0.5 + 0.2 * min(0, t - at) + 0.2 * max(0, t - leaves)


def test_standing_a_second_gives_the_next_passenger(desk):
    found = scans(desk, [Walk(7, "person", stops(1, 3))], 6)
    assert [(who, p) for _, who, p in found] == [(7, "p1")]
    assert 1.5 <= found[0][0] <= 2.25


def test_a_shorter_stop_is_not_a_scan(desk):
    assert scans(desk, [Walk(7, "person", lambda t: 0.5, start=1, end=1.8)], 6) == []


def test_walking_through_is_not_a_scan(desk):
    assert scans(desk, [Walk(7, "person", lambda t: 0.4 + 0.13 * t)], 3) == []


def test_standing_again_gives_nothing_new(desk):
    again = lambda t: stops(1, 3)(t) if t < 5 else stops(6, 9)(t)
    assert len(scans(desk, [Walk(7, "person", again)], 10)) == 1


def test_next_person_gets_the_next_passenger(desk):
    found = scans(desk, [Walk(7, "person", stops(1, 3)), Walk(8, "person", stops(6, 8))], 9)
    assert [(who, p) for _, who, p in found] == [(7, "p1"), (8, "p2")]


def test_empty_list_gives_no_passenger():
    found = scans(ScanDesk(SCANNER, None, []), [Walk(7, "person", stops(1, 3))], 4)
    assert [(who, p) for _, who, p in found] == [(7, None)]


def test_staff_are_never_scanned():
    desk = ScanDesk((0.4, 0.4, 0.6, 0.9), STAFF, LIST)  # even with their feet in the scanner area
    agent = Walk(1, "person", lambda t: 0.5, lambda t: 0.48, size=(0.05, 0.15))
    assert scans(desk, [agent], 5) == [] and desk.is_staff(1)


def test_passing_behind_the_counter_once_is_not_staff(desk):
    scans(desk, [Walk(7, "person", lambda t: 0.5, lambda t: 0.55 if t < 1 else 0.8)], 10)
    assert not desk.is_staff(7)


def test_feet_decide_not_the_middle(desk):
    tall = Walk(7, "person", lambda t: 0.5, lambda t: 0.97, size=(0.1, 0.4))  # middle inside, feet in front of the area
    assert scans(desk, [tall], 4) == []


def test_passenger_list():
    invented, neutral = load_passengers(), load_passengers(labels="neutral")
    assert len({p.seat for p in invented}) == len({p.booking for p in invented}) == len({p.name for p in invented}) == 180
    assert [(p.name, p.seat) for p in invented[:8]] == [
        ("A. Yilmaz", "14C"), ("M. Okafor", "11A"), ("S. Moreau", "12D"), ("T. Lindqvist", "19B"),
        ("R. Castellan", "10E"), ("E. Novotná", "15A"), ("D. Haraldsen", "20C"), ("L. Brandt", "17F")]
    assert (neutral[11].name, neutral[11].seat) == ("Passenger 12", invented[11].seat)
    assert all(len(p.booking) == 6 for p in invented)
