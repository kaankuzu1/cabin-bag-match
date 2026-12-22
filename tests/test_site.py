"""The web demo keeps the record in the page. It must always say what the app itself would say."""
import json
import random
import shutil
import subprocess
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

import numpy as np
import pytest

from cabinmatch import config, events
from cabinmatch.door import DoorResult
from cabinmatch.record import Record, Refused
from cabinmatch.scan import load_passengers
from cabinmatch.setup import Setup, ViewSetup

ROOT = Path(__file__).parents[1]
PHOTO = np.full((8, 6, 3), 90, np.uint8)
VIEWS = ["gate", "door"]
FLIGHTS = sorted((ROOT / "site" / "flights").glob("*/flight.json"))
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="needs node")


class Told(Record):
    """The app's record, told which bags look alike instead of comparing them."""

    def _missing_twin(self, door_bag):
        return self.twins.pop(0)


def to_event(e: dict):
    fields = {k: v for k, v in e.items() if k not in ("kind", "at")}
    if e["kind"] == "BagSeen":
        fields["photo"] = PHOTO if e["photo"] else None
    if e["kind"] == "DoorSeen":
        fields["result"] = DoorResult(**{k: v for k, v in e["result"].items() if k != "twins"})
    return getattr(events, e["kind"])(**fields)


ASK = {
    "keep": lambda r, id, b: r.keep(id), "move": lambda r, id, b: r.move_bag(id, b["passenger"]),
    "not-a-bag": lambda r, id, b: r.not_a_bag(id), "tick": lambda r, id, b: r.tick(id, b["removed"]),
    "answer": lambda r, id, b: r.answer(id, b["passenger"], b["theirs"]), "person": lambda r, id, b: r.set_person(id, b["passenger"]),
    "start": lambda r, id, b: r.start_offload(id), "cancel": lambda r, id, b: r.cancel_offload(id),
    "confirm": lambda r, id, b: r.confirm_offload(id, b["name"], b["bags"])}
ADDRESS = {"keep": "checks/{}/keep", "move": "bags/{}/move", "not-a-bag": "bags/{}/not-a-bag", "tick": "bags/{}/tick",
           "answer": "bags/{}/answer", "person": "people/{}", "start": "passengers/{}/offload/start",
           "cancel": "passengers/{}/offload/cancel", "confirm": "passengers/{}/offload/confirm"}


def decision(rng, now: dict):
    """Something crew could choose on this screen, and now and then something the screen wouldn't offer."""
    bags, passengers = [b["id"] for b in now["bags"]] or ["gate-99"], [p["id"] for p in now["passengers"]]
    busy = [p["id"] for p in now["passengers"] if p["status"] != "expected"] or passengers
    leaving = [p["id"] for p in now["passengers"] if p["offload"]] or busy
    who, bag = rng.choice(leaving if rng.random() < 0.7 else passengers), rng.choice(bags)
    name = rng.choice(["keep", "keep", "move", "not-a-bag", "tick", "tick", "tick", "answer", "answer", "person", "start", "start", "cancel",
                       "confirm", "confirm", "confirm"])
    if name == "keep":
        return name, rng.choice([c["id"] for c in now["checks"]] or ["owner_unsure:gone"]), {}
    if name == "move":
        return name, bag, {"passenger": rng.choice([None, "nobody", *busy, *busy])}
    if name == "answer":
        open_questions = [(b["id"], p) for b in now["bags"] for p in b["maybe"] if p in leaving]
        bag, who = rng.choice(open_questions) if open_questions and rng.random() < 0.9 else (bag, who)
        return name, bag, {"passenger": who, "theirs": rng.random() < 0.3}
    if name == "tick":
        mine = [b["id"] for b in now["bags"] if b["owner"] == who]
        return name, rng.choice(mine or bags), {"removed": rng.random() < 0.85}
    if name == "person":
        return name, rng.choice([*(f"gate-{i}" for i in range(1, 7)), *(f"door-{i}" for i in range(1, 6))]), {"passenger": rng.choice(busy)}
    if name == "confirm":
        return name, who, {"name": rng.choice(["Kim", " Kim ", "", " "] if rng.random() < 0.4 else ["Kim"]),
                           "bags": [b["id"] for b in now["bags"] if b["owner"] == who and rng.random() < 0.95]}
    return name, bag if name == "not-a-bag" else who, {}


def made_up(rng, t: float) -> dict:
    """Anything the cameras could report, sensible or not."""
    person, bag, seen = f"gate-{rng.randint(1, 6)}", f"gate-{rng.randint(20, 25)}", f"door-{rng.randint(1, 5)}"
    p, colour = (lambda: rng.choice([None, *(f"p{i}" for i in range(1, 7))])), rng.choice(["Black", "Blue", ""])
    return rng.choice([
        lambda: {"kind": "Scanned", "t": t, "person": person, "passenger": p()},
        lambda: {"kind": "Scanned", "t": t, "person": person, "passenger": p()},
        lambda: {"kind": "Left", "t": t, "person": rng.choice([person, seen])},
        lambda: {"kind": "BagSeen", "t": t, "bag": rng.choice([bag, bag, f"door-{rng.randint(20, 22)}"]), "label": rng.choice(["suitcase", "backpack"]),
                 "color": colour, "photo": rng.random() < 0.3},
        lambda: {"kind": "BagLinked", "t": t, "bag": bag, "owner": rng.choice([None, person, person, person]),
                 "runner_up": rng.choice([None, f"gate-{rng.randint(1, 6)}"]), "sure": rng.random() < 0.6},
        lambda: {"kind": "BagLinked", "t": t, "bag": bag, "owner": person, "runner_up": None, "sure": True},
        lambda: {"kind": "BagsJoined", "t": t, "kept": "gate-20", "joined": f"gate-{rng.randint(21, 25)}", "sure": rng.choice([True, False, None])},
        lambda: {"kind": "SamePerson", "t": t, "person": person, "other": f"gate-{rng.randint(1, 6)}"},
        lambda: {"kind": "ViewState", "t": t, "view": rng.choice(VIEWS), "state": rng.choice(["playing", "finished"]), "message": ""},
        lambda: {"kind": "DoorSeen", "t": t, "person": seen, "result": door_result(rng, p)}])()


def door_result(rng, p) -> dict:
    some = [f"gate-{i}" for i in range(20, 26) if rng.random() < 0.3]
    conflicts = [(rng.choice(["suitcase_missing", "with_someone_else", "looks_different"]), f"gate-{rng.randint(20, 25)}") for _ in range(rng.choice([0, 0, 1, 2]))]
    if rng.random() < 0.3:
        conflicts.append(("extra_bag", f"door-{rng.randint(20, 22)}"))
    return {"track": 1, "passenger": p(), "sure": rng.random() < 0.6, "candidates": [x for x in (p(), p()) if x], "seen": some[:1], "hidden": some[1:],
            "conflicts": conflicts, "twins": [rng.choice([None, "gate-21"]) for kind, _ in conflicts if kind == "extra_bag"]}


def play(folder: Path, steps, rng) -> tuple[list, list]:
    """What the app says after each step. Decisions are made up on the way, from what is on the screen."""
    setup = Setup("Test", [ViewSetup(v, "x.mp4") for v in VIEWS], "invented", simulation=True)
    record, asked, said = Told(folder, setup), [], []
    record.began = datetime(2026, 1, 1, 12)
    for step in steps:
        refused = None
        if step == "decide":
            name, id, body = decision(rng, record.snapshot())
            asked.append({"ask": [f"/api/{ADDRESS[name].format(quote(id, safe=''))}", body]})
            try:
                ASK[name](record, id, body)
            except Refused as e:
                refused = str(e)
        else:
            asked.append({"event": step})
            record.twins = list(step["result"]["twins"]) if step["kind"] == "DoorSeen" else []
            record.apply(to_event(step))
        now = record.snapshot()
        for p in now["passengers"]:
            if p["offload"] and p["offload"]["at"]:
                p["offload"]["at"] = "now"
        said.append({"refused": refused, "snapshot": now})
    record.end_flight()
    return asked, said


def compare(folder: Path, runs: list, rng) -> list:
    played = [play(folder / str(i), steps, rng) for i, steps in enumerate(runs)]
    flight = {"flight": config.FLIGHT, "gate": config.GATE, "simulation": True, "labels": "invented", "views": VIEWS,
              "passengers": [asdict(p) for p in load_passengers()]}
    done = subprocess.run(["node", ROOT / "site" / "replay.mjs"], input=json.dumps({"flight": flight, "runs": [a for a, _ in played]}),
                          capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    for run, ((asked, app), page) in enumerate(zip(played, json.loads(done.stdout), strict=True)):
        for i, (a, b) in enumerate(zip(json.loads(json.dumps(app)), page, strict=True)):
            assert b == a, f"run {run}, step {i}: {asked[i]}"
    return played


@pytest.mark.parametrize("seed", range(4))
def test_page_and_app_agree_on_anything(tmp_path, seed):
    rng = random.Random(seed)
    runs = [[("decide" if rng.random() < 0.45 else made_up(rng, i / 2)) for i in range(90)] for _ in range(12)]
    played = compare(tmp_path, runs, rng)
    offloaded = sum(p["status"] == "offloaded" for _, said in played for p in said[-1]["snapshot"]["passengers"])
    assert offloaded  # otherwise the decisions never got that far


@pytest.mark.parametrize("path", FLIGHTS, ids=lambda p: p.parent.name)
def test_page_and_app_agree_on_the_recorded_flights(tmp_path, path):
    rng, recorded = random.Random(7), json.loads(path.read_text())["events"]
    busy = [x for e in recorded for x in ([e, "decide"] if rng.random() < 0.3 else [e])] + ["decide"] * 60
    compare(tmp_path, [recorded, busy], rng)


@pytest.mark.parametrize("path", FLIGHTS, ids=lambda p: p.parent.name)
def test_recorded_flights_are_complete(path):
    flight = json.loads(path.read_text())
    assert [e["at"] for e in flight["events"]] == sorted(e["at"] for e in flight["events"])
    counts: dict[str, int] = {}
    for e in flight["events"]:
        if e["kind"] == "BagSeen" and e["photo"]:
            counts[e["bag"]] = counts.get(e["bag"], 0) + 1
            assert (path.parent / "photos" / f"{e['bag']}-{counts[e['bag']]}.jpg").is_file()
    for s in flight["samples"]:
        assert (path.parent / "samples" / s["photo"]).is_file()
    assert all((path.parent / f"{v}.mp4").is_file() for v in flight["views"])
