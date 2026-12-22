"""The boarding record: who boarded with which bags, what crew corrected, and the rules for taking someone off.

It keeps what the cameras reported and what crew decided apart, and works out the rest from both. That way a crew
decision can't be overwritten by a later camera event, and a "Please check" disappears by itself once it is settled.
"""
import base64
import json
import shutil
import sqlite3
import threading
from collections.abc import Callable
from dataclasses import asdict
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
from PIL import Image

from cabinmatch import config, events, setup as setups
from cabinmatch.appearance import similar
from cabinmatch.door import Known, KnownBag, boarded_without_door
from cabinmatch.scan import load_passengers
from cabinmatch.setup import Setup

DISK_FULL = "The disk is full. New bag photos aren't being saved."
NOT_SAVED = "The disk is full. Changes are kept only while the app is open."
OUTDATED = "A bag was added while you were checking. Look at the list again."


class Refused(Exception):
    """Something crew asked for isn't possible. The message is shown to them as written."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


def _pack(value):
    if isinstance(value, np.ndarray):
        return {"look": base64.b64encode(value.astype(np.float32).tobytes()).decode()}
    raise TypeError(type(value))


def _unpack(d: dict):
    return np.frombuffer(base64.b64decode(d["look"]), np.float32) if d.keys() == {"look"} and isinstance(d["look"], str) else d


def _public(method: Callable) -> Callable:
    """One change at a time, saved and announced when it is complete."""
    def run(self, *args, **kwargs):
        with self._lock:
            if self.phase == "ended":
                raise Refused("This flight has ended.")
            result = method(self, *args, **kwargs)
            self._save()
        self.on_change()
        return result
    run.__name__, run.__doc__ = method.__name__, method.__doc__
    return run


class Record:
    def __init__(self, folder: Path, setup: Setup, _resume: bool = False):
        self.folder, self.setup = Path(folder), setup
        self.on_change: Callable[[], None] = lambda: None
        self.phase, self.notice = "resumed" if _resume else "boarding", ""
        self.began = datetime.now()
        self._lock = threading.RLock()
        self._passengers = {p.id: p for p in load_passengers(labels=setup.labels)}
        # What the cameras and the crew said, by kind and id. Everything here is saved.
        self._people: dict[str, dict] = {}  # at the ticket check: passenger, look, t, left, same_as
        self._bags: dict[str, dict] = {}
        self._door: dict[str, dict] = {}  # at the aircraft door: passenger, sure, candidates, t
        self._offloads: dict[str, dict] = {}  # by passenger: by, at (both None until confirmed)
        self._settled: dict[str, dict] = {}  # by check
        self._views: dict[str, dict] = {v.role: {"state": "waiting", "message": ""} for v in setup.views}
        self._changed: dict[tuple[str, str], None] = {}  # in the order of the changes
        (self.folder / "photos").mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(self.folder / "record.db", check_same_thread=False)
        self._db.execute("PRAGMA synchronous = OFF")  # safe when the app closes; only a power cut could lose something
        if not _resume:
            with self._db:
                self._db.execute("CREATE TABLE item (kind TEXT, id TEXT, data TEXT, PRIMARY KEY (kind, id))")
                about = {"setup": asdict(setup), "began": self.began.isoformat()}
                self._db.execute("INSERT INTO item VALUES ('about', '', ?)", [json.dumps(about)])

    @classmethod
    def resume(cls, folder: Path) -> "Record":
        db = sqlite3.connect(f"file:{Path(folder) / 'record.db'}?mode=rw", uri=True)
        rows = [(kind, id, json.loads(data, object_hook=_unpack)) for kind, id, data in db.execute("SELECT * FROM item ORDER BY rowid")]
        db.close()
        about = next(data for kind, _, data in rows if kind == "about")
        record = cls(folder, setups.from_dict(about["setup"]), _resume=True)
        record.began = datetime.fromisoformat(about["began"])
        for kind, id, data in rows:
            if kind != "about":
                getattr(record, f"_{kind}")[id] = data
        for view in record._views.values():
            view.update(state="stopped", message="Video isn't running. This is the record from before the app closed.")
        return record

    # ----- saving -----
    def _touch(self, kind: str, id: str) -> dict:
        self._changed[(kind, id)] = None
        return getattr(self, f"_{kind}").get(id)

    def _save(self) -> None:
        rows = [(kind, id, json.dumps(getattr(self, f"_{kind}")[id], default=_pack))
                for kind, id in self._changed if id in getattr(self, f"_{kind}")]
        gone = [(kind, id) for kind, id in self._changed if id not in getattr(self, f"_{kind}")]
        try:
            with self._db:
                self._db.executemany(
                    "INSERT INTO item VALUES (?, ?, ?) ON CONFLICT DO UPDATE SET data = excluded.data", rows)
                self._db.executemany("DELETE FROM item WHERE kind = ? AND id = ?", gone)
            self._changed.clear()
            if self.notice == NOT_SAVED:
                self.notice = ""
        except sqlite3.OperationalError:
            self.notice = NOT_SAVED  # what changed stays marked, so the next save tries again

    def _save_photo(self, id: str, photo: np.ndarray) -> bool:
        path = self.folder / "photos" / f"{id}.jpg"
        try:
            Image.fromarray(photo).save(path.with_suffix(".new"), "JPEG", quality=88)
            path.with_suffix(".new").replace(path)
        except OSError:
            path.with_suffix(".new").unlink(missing_ok=True)
            self.notice = DISK_FULL
            return False
        if self.notice == DISK_FULL:
            self.notice = ""
        return True

    def photo(self, bag_id: str) -> Path | None:
        with self._lock:
            known = self.phase != "ended" and self._bags.get(bag_id, {}).get("photo")
        return self.folder / "photos" / f"{bag_id}.jpg" if known else None

    # ----- what the cameras report -----
    def apply(self, event: events.Event) -> None:
        with self._lock:
            if self.phase == "ended":
                return
            getattr(self, f"_on_{type(event).__name__}")(event)
            self._save()
        self.on_change()

    def _person(self, id: str) -> dict:
        self._changed[("people", id)] = None
        return self._people.setdefault(id, {"passenger": None, "look": None, "t": None, "left": False, "same_as": None,
                                            "human": False})

    def _bag(self, id: str) -> dict:
        self._changed[("bags", id)] = None
        return self._bags.setdefault(id, {
            "label": "bag", "color": "", "look": None, "photo": 0, "person": None, "runner_up": None, "sure": False,
            "chosen": False, "choice": None, "not_a_bag": False, "part_of": None, "maybe_part_of": None, "at_door": "waiting",
            "conflicts": [], "not_theirs": [], "removed": False})

    def _on_Scanned(self, e: events.Scanned) -> None:
        person = self._person(e.person)
        if e.look is not None:
            person["look"] = e.look
        if person["t"] is None:
            person["t"] = e.t
            if not person["human"]:
                person["passenger"] = e.passenger

    def _on_Left(self, e: events.Left) -> None:
        if e.person.startswith("door-"):
            return
        person = self._person(e.person)
        person["left"] = True
        if not self.setup.view("door") and boarded_without_door(True, person["passenger"] is not None):
            person["boarded"] = e.t

    def _on_BagSeen(self, e: events.BagSeen) -> None:
        bag = self._bag(e.bag)
        bag.update(label=e.label, color=e.color or bag["color"], look=bag["look"] if e.look is None else e.look)
        if e.photo is not None and self._save_photo(e.bag, e.photo):
            bag["photo"] += 1

    def _on_BagLinked(self, e: events.BagLinked) -> None:
        self._bag(e.bag).update(person=e.owner, runner_up=e.runner_up, sure=e.sure)

    def _on_BagsJoined(self, e: events.BagsJoined) -> None:
        kept, joined = self._bag(e.kept), self._bag(e.joined)
        joined["part_of"], joined["maybe_part_of"] = None, None
        if e.sure is None or (joined["chosen"] and joined["choice"] != self._owner(kept)):
            return
        joined["part_of" if e.sure else "maybe_part_of"] = e.kept
        if e.sure and not joined["removed"]:
            kept["removed"] = False

    def _on_SamePerson(self, e: events.SamePerson) -> None:
        self._person(e.person)["same_as"] = e.other

    def _on_ViewState(self, e: events.ViewState) -> None:
        self._views[e.view] = {"state": e.state, "message": e.message}

    def _on_DoorSeen(self, e: events.DoorSeen) -> None:
        r = e.result
        self._changed[("door", e.person)] = None
        self._door[e.person] = {"passenger": r.passenger, "sure": r.sure, "candidates": r.candidates, "t": e.t, "human": False}
        for state, ids in (("seen", r.seen), ("hidden", r.hidden)):
            for id in ids:
                bag = self._bag(id)
                if not bag["conflicts"]:
                    bag["at_door"] = state
        for reason, id in r.conflicts:
            if reason == "extra_bag":
                id = self._missing_twin(id) or id
            bag = self._bag(id)
            bag["at_door"] = "conflict"
            bag["conflicts"].append([reason, r.passenger])

    def _missing_twin(self, door_bag: str) -> str | None:
        """An extra bag at the door is perhaps the one that a passenger before no longer had."""
        look = self._bags.get(door_bag, {}).get("look")
        if look is None:
            return None
        missing = [(similar(look, b["look"]), id) for id, b in self._bags.items()
                   if b["look"] is not None and any(why == "suitcase_missing" for why, _ in b["conflicts"])]
        alike, id = max(missing, default=(0, None))
        return id if alike >= config.DOOR_BAG_MIN else None

    # ----- working out the rest -----
    def _ticket(self, person: str | None) -> str | None:
        return self._people.get(person, {}).get("passenger")

    def _owner(self, bag: dict) -> str | None:
        if bag["chosen"]:
            return bag["choice"]
        if bag["person"] is None and bag["conflicts"]:
            return bag["conflicts"][0][1]
        return self._ticket(bag["person"])

    def _shown_bags(self) -> dict[str, dict]:
        """Bags on the record: seen at the ticket check, or extra at the door."""
        return {id: b for id, b in self._bags.items() if not b["not_a_bag"] and b["part_of"] is None
                and (not id.startswith("door-") or b["conflicts"] or b["chosen"])}

    def _maybe(self, bag: dict) -> list[str]:
        """Other passengers this bag could belong to."""
        if bag["chosen"]:
            others = []
        else:
            others = [self._ticket(bag["runner_up"])]
        if self._open_conflict(bag):
            others += [who for _, who in bag["conflicts"]]
        owner, out = self._owner(bag), []
        for who in others:
            if who and who != owner and who not in bag["not_theirs"] and who not in out:
                out.append(who)
        return out

    def _open_conflict(self, bag: dict) -> bool:
        return bool(bag["conflicts"]) and bag.get("conflicts_settled", 0) < len(bag["conflicts"])

    def _status(self, passenger: str) -> tuple[str, float | None]:
        if (self._offloads.get(passenger) or {}).get("by"):
            return "offloaded", self._boarded(passenger)
        boarded = self._boarded(passenger)
        if boarded is not None:
            return "boarded", boarded
        return ("ticketed" if any(p["passenger"] == passenger for p in self._people.values()) else "expected"), None

    def _boarded(self, passenger: str) -> float | None:
        times = [d["t"] for d in self._door.values() if d["passenger"] == passenger]
        times += [p["boarded"] for p in self._people.values() if p["passenger"] == passenger and p.get("boarded") is not None]
        return min(times, default=None)

    def _named(self, passenger: str | None) -> str:
        p = self._passengers.get(passenger)
        return f"{p.name} ({p.seat})" if p else "someone without a ticket"

    @staticmethod
    def _bag_name(bag: dict) -> str:
        return f"{bag['color']} {bag['label']}".strip().capitalize()

    def _checks(self) -> list[dict]:
        out = []

        def add(kind, id, passengers, text, bag=None, person=None):
            check = f"{kind}:{id}"
            if check not in self._settled:
                out.append({"id": check, "kind": kind, "passengers": [p for p in dict.fromkeys(passengers) if p],
                            "bag": bag, "person": person, "text": text})
        shown = self._shown_bags()
        for id, bag in shown.items():
            owner, name = self._owner(bag), self._bag_name(bag)
            if owner and self._status(owner)[0] == "offloaded" and not bag["removed"]:
                add("owner_unsure", f"{id}:late:{owner}", [owner],
                    f"{name} was linked to {self._named(owner)} after they were taken off.", id)
            elif owner and not bag["chosen"] and not bag["sure"] and not id.startswith("door-"):
                other = next(iter(self._maybe(bag)), None)
                text = (f"{name} could belong to {self._named(owner)} or {self._named(other)}." if other and other != owner
                        else f"{name} probably belongs to {self._named(owner)}, but the cameras couldn't be sure.")
                add("owner_unsure", f"{id}:{owner}:{other}", [owner, other], text, id)
            first = shown.get(bag["maybe_part_of"])
            if first and not bag["chosen"]:
                add("same_bag", f"{bag['maybe_part_of']}:{id}", [owner, self._owner(first)],
                    f"{name} may be the same bag as the other {self._bag_name(first).lower()}. If it is, choose “Not a bag” on one.", id)
            if self._open_conflict(bag):
                people = list(dict.fromkeys(who for _, who in bag["conflicts"]))
                holder = next((who for why, who in bag["conflicts"] if why != "suitcase_missing" and who != owner), None)
                if holder and owner:
                    text = f"{name} was scanned with {self._named(owner)} but came aboard with {self._named(holder)}."
                elif id.startswith("door-"):
                    text = f"{name} came aboard with {self._named(people[0])} but wasn't seen at the ticket check."
                elif bag["conflicts"][-1][0] == "looks_different":
                    text = f"{name} with {self._named(people[0])} looked different at the aircraft door. Is it the same one?"
                else:
                    text = f"{name} wasn't with {self._named(people[0])} at the aircraft door."
                add("door_conflict", f"{id}:{'+'.join(map(str, people))}", [owner, *people], text, id)
        for id, seen in self._door.items():
            if seen["passenger"] is None:
                add("door_unsure", id, [], "Someone came aboard who couldn't be matched to a passenger.", person=id)
            elif not seen["sure"]:
                names = [self._named(p) for p in seen["candidates"] if p != seen["passenger"]]
                text = f"This was probably {self._named(seen['passenger'])} coming aboard"
                add("door_unsure", id, [seen["passenger"], *seen["candidates"]],
                    f"{text}, but it could be {' or '.join(names)}." if names else f"{text}, but the cameras couldn't be sure.", person=id)
        for id, person in self._people.items():
            before = self._ticket(person["same_as"])
            has_bags = any(b["person"] == id for b in shown.values())
            if before and person["passenger"] != before and (person["passenger"] or has_bags):
                who = self._named(person["passenger"]) if person["passenger"] else "Someone with a bag"
                add("same_person", id, [person["passenger"], before], f"{who} may be {self._named(before)}, seen twice.", person=id)
        return out

    def _blocking(self, passenger: str) -> list[dict]:
        """Checks to settle before this passenger can be taken off. Bags that may be theirs are asked about separately."""
        maybe = {id for id, b in self._shown_bags().items() if passenger in (*self._maybe(b), *b["not_theirs"])}
        return [c for c in self._checks() if passenger in c["passengers"] and c["bag"] not in maybe]

    def _clock(self, t: float | None) -> str | None:
        return None if t is None else (self.began + timedelta(seconds=t)).isoformat(timespec="seconds")

    def snapshot(self) -> dict:
        with self._lock:
            shown, checks = self._shown_bags(), self._checks()
            gate = {p["passenger"]: id for id, p in self._people.items() if p["passenger"]}
            door = {d["passenger"]: id for id, d in self._door.items() if d["passenger"]}
            bags, owned = [], {}
            for id, b in shown.items():
                owner = self._owner(b)
                carrier = self._people.get(b["person"])
                waiting = owner is None and not b["chosen"] and b["person"] is not None and not (carrier and carrier["left"])
                owned.setdefault(owner, []).append(id)
                bags.append({"id": id, "name": self._bag_name(b), "photo": f"/photos/{id}?v={b['photo']}" if b["photo"] else None,
                             "owner": owner, "waiting": waiting, "note": "" if owner or waiting else "No owner found",
                             "maybe": [] if b["removed"] else self._maybe(b), "at_door": b["at_door"], "removed": b["removed"]})
            passengers = []
            for p in self._passengers.values():
                status, boarded = self._status(p.id)
                offload = self._offloads.get(p.id)
                passengers.append({
                    "id": p.id, "seat": p.seat, "name": p.name, "booking": p.booking, "status": status,
                    "boarded_at": self._clock(boarded), "bag_ids": owned.get(p.id, []),
                    "person": gate.get(p.id), "door_person": door.get(p.id),
                    "offload": offload and {**offload, "blocking": [c["id"] for c in self._blocking(p.id)]}})
            return {"flight": config.FLIGHT, "gate": config.GATE, "simulation": self.setup.simulation, "labels": self.setup.labels,
                    "phase": self.phase, "notice": self.notice, "views": [{"view": k, **v} for k, v in self._views.items()],
                    "passengers": passengers, "bags": bags, "checks": checks}

    # ----- for the live pictures -----
    def tags(self) -> dict[str, tuple[str, bool]]:
        """What to write at each person and bag, and whether it needs checking."""
        with self._lock:
            checks = self._checks()
            doubtful = {c["bag"] for c in checks} | {c["person"] for c in checks}
            out = {id: ("", True) for id in doubtful if id}
            for group in (self._people, self._door):
                for id, p in group.items():
                    ticket = self._passengers.get(p["passenger"])
                    if ticket:
                        out[id] = f"{ticket.seat}  {ticket.name}", id in doubtful
                    elif group is self._door or p["t"] is not None:
                        out[id] = "Not recognised" if group is self._door else "No ticket data", id in doubtful
            return out

    # ----- for recognising people and bags -----
    def known(self) -> list[Known]:
        """Ticketed passengers who haven't surely boarded."""
        with self._lock:
            sure = {d["passenger"] for d in self._door.values() if d["sure"]}
            likely = {d["passenger"] for d in self._door.values() if not d["sure"]}
            bags: dict[str | None, list[KnownBag]] = {}
            for id, b in self._shown_bags().items():
                if b["look"] is not None and not id.startswith("door-"):
                    bags.setdefault(self._owner(b), []).append(KnownBag(id, b["label"], b["look"]))
            out = {}
            for p in self._people.values():
                who = p["passenger"]
                if who and p["look"] is not None and p["t"] is not None and who not in sure and self._status(who)[0] != "offloaded":
                    out.setdefault(who, Known(who, p["look"], p["t"], bags.get(who, []), who in likely))
            return list(out.values())

    def known_bags(self) -> list[KnownBag]:
        with self._lock:
            return [KnownBag(id, b["label"], b["look"]) for id, b in self._shown_bags().items() if b["look"] is not None]

    # ----- what crew decide -----
    def _find_bag(self, id: str) -> dict:
        if id not in self._shown_bags():
            raise Refused("This bag is no longer on the record.")
        return self._touch("bags", id)

    def _find_passenger(self, id: str) -> str:
        if id not in self._passengers:
            raise Refused("This passenger isn't on the list.")
        return id

    def _not_offloaded(self, *passengers: str | None) -> None:
        for p in passengers:
            if p and self._status(p)[0] == "offloaded":
                raise Refused(f"{self._named(p)} has already been taken off. Their record can't be changed.")

    def _settle_bag(self, id: str, owner: str | None) -> None:
        for c in self._checks():
            if c["bag"] == id:
                self._changed[("settled", c["id"])] = None
                self._settled[c["id"]] = {}
        bag = self._touch("bags", id)
        bag.update(chosen=True, choice=owner, conflicts_settled=len(bag["conflicts"]), not_theirs=[])

    @_public
    def keep(self, check_id: str) -> None:
        """The suggestion is right as it stands."""
        check = next((c for c in self._checks() if c["id"] == check_id), None)
        if not check:
            raise Refused("This has already been settled.")
        self._changed[("settled", check_id)] = None
        self._settled[check_id] = {}
        if check["bag"] and check["kind"] in ("owner_unsure", "door_conflict"):
            self._settle_bag(check["bag"], self._owner(self._bags[check["bag"]]))
        if check["kind"] == "door_unsure":
            self._touch("door", check["person"])["sure"] = True

    @_public
    def move_bag(self, bag_id: str, passenger_id: str | None) -> None:
        bag = self._find_bag(bag_id)
        if passenger_id is not None:
            self._find_passenger(passenger_id)
        if passenger_id != self._owner(bag):
            self._not_offloaded(passenger_id, self._owner(bag) if bag["removed"] else None)
            bag["removed"] = False
        self._settle_bag(bag_id, passenger_id)

    @_public
    def not_a_bag(self, bag_id: str) -> None:
        bag = self._find_bag(bag_id)
        if bag["removed"]:
            self._not_offloaded(self._owner(bag))
        bag["not_a_bag"] = True

    @_public
    def set_person(self, person_id: str, passenger_id: str) -> None:
        """This person is that passenger. If somebody else was, the two change places."""
        self._find_passenger(passenger_id)
        kind = "door" if person_id in self._door else "people"
        group = getattr(self, f"_{kind}")
        if person_id not in group:
            raise Refused("This person is no longer on the record.")
        person = self._touch(kind, person_id)
        before = person["passenger"]
        self._not_offloaded(before, passenger_id)
        if kind == "door" and self._status(passenger_id)[0] == "expected":
            raise Refused(f"{self._named(passenger_id)} hasn't been scanned at the ticket check.")
        other = next((id for id, p in group.items() if id != person_id and p["passenger"] == passenger_id), None)
        if other and other != person.get("same_as") and passenger_id != before:
            self._touch(kind, other)["passenger"] = before
        person.update(passenger=passenger_id, human=True)
        if kind == "door":
            person["sure"] = True

    # ----- taking a passenger off -----
    def _open_offload(self, passenger: str | None) -> dict:
        offload = self._offloads.get(passenger)
        if not offload or offload["by"]:
            raise Refused("Choose “Passenger is leaving” first.")
        self._changed[("offloads", passenger)] = None
        return offload

    @_public
    def start_offload(self, passenger_id: str) -> None:
        status, _ = self._status(self._find_passenger(passenger_id))
        self._not_offloaded(passenger_id)
        if status == "expected":
            raise Refused(f"{self._named(passenger_id)} hasn't been scanned at the ticket check.")
        self._changed[("offloads", passenger_id)] = None
        self._offloads.setdefault(passenger_id, {"by": None, "at": None})

    @_public
    def tick(self, bag_id: str, removed: bool) -> None:
        bag = self._find_bag(bag_id)
        self._not_offloaded(self._owner(bag))
        self._open_offload(self._owner(bag))
        bag["removed"] = removed

    @_public
    def answer(self, bag_id: str, passenger_id: str, theirs: bool) -> None:
        """Whether a bag that could also be this passenger's is theirs."""
        bag = self._find_bag(bag_id)
        self._open_offload(passenger_id)
        if passenger_id not in self._maybe(bag):
            raise Refused("This has already been settled.")
        if theirs:
            self._settle_bag(bag_id, passenger_id)
        else:
            bag["not_theirs"].append(passenger_id)

    @_public
    def cancel_offload(self, passenger_id: str) -> None:
        self._open_offload(passenger_id)
        del self._offloads[passenger_id]
        for id, bag in self._shown_bags().items():
            if self._owner(bag) == passenger_id:
                self._touch("bags", id)["removed"] = False

    @_public
    def confirm_offload(self, passenger_id: str, crew_name: str, bag_ids: list[str]) -> None:
        """bag_ids is the list the crew member was looking at."""
        offload = self._open_offload(passenger_id)
        shown = self._shown_bags()
        theirs = {id for id, b in shown.items() if self._owner(b) == passenger_id}
        if theirs - set(bag_ids):
            raise Refused(OUTDATED)
        if self._blocking(passenger_id):
            raise Refused("Settle every “Please check” for this passenger first.")
        if any(passenger_id in self._maybe(b) for b in shown.values() if not b["removed"]):
            raise Refused("Answer “Could also be theirs” for every bag first.")
        if not all(shown[id]["removed"] for id in theirs):
            raise Refused("Mark every bag as removed first.")
        if not crew_name.strip():
            raise Refused("Enter your name to confirm.")
        offload.update(by=crew_name.strip(), at=datetime.now().isoformat(timespec="seconds"))

    # ----- the end -----
    def end_flight(self) -> None:
        """Deletes everything recorded. The videos themselves aren't in this folder and stay where they are."""
        with self._lock:
            if self.phase == "ended":
                return
            self.phase, self.notice = "ended", ""
            self._db.close()
            shutil.rmtree(self.folder)
            for group in (self._people, self._bags, self._door, self._offloads, self._settled, self._changed):
                group.clear()
        self.on_change()

    def close(self) -> None:
        with self._lock:
            if self.phase != "ended":
                self._db.close()
