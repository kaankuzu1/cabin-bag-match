"""Plays a setup through the system in real time and keeps what the web demo needs: the pictures the crew screen
showed, with heads blurred, and everything the cameras reported, each with the moment it happened.

    .venv/bin/python site/record_flight.py 3d-boarding first
"""
import argparse
import json
import shutil
import subprocess
import tempfile
import time
from dataclasses import asdict, fields
from pathlib import Path

import numpy as np

from cabinmatch import config, events, setup as setups
from cabinmatch.__main__ import load_models
from cabinmatch.engine import Engine
from cabinmatch.lookup import find_owner
from cabinmatch.record import Record
from cabinmatch.scan import load_passengers
from cabinmatch.score import score

ROOT = Path(__file__).parents[1]
FPS = 15


class Kept(Record):
    """The record, which also writes down what it was told."""

    def __init__(self, folder: Path, setup: setups.Setup, photos: Path):
        super().__init__(folder, setup)
        self.log, self.photos, self.clock, self._twins = [], photos, lambda: 0.0, []

    def _missing_twin(self, door_bag: str) -> str | None:
        twin = super()._missing_twin(door_bag)  # compares looks, which the web demo doesn't have
        self._twins.append(twin)
        return twin

    def apply(self, event: events.Event) -> None:
        with self._lock:
            self._twins.clear()
            shown = self.clock()
            super().apply(event)
            kind = type(event).__name__
            d = {f.name: getattr(event, f.name) for f in fields(event) if f.name not in ("look", "photo")}
            if kind == "BagSeen":
                d["photo"] = event.photo is not None
                if event.photo is not None:
                    shutil.copy(self.folder / "photos" / f"{event.bag}.jpg", self.photos / f"{event.bag}-{self._bags[event.bag]['photo']}.jpg")
            if kind == "DoorSeen":
                d["result"] = {**asdict(event.result), "twins": list(self._twins)}
            before = next((e for e in reversed(self.log) if e["kind"] == kind and e.get("bag", e.get("person")) == d.get("bag", d.get("person"))), None)
            again = before and {**before, "at": 0, "t": 0} == {"kind": kind, "at": 0, **d, "t": 0} and not d.get("photo")
            if not again or kind not in ("BagSeen", "BagLinked", "Scanned"):
                self.log.append({"kind": kind, "at": round(shown, 2), **d})


def plain(x):
    if isinstance(x, np.generic):
        return x.item()
    raise TypeError(type(x))


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("setup")
    p.add_argument("name")
    args = p.parse_args()
    setup = setups.load(ROOT / "setups" / f"{args.setup}.json")
    truth = json.loads(((ROOT / setup.views[0].source).parent / "truth.json").read_text())
    out = ROOT / "site" / "flights" / args.name
    for old in ("photos", "flight.json"):
        shutil.rmtree(out / old, ignore_errors=True) if (out / old).is_dir() else (out / old).unlink(missing_ok=True)
    (out / "photos").mkdir(parents=True)
    detector, looks = load_models()
    with tempfile.TemporaryDirectory() as temp:
        temp = Path(temp)
        record = Kept(temp / "session", setup, out / "photos")
        engine = Engine(setup, [setups.open_source(v, ROOT) for v in setup.views], detector, looks, record.apply, record.known, record.tags)
        roles = [v.role for v in setup.views]
        for role in roles:
            (temp / role).mkdir()
        engine.start()
        # The screen runs a little behind the cameras, so something reported now belongs to an earlier picture.
        record.clock = lambda: max(0.0, time.monotonic() - engine._began - config.SHOWN_BEHIND)
        shown = {role: [] for role in roles}
        n = 0
        while any(v["state"] in ("waiting", "playing") for v in record.snapshot()["views"]):
            time.sleep(max(0, engine._began + config.SHOWN_BEHIND + n / FPS - time.monotonic()))
            for role in roles:
                picture = engine.picture(role)
                if picture and (not shown[role] or shown[role][-1][1] is not picture):
                    (temp / role / f"{n:05}.jpg").write_bytes(picture)
                    shown[role].append((n, picture))
            n += 1
        engine.stop()
        report = score(record.snapshot(), engine.history(), truth)
        print(report, engine.stats(), f"{n} pictures")
        for role in roles:  # one picture every 1/15 s; where none came, the one before stays
            names, now = [], shown[role][0][0]
            have = {k for k, _ in shown[role]}
            for i in range(n):
                now = i if i in have else now
                names.append(f"file '{temp / role / f'{now:05}.jpg'}'\nduration {1 / FPS:.6f}\n")
            (temp / f"{role}.txt").write_text("".join(names))
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", temp / f"{role}.txt", "-r", str(FPS),
                            "-c:v", "libx264", "-preset", "slow", "-crf", "26", "-pix_fmt", "yuv420p", "-g", "30",
                            "-movflags", "+faststart", "-an", out / f"{role}.mp4"], check=True)
        samples = []
        for photo in sorted((out / "samples").glob("*.jpg")):
            answer = find_owner(photo.read_bytes(), record.known_bags(), looks, detector)
            samples.append({"photo": photo.name, "name": photo.stem.replace("-", " ").capitalize(), "matches": [id for id, _ in answer.matches]})
            print(photo.name, answer)
        flight = {
            "flight": config.FLIGHT, "gate": config.GATE, "simulation": setup.simulation, "labels": setup.labels,
            "seconds": round(n / FPS, 2), "views": roles, "samples": samples, "events": record.log,
            "passengers": [asdict(x) for x in load_passengers(labels=setup.labels)]}
        (out / "flight.json").write_text(json.dumps(flight, default=plain, separators=(",", ":")))
        record.end_flight()


if __name__ == "__main__":
    main()
