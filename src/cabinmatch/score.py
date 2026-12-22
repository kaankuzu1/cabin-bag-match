"""Compares what the system recorded with the true answers of a scene. Nothing else may read those answers.

python -m cabinmatch.score --truth scene/out/truth.json --setup "3D boarding" --runs 3
"""
import argparse
import json
import sys
import tempfile
import time
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from cabinmatch import setup as setups
from cabinmatch.tracker import overlap
from cabinmatch.types import Box

SAME = 0.3  # average overlap from which a track shows that person or bag
MOST_UNPLANNED = 2


@dataclass
class Tally:
    correct: list[str] = field(default_factory=list)
    flagged: list[str] = field(default_factory=list)
    wrong_unflagged: list[str] = field(default_factory=list)

    def __str__(self):
        text = f"{len(self.correct)} correct, {len(self.flagged)} flagged, {len(self.wrong_unflagged)} wrong without a flag"
        return "; ".join([text, *self.flagged, *(f"WRONG {w}" for w in self.wrong_unflagged)])


@dataclass
class Report:
    bags_missed: list[str]
    tickets_wrong: list[str]
    links: Tally
    doors: Tally
    planned_flags_missing: list[str]
    unplanned_flags: list[str]

    @property
    def ready(self) -> bool:
        return not (self.bags_missed or self.tickets_wrong or self.links.wrong_unflagged or self.doors.wrong_unflagged
                    or self.planned_flags_missing) and len(self.unplanned_flags) <= MOST_UNPLANNED

    def __str__(self):
        return "\n".join([f"  Bag links:   {self.links}", f"  Door:        {self.doors}",
                          f"  Bags missed: {', '.join(self.bags_missed) or 'none'}",
                          f"  Tickets:     {', '.join(self.tickets_wrong) or 'all right'}",
                          f"  Planned flags missing: {', '.join(self.planned_flags_missing) or 'none'}",
                          f"  Unplanned flags: {len(self.unplanned_flags)}{''.join(f'; {f}' for f in self.unplanned_flags)}",
                          f"  Ready to show: {'yes' if self.ready else 'NO'}"])


def _at(boxes: dict[float, Box], t: float) -> Box | None:
    """Where a track was at time t, from the pictures just before and after."""
    before = max((x for x in boxes if x <= t), default=None)
    after = min((x for x in boxes if x >= t), default=None)
    if before is None or after is None or after - before > 0.5:
        return None
    k = (t - before) / (after - before) if after > before else 0
    return tuple(a + k * (b - a) for a, b in zip(boxes[before], boxes[after]))


def who_is_who(history: dict, truth: dict) -> dict[str, str]:
    """Which true person or bag each track shows, by where they were and when: "gate-4" -> "P2"."""
    found = {}
    for view, tracks in history.items():
        for track, boxes in tracks.items():
            overlaps = {}
            for name, rows in truth["boxes"].get(view, {}).items():
                each = [overlap(box, tuple(true)) for t, *true in rows if (box := _at(boxes, t))]
                if len(each) >= 2:
                    overlaps[name] = sum(each) / len(each)
            best = max(overlaps, key=overlaps.get, default=None)
            if best and overlaps[best] >= SAME:
                found[f"{view}-{track}"] = best
    return found


def score(snapshot: dict, history: dict, truth: dict) -> Report:
    is_really = who_is_who(history, truth)
    people = {p["id"]: p for p in truth["people"]}
    carrier = {b: p["id"] for p in truth["people"] for b in p["bags"]}
    holder = {p["id"]: is_really.get(p["person"]) for p in snapshot["passengers"] if p["person"]}  # passenger -> true person
    checks = snapshot["checks"]
    unsure_bags = {c["bag"] for c in checks if c["kind"] in ("owner_unsure", "same_bag")}
    unsure_people = {c["person"] for c in checks}

    tickets = [f"{passenger} went to {person or 'nobody in the scene'}" for passenger, person in holder.items()
               if person not in people or list(holder.values()).count(person) > 1]
    tickets += [f"{p} has no ticket" for p in people if p not in holder.values()]

    links, recorded = Tally(), defaultdict(list)
    for bag in snapshot["bags"]:
        if bag["id"].startswith("gate-"):
            recorded[is_really.get(bag["id"])].append(bag)
    for true, bags in recorded.items():
        for i, bag in enumerate(sorted(bags, key=lambda b: b["id"] in unsure_bags)):
            owner = holder.get(bag["owner"])
            text = f"{true or bag['id'] + ' (not a bag of the scene)'} -> {owner or 'nobody'}"
            if bag["id"] in unsure_bags or bag["owner"] is None:
                links.flagged.append(text)
            elif true and i == 0 and owner == carrier[true]:
                links.correct.append(text)
            else:
                links.wrong_unflagged.append(text + (" (recorded twice)" if i and true else ""))

    doors, came = Tally(), {}
    for p in snapshot["passengers"]:
        if p["door_person"]:
            came.setdefault(is_really.get(p["door_person"]), []).append(p)
    for person in people:
        if not truth["boxes"].get("door", {}).get(person):
            continue
        matches = came.get(person, [])
        right = len(matches) == 1 and holder.get(matches[0]["id"]) == person
        flagged = any(is_really.get(c["person"]) == person for c in checks if c["kind"] == "door_unsure")
        text = f"{person} as {', '.join(str(holder.get(m['id'])) for m in matches) or 'nobody'}"
        (doors.flagged if flagged else doors.correct if right else doors.wrong_unflagged).append(text)
    doors.wrong_unflagged += [f"{p['id']} boarded, but that was nobody in the scene" for p in came.get(None, [])]

    def really(check: dict) -> tuple[set, str | None]:
        who = {holder.get(p) for p in check["passengers"]} | {is_really.get(check["person"])}
        return who - {None}, is_really.get(check["bag"])
    missing, matched = [], set()
    for flag in truth["planned_flags"]:
        hits = [c["id"] for c in checks if c["kind"] == flag["kind"] and set(flag["people"]) <= really(c)[0]
                and (not flag["bags"] or really(c)[1] in flag["bags"])]
        matched.update(hits)
        if not hits:
            missing.append(f"moment {flag['moment']}")
    allowed = [set(f["people"]) for f in truth["allowed_flags"]]
    unplanned = [c["text"] for c in checks if c["id"] not in matched
                 and not any(really(c)[0] and really(c)[0] <= group for group in allowed)]
    bags = {b["id"] for b in truth["bags"] if truth["boxes"]["gate"].get(b["id"])}
    return Report(sorted(bags - set(recorded)), tickets, links, doors, missing, unplanned)


def run(setup: setups.Setup, models: tuple, base: Path) -> tuple[dict, dict, dict]:
    """Plays the videos through the system in real time, exactly as in the demo."""
    from cabinmatch.engine import Engine
    from cabinmatch.record import Record

    with tempfile.TemporaryDirectory() as folder:
        record = Record(Path(folder) / "session", setup)
        engine = Engine(setup, [setups.open_source(v, base) for v in setup.views], *models, record.apply, record.known, record.tags)
        engine.start()
        try:
            while any(v["state"] in ("waiting", "playing") for v in record.snapshot()["views"]):
                for v in setup.views:
                    engine.picture(v.role)  # the screen is open during a demo, and drawing costs time too
                time.sleep(1 / 15)
        finally:
            engine.stop()
        snapshot, history, stats = record.snapshot(), engine.history(), engine.stats()
        record.end_flight()
    return snapshot, history, stats


def main() -> None:
    from cabinmatch.__main__ import load_models
    from cabinmatch.server import ROOT

    parser = argparse.ArgumentParser(prog="python -m cabinmatch.score")
    parser.add_argument("--truth", type=Path, required=True)
    parser.add_argument("--setup", required=True)
    parser.add_argument("--runs", type=int, default=1)
    args = parser.parse_args()
    truth = json.loads(args.truth.read_text())
    setup = setups.load(ROOT / "setups" / f"{setups.file_name(args.setup)}.json")
    models, ready = load_models(), 0
    for i in range(args.runs):
        snapshot, history, stats = run(setup, models, ROOT)
        report = score(snapshot, history, truth)
        ready += report.ready
        speed = ", ".join(f"{view} {n} a second" for view, n in stats.items())
        failed = [v["message"] for v in snapshot["views"] if v["state"] == "failed"]
        print(f"Run {i + 1} of {args.runs}. Analysed pictures: {speed}. {' '.join(failed)}\n{report}\n", flush=True)
    sys.exit(0 if ready == args.runs else 1)


if __name__ == "__main__":
    main()
