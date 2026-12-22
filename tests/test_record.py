import numpy as np
import pytest
from PIL import Image

from cabinmatch import record as record_module
from cabinmatch.door import DoorResult
from cabinmatch.events import BagLinked, BagSeen, BagsJoined, DoorSeen, Left, SamePerson, Scanned, ViewState
from cabinmatch.record import DISK_FULL, OUTDATED, Record, Refused
from cabinmatch.setup import Setup, ViewSetup

A, B, C = "p1", "p2", "p3"  # A. Yilmaz 14C, M. Okafor 11A, S. Moreau 12D
PHOTO = np.full((40, 30, 3), 90, np.uint8)


def look(*parts):
    v = np.array(parts, np.float32)
    return v / np.linalg.norm(v)


BLACK, RED = look(1, 0, 0), look(0, 1, 0)


@pytest.fixture
def setup(tmp_path):
    video = tmp_path / "gate.mp4"
    video.write_bytes(b"the airline's own recording")
    return Setup("Test", [ViewSetup("gate", str(video)), ViewSetup("door", str(tmp_path / "door.mp4"))], "invented")


@pytest.fixture
def record(tmp_path, setup):
    r = Record(tmp_path / "session", setup)
    for i, (person, passenger) in enumerate(((1, A), (2, B), (3, C))):
        r.apply(Scanned(i + 1.0, f"gate-{person}", passenger, look(1, i, 0)))
    return r


def add_bag(r, id, owner, sure=True, runner_up=None, label="suitcase", color="Black", look=BLACK, photo=PHOTO):
    r.apply(BagSeen(5, id, label, color, look, photo))
    r.apply(BagLinked(5, id, owner, runner_up, sure))


def door(r, person, passenger, sure=True, candidates=(), seen=(), hidden=(), conflicts=(), t=20.0):
    r.apply(DoorSeen(t, person, DoorResult(1, passenger, sure, list(candidates), list(seen), list(hidden), list(conflicts))))


def bag(r, id):
    return next((b for b in r.snapshot()["bags"] if b["id"] == id), None)


def who(r, id):
    return next(p for p in r.snapshot()["passengers"] if p["id"] == id)


def kinds(r):
    return [c["kind"] for c in r.snapshot()["checks"]]


def refused(action, *args):
    with pytest.raises(Refused) as e:
        action(*args)
    return e.value.message


# ----- what the cameras report -----
def test_unsure_link_raises_check_and_sure_link_later_clears_it(record):
    add_bag(record, "gate-9", "gate-1", sure=False, runner_up="gate-2")
    check, = record.snapshot()["checks"]
    assert check["kind"] == "owner_unsure" and check["passengers"] == [A, B] and check["bag"] == "gate-9"
    assert check["text"] == "Black suitcase could belong to A. Yilmaz (14C) or M. Okafor (11A)."
    record.apply(BagLinked(6, "gate-9", "gate-1", None, True))
    assert kinds(record) == [] and bag(record, "gate-9")["owner"] == A


def test_status_follows_the_passenger(record):
    assert who(record, "p4")["status"] == "expected" and who(record, A)["status"] == "ticketed"
    door(record, "door-1", A)
    assert who(record, A)["status"] == "boarded" and who(record, A)["boarded_at"]


def test_without_a_door_camera_leaving_the_gate_is_boarding(tmp_path, setup):
    setup.views.pop()
    r = Record(tmp_path / "session", setup)
    r.apply(Scanned(1, "gate-1", A))
    r.apply(Left(4, "gate-1"))
    r.apply(Left(4, "gate-2"))
    assert [p["id"] for p in r.snapshot()["passengers"] if p["status"] == "boarded"] == [A]


def test_bag_names(record):
    add_bag(record, "gate-9", "gate-1")
    add_bag(record, "gate-10", None, color="", label="backpack", sure=False)
    add_bag(record, "gate-11", "gate-5")  # carried by someone who hasn't been scanned
    assert bag(record, "gate-9")["name"] == "Black suitcase" and bag(record, "gate-9")["note"] == ""
    assert (bag(record, "gate-10")["name"], bag(record, "gate-10")["note"]) == ("Backpack", "No owner found")
    assert bag(record, "gate-11")["waiting"] and bag(record, "gate-11")["note"] == ""
    record.apply(Left(9, "gate-5"))
    assert not bag(record, "gate-11")["waiting"] and bag(record, "gate-11")["note"] == "No owner found"


def test_broken_track_is_shown_as_one_bag(record):
    add_bag(record, "gate-9", "gate-1")
    add_bag(record, "gate-12", "gate-1")
    record.apply(BagsJoined(7, "gate-9", "gate-12", False))
    assert kinds(record) == ["same_bag"]
    record.apply(BagsJoined(8, "gate-9", "gate-12", True))
    assert kinds(record) == [] and who(record, A)["bag_ids"] == ["gate-9"]
    record.apply(BagsJoined(9, "gate-9", "gate-12", None))
    assert who(record, A)["bag_ids"] == ["gate-9", "gate-12"]


def test_hidden_bag_raises_nothing(record):
    add_bag(record, "gate-9", "gate-1", label="backpack")
    door(record, "door-1", A, hidden=["gate-9"])
    assert bag(record, "gate-9")["at_door"] == "hidden" and kinds(record) == []


def test_unsure_door_match_names_the_candidates(record):
    door(record, "door-1", A, sure=False, candidates=[A, C])
    check, = record.snapshot()["checks"]
    assert check["kind"] == "door_unsure" and check["passengers"] == [A, C] and check["person"] == "door-1"
    door(record, "door-2", None, sure=False)
    assert record.snapshot()["checks"][1]["text"] == "Someone came aboard who couldn't be matched to a passenger."


@pytest.mark.parametrize("owner_first", [True, False])
def test_suitcase_handed_over_is_one_check_naming_both(record, owner_first):
    add_bag(record, "gate-9", "gate-1")
    if owner_first:
        door(record, "door-1", A, conflicts=[("suitcase_missing", "gate-9")])
        record.apply(BagSeen(21, "door-7", "suitcase", "Black", BLACK, PHOTO))
        door(record, "door-2", B, conflicts=[("extra_bag", "door-7")])
    else:
        door(record, "door-2", B, conflicts=[("with_someone_else", "gate-9")])
        door(record, "door-1", A, conflicts=[("suitcase_missing", "gate-9")])
    check, = record.snapshot()["checks"]
    assert set(check["passengers"]) == {A, B}
    assert check["text"] == "Black suitcase was scanned with A. Yilmaz (14C) but came aboard with M. Okafor (11A)."
    assert [b["id"] for b in record.snapshot()["bags"]] == ["gate-9"]


def test_extra_bag_at_the_door_is_added_with_a_check(record):
    record.apply(BagSeen(20, "door-7", "suitcase", "Red", RED, PHOTO))
    assert bag(record, "door-7") is None  # bags at the door aren't recorded twice
    door(record, "door-2", B, conflicts=[("extra_bag", "door-7")])
    assert bag(record, "door-7")["owner"] == B and kinds(record) == ["door_conflict"]


def test_person_seen_twice(record):
    record.apply(SamePerson(4, "gate-3", "gate-1"))
    check, = record.snapshot()["checks"]
    assert check["kind"] == "same_person" and check["passengers"] == [C, A]
    record.set_person("gate-3", A)
    assert kinds(record) == [] and who(record, C)["status"] == "expected" and who(record, A)["status"] == "ticketed"


# ----- what crew decide -----
def test_keep_survives_later_events(record):
    add_bag(record, "gate-9", "gate-1", sure=False, runner_up="gate-2")
    record.keep(record.snapshot()["checks"][0]["id"])
    record.apply(BagLinked(8, "gate-9", "gate-2", "gate-1", False))
    record.apply(BagLinked(9, "gate-9", "gate-2", None, True))
    assert bag(record, "gate-9")["owner"] == A and kinds(record) == []


def test_move_bag_survives_later_events(record):
    add_bag(record, "gate-9", "gate-1")
    record.move_bag("gate-9", C)
    record.apply(BagLinked(8, "gate-9", "gate-1", None, True))
    assert bag(record, "gate-9")["owner"] == C
    record.move_bag("gate-9", None)
    record.apply(BagLinked(9, "gate-9", "gate-1", None, True))
    assert bag(record, "gate-9")["owner"] is None


def test_not_a_bag_survives_later_events(record):
    add_bag(record, "gate-9", "gate-1")
    record.not_a_bag("gate-9")
    add_bag(record, "gate-9", "gate-1")
    assert bag(record, "gate-9") is None and record.known_bags() == []


def test_set_person_survives_later_events_and_swaps(record):
    add_bag(record, "gate-9", "gate-1")
    record.set_person("gate-1", B)
    record.apply(Scanned(8, "gate-1", A, look(1, 0, 0)))
    assert bag(record, "gate-9")["owner"] == B
    assert who(record, A)["person"] == "gate-2" and who(record, B)["person"] == "gate-1"


def test_settled_conflict_comes_back_only_with_something_new(record):
    add_bag(record, "gate-9", "gate-1")
    door(record, "door-1", A, conflicts=[("suitcase_missing", "gate-9")])
    record.keep(record.snapshot()["checks"][0]["id"])
    assert kinds(record) == []
    record.apply(BagSeen(21, "door-7", "suitcase", "Black", BLACK, PHOTO))
    door(record, "door-2", B, conflicts=[("extra_bag", "door-7")])
    assert kinds(record) == ["door_conflict"]


def test_corrections_reach_the_door(record):
    add_bag(record, "gate-9", "gate-1")
    record.move_bag("gate-9", B)
    record.set_person("gate-3", "p5")
    door(record, "door-1", A)
    door(record, "door-2", B, sure=False, candidates=[B, "p5"])
    known = {k.passenger: k for k in record.known()}
    assert set(known) == {B, "p5"} and [b.id for b in known[B].bags] == ["gate-9"]
    assert known[B].taken and not known["p5"].taken


def test_choosing_who_came_aboard(record):
    door(record, "door-1", A, sure=False, candidates=[A, C])
    record.set_person("door-1", C)
    assert who(record, C)["status"] == "boarded" and who(record, A)["status"] == "ticketed" and kinds(record) == []
    assert refused(record.set_person, "door-1", "p7") == "D. Haraldsen (20C) hasn't been scanned at the ticket check."


# ----- taking a passenger off -----
def test_offload_needs_every_tick(record):
    add_bag(record, "gate-9", "gate-1")
    add_bag(record, "gate-10", "gate-1", label="backpack")
    ids = ["gate-9", "gate-10"]
    assert refused(record.tick, "gate-9", True) == "Choose “Passenger is leaving” first."
    record.start_offload(A)
    record.tick("gate-9", True)
    assert refused(record.confirm_offload, A, "Deniz", ids) == "Mark every bag as removed first."
    record.tick("gate-10", True)
    record.confirm_offload(A, " Deniz ", ids)
    passenger = who(record, A)
    assert passenger["status"] == "offloaded" and passenger["offload"]["by"] == "Deniz" and passenger["offload"]["at"]
    assert "already been taken off" in refused(record.tick, "gate-9", False)


def test_offload_blocked_by_open_check(record):
    add_bag(record, "gate-9", "gate-1", sure=False)
    record.start_offload(A)
    record.tick("gate-9", True)
    assert who(record, A)["offload"]["blocking"] == [record.snapshot()["checks"][0]["id"]]
    assert refused(record.confirm_offload, A, "Deniz", ["gate-9"]) == "Settle every “Please check” for this passenger first."
    record.keep(record.snapshot()["checks"][0]["id"])
    record.confirm_offload(A, "Deniz", ["gate-9"])


@pytest.mark.parametrize("theirs", [True, False])
def test_maybe_theirs_must_be_answered(record, theirs):
    add_bag(record, "gate-9", "gate-2", sure=False, runner_up="gate-1")
    record.start_offload(A)
    assert bag(record, "gate-9")["maybe"] == [A] and who(record, A)["offload"]["blocking"] == []
    assert refused(record.confirm_offload, A, "Deniz", []) == "Answer “Could also be theirs” for every bag first."
    record.answer("gate-9", A, theirs)
    if theirs:
        assert who(record, A)["bag_ids"] == ["gate-9"]
        record.tick("gate-9", True)
        record.confirm_offload(A, "Deniz", ["gate-9"])
    else:
        assert bag(record, "gate-9")["maybe"] == [] and bag(record, "gate-9")["owner"] == B
        record.confirm_offload(A, "Deniz", [])
    assert who(record, A)["status"] == "offloaded"


def test_unowned_bags_warn_but_do_not_block(record):
    add_bag(record, "gate-9", None, sure=False)
    record.start_offload(A)
    record.confirm_offload(A, "Deniz", [])
    assert bag(record, "gate-9")["note"] == "No owner found"


def test_crew_name_required(record):
    record.start_offload(A)
    assert refused(record.confirm_offload, A, "  ", []) == "Enter your name to confirm."


def test_untick_and_cancel(record):
    add_bag(record, "gate-9", "gate-1")
    record.start_offload(A)
    record.tick("gate-9", True)
    record.tick("gate-9", False)
    assert not bag(record, "gate-9")["removed"]
    record.tick("gate-9", True)
    record.cancel_offload(A)
    assert who(record, A)["offload"] is None and not bag(record, "gate-9")["removed"]


def test_confirm_with_outdated_bag_list_is_refused(record):
    add_bag(record, "gate-9", "gate-1")
    record.start_offload(A)
    record.tick("gate-9", True)
    add_bag(record, "gate-10", "gate-1")
    assert refused(record.confirm_offload, A, "Deniz", ["gate-9"]) == OUTDATED


def test_bag_found_after_offloading_raises_a_check(record):
    record.start_offload(A)
    record.confirm_offload(A, "Deniz", [])
    add_bag(record, "gate-9", "gate-1")
    assert record.snapshot()["checks"][0]["text"] == "Black suitcase was linked to A. Yilmaz (14C) after they were taken off."


def test_someone_who_never_came_cannot_leave(record):
    assert refused(record.start_offload, "p9").endswith("hasn't been scanned at the ticket check.")


# ----- saving, resuming, ending -----
def test_full_disk_keeps_record_running(record, monkeypatch):
    def full(*args, **kwargs):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(Image.Image, "save", full)
    add_bag(record, "gate-9", "gate-1")
    assert bag(record, "gate-9")["photo"] is None and record.snapshot()["notice"] == DISK_FULL
    monkeypatch.undo()
    add_bag(record, "gate-9", "gate-1")
    assert bag(record, "gate-9")["photo"] and record.snapshot()["notice"] == ""


def test_resume_restores_everything_including_ticks(record, tmp_path):
    add_bag(record, "gate-9", "gate-1")
    add_bag(record, "gate-10", "gate-2", sure=False, runner_up="gate-3")
    door(record, "door-1", A, seen=["gate-9"])
    record.start_offload(A)
    record.tick("gate-9", True)
    record.apply(ViewState(8, "gate", "playing", ""))
    before, known = record.snapshot(), record.known()
    record.close()
    again = Record.resume(tmp_path / "session")
    after = again.snapshot()
    assert after["phase"] == "resumed" and all("before the app closed" in v["message"] for v in after["views"])
    assert {k: after[k] for k in ("passengers", "bags", "checks")} == {k: before[k] for k in ("passengers", "bags", "checks")}
    assert [k.passenger for k in again.known()] == [k.passenger for k in known]
    assert np.allclose(again.known_bags()[0].look, BLACK) and again.photo("gate-9").exists()
    again.confirm_offload(A, "Deniz", ["gate-9"])


@pytest.mark.parametrize("photo_gone", [True, False])
def test_end_flight_removes_folder_but_not_source_video(record, tmp_path, photo_gone):
    add_bag(record, "gate-9", "gate-1")
    if photo_gone:
        record.photo("gate-9").unlink()
    record.end_flight()
    assert not (tmp_path / "session").exists() and (tmp_path / "gate.mp4").exists()
    record.apply(Scanned(9, "gate-8", "p8"))  # a last event from the cameras changes nothing
    snapshot = record.snapshot()
    assert snapshot["phase"] == "ended" and snapshot["bags"] == [] and {p["status"] for p in snapshot["passengers"]} == {"expected"}
    assert refused(record.start_offload, A) == "This flight has ended."


def test_every_change_is_announced(record):
    heard = []
    record.on_change = lambda: heard.append(record_module)
    add_bag(record, "gate-9", "gate-1")
    record.move_bag("gate-9", B)
    assert len(heard) == 3


def test_perhaps_the_same_bag_is_asked_about_its_likely_owner(record):
    add_bag(record, "gate-9", "gate-1")
    record.apply(BagSeen(3, "gate-8", "backpack", "Blue", None, None))
    record.apply(BagsJoined(7, "gate-9", "gate-8", False))
    [check] = record.snapshot()["checks"]
    assert (check["kind"], check["passengers"]) == ("same_bag", [A])


def test_bag_that_looks_different_asks_whether_it_is_the_same(record):
    add_bag(record, "gate-9", "gate-1")
    door(record, "door-1", A, conflicts=[("looks_different", "gate-9")])
    [check] = record.snapshot()["checks"]
    assert check["text"] == "Black suitcase with A. Yilmaz (14C) looked different at the aircraft door. Is it the same one?"
    record.keep(check["id"])
    assert kinds(record) == [] and who(record, A)["bag_ids"] == ["gate-9"]
