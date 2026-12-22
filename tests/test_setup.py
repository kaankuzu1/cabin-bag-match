from cabinmatch.setup import Setup, ViewSetup, from_dict, load, problems, save

GATE = ViewSetup("gate", "gate.mp4", scanner=(0.4, 0.6, 0.6, 0.8), staff=(0.3, 0.2, 0.5, 0.5))
DOOR = ViewSetup("door", "camera:0", 1.5, door_line=((0.4, 0.6), (0.6, 0.7)), inward="left")


def test_setup_round_trip(tmp_path):
    setup = Setup("3D boarding!", [GATE, DOOR], "invented", True)
    path = save(setup, tmp_path / "setups")
    assert path.name == "3d-boarding.json"
    assert load(path) == setup
    assert problems(setup) == []


def test_problems():
    assert problems(Setup("Test", [ViewSetup("gate", "a.mp4")])) == ["Draw the scanner area on the ticket check picture."]
    assert problems(Setup("Test", [GATE, ViewSetup("door", "b.mp4")])) == ["Draw the door line on the aircraft door picture."]
    assert "Add a video or camera for the ticket check." in problems(Setup("Test", [DOOR]))
    assert problems(Setup("Test", [GATE, GATE])) == [
        "Use one view for the ticket check and at most one for the aircraft door."]


def test_area_drawn_backwards_is_turned_round():
    d = {"name": "x", "views": [{"role": "gate", "source": "a", "scanner": [0.6, 0.8, 0.4, 0.6]}]}
    assert from_dict(d).views[0].scanner == (0.4, 0.6, 0.6, 0.8)
