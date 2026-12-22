// The boarding record of src/cabinmatch/record.py, kept in the page: the same rules, the same words, nothing saved.
// tests/test_site.py plays the same events and decisions through both and compares every snapshot.

export class Refused extends Error {}

const unique = (list) => [...new Set(list)];
const capital = (text) => text.charAt(0).toUpperCase() + text.slice(1).toLowerCase();

export class Flight {
  /** `clock` gives the time of day at a number of seconds into the flight, `now` the time of day. Both as "2026-12-22T19:34:12". */
  constructor(flight, clock, now) {
    Object.assign(this, { flight, clock, now, people: new Map(), bags: new Map(), door: new Map(), offloads: new Map(), settled: new Set() });
    this.passengers = new Map(flight.passengers.map((p) => [p.id, p]));
    this.views = new Map(flight.views.map((v) => [v, { state: "waiting", message: "" }]));
  }

  // ----- what the cameras report -----
  apply(e) { this[`on${e.kind}`](e); }

  person(id) {
    if (!this.people.has(id)) this.people.set(id, { passenger: null, t: null, left: false, same_as: null, human: false });
    return this.people.get(id);
  }

  bag(id) {
    if (!this.bags.has(id)) {
      this.bags.set(id, { label: "bag", color: "", photo: 0, person: null, runner_up: null, sure: false, chosen: false, choice: null,
        not_a_bag: false, part_of: null, maybe_part_of: null, at_door: "waiting", conflicts: [], conflicts_settled: 0, not_theirs: [], removed: false });
    }
    return this.bags.get(id);
  }

  onScanned(e) {
    const person = this.person(e.person);
    if (person.t === null) {
      person.t = e.t;
      if (!person.human) person.passenger = e.passenger;
    }
  }

  onLeft(e) {
    if (e.person.startsWith("door-")) return;
    const person = this.person(e.person);
    person.left = true;
    if (!this.views.has("door") && person.passenger !== null) person.boarded = e.t;
  }

  onBagSeen(e) {
    const bag = this.bag(e.bag);
    Object.assign(bag, { label: e.label, color: e.color || bag.color, photo: bag.photo + (e.photo ? 1 : 0) });
  }

  onBagLinked(e) { Object.assign(this.bag(e.bag), { person: e.owner, runner_up: e.runner_up, sure: e.sure }); }

  onBagsJoined(e) {
    const kept = this.bag(e.kept), joined = this.bag(e.joined);
    joined.part_of = joined.maybe_part_of = null;
    if (e.sure === null || (joined.chosen && joined.choice !== this.owner(kept))) return;
    joined[e.sure ? "part_of" : "maybe_part_of"] = e.kept;
    if (e.sure && !joined.removed) kept.removed = false;
  }

  onSamePerson(e) { this.person(e.person).same_as = e.other; }
  onViewState(e) { this.views.set(e.view, { state: e.state, message: e.message }); }

  onDoorSeen(e) {
    const r = e.result, twins = [...r.twins];
    this.door.set(e.person, { passenger: r.passenger, sure: r.sure, candidates: r.candidates, t: e.t, human: false });
    for (const [state, ids] of [["seen", r.seen], ["hidden", r.hidden]]) {
      for (const id of ids) {
        const bag = this.bag(id);
        if (!bag.conflicts.length) bag.at_door = state;
      }
    }
    for (const [reason, id] of r.conflicts) {
      const bag = this.bag((reason === "extra_bag" && twins.shift()) || id);
      bag.at_door = "conflict";
      bag.conflicts.push([reason, r.passenger]);
    }
  }

  // ----- working out the rest -----
  ticket(person) { return this.people.get(person)?.passenger ?? null; }

  owner(bag) {
    if (bag.chosen) return bag.choice;
    if (bag.person === null && bag.conflicts.length) return bag.conflicts[0][1];
    return this.ticket(bag.person);
  }

  shown() {
    return new Map([...this.bags].filter(([id, b]) => !b.not_a_bag && b.part_of === null && (!id.startsWith("door-") || b.conflicts.length || b.chosen)));
  }

  openConflict(bag) { return bag.conflicts.length > 0 && bag.conflicts_settled < bag.conflicts.length; }

  /** Other passengers this bag could belong to. */
  maybe(bag) {
    const others = bag.chosen ? [] : [this.ticket(bag.runner_up)];
    if (this.openConflict(bag)) others.push(...bag.conflicts.map(([, who]) => who));
    const owner = this.owner(bag);
    return unique(others.filter((who) => who && who !== owner && !bag.not_theirs.includes(who)));
  }

  boarded(passenger) {
    const times = [...this.door.values()].filter((d) => d.passenger === passenger).map((d) => d.t);
    times.push(...[...this.people.values()].filter((p) => p.passenger === passenger && p.boarded !== undefined).map((p) => p.boarded));
    return times.length ? Math.min(...times) : null;
  }

  status(passenger) {
    const boarded = this.boarded(passenger);
    if (this.offloads.get(passenger)?.by) return ["offloaded", boarded];
    if (boarded !== null) return ["boarded", boarded];
    return [[...this.people.values()].some((p) => p.passenger === passenger) ? "ticketed" : "expected", null];
  }

  named(passenger) {
    const p = this.passengers.get(passenger);
    return p ? `${p.name} (${p.seat})` : "someone without a ticket";
  }

  bagName(bag) { return capital(`${bag.color} ${bag.label}`.trim()); }

  checks() {
    const out = [];
    const add = (kind, id, passengers, text, bag = null, person = null) => {
      const check = `${kind}:${id}`;
      if (!this.settled.has(check)) out.push({ id: check, kind, passengers: unique(passengers).filter(Boolean), bag, person, text });
    };
    const none = (x) => x ?? "None"; // as Python writes it, so both give a check the same id
    const shown = this.shown();
    for (const [id, bag] of shown) {
      const owner = this.owner(bag), name = this.bagName(bag);
      if (owner && this.status(owner)[0] === "offloaded" && !bag.removed) {
        add("owner_unsure", `${id}:late:${owner}`, [owner], `${name} was linked to ${this.named(owner)} after they were taken off.`, id);
      } else if (owner && !bag.chosen && !bag.sure && !id.startsWith("door-")) {
        const other = this.maybe(bag)[0] ?? null;
        add("owner_unsure", `${id}:${owner}:${none(other)}`, [owner, other], other && other !== owner
          ? `${name} could belong to ${this.named(owner)} or ${this.named(other)}.`
          : `${name} probably belongs to ${this.named(owner)}, but the cameras couldn't be sure.`, id);
      }
      const first = shown.get(bag.maybe_part_of);
      if (first && !bag.chosen) {
        add("same_bag", `${bag.maybe_part_of}:${id}`, [owner, this.owner(first)],
          `${name} may be the same bag as the other ${this.bagName(first).toLowerCase()}. If it is, choose “Not a bag” on one.`, id);
      }
      if (this.openConflict(bag)) {
        const people = unique(bag.conflicts.map(([, who]) => who));
        const holder = bag.conflicts.find(([why, who]) => why !== "suitcase_missing" && who !== owner)?.[1];
        const text = holder && owner ? `${name} was scanned with ${this.named(owner)} but came aboard with ${this.named(holder)}.`
          : id.startsWith("door-") ? `${name} came aboard with ${this.named(people[0])} but wasn't seen at the ticket check.`
            : bag.conflicts.at(-1)[0] === "looks_different" ? `${name} with ${this.named(people[0])} looked different at the aircraft door. Is it the same one?`
              : `${name} wasn't with ${this.named(people[0])} at the aircraft door.`;
        add("door_conflict", `${id}:${people.map(none).join("+")}`, [owner, ...people], text, id);
      }
    }
    for (const [id, seen] of this.door) {
      if (seen.passenger === null) {
        add("door_unsure", id, [], "Someone came aboard who couldn't be matched to a passenger.", null, id);
      } else if (!seen.sure) {
        const names = seen.candidates.filter((p) => p !== seen.passenger).map((p) => this.named(p));
        const text = `This was probably ${this.named(seen.passenger)} coming aboard`;
        add("door_unsure", id, [seen.passenger, ...seen.candidates],
          names.length ? `${text}, but it could be ${names.join(" or ")}.` : `${text}, but the cameras couldn't be sure.`, null, id);
      }
    }
    for (const [id, person] of this.people) {
      const before = this.ticket(person.same_as);
      const hasBags = [...shown.values()].some((b) => b.person === id);
      if (before && person.passenger !== before && (person.passenger || hasBags)) {
        const who = person.passenger ? this.named(person.passenger) : "Someone with a bag";
        add("same_person", id, [person.passenger, before], `${who} may be ${this.named(before)}, seen twice.`, null, id);
      }
    }
    return out;
  }

  /** Checks to settle before this passenger can be taken off. Bags that may be theirs are asked about separately. */
  blocking(passenger) {
    const maybe = new Set([...this.shown()].filter(([, b]) => this.maybe(b).includes(passenger) || b.not_theirs.includes(passenger)).map(([id]) => id));
    return this.checks().filter((c) => c.passengers.includes(passenger) && !maybe.has(c.bag));
  }

  snapshot() {
    const gate = new Map(), door = new Map(), owned = new Map();
    for (const [id, p] of this.people) if (p.passenger) gate.set(p.passenger, id);
    for (const [id, d] of this.door) if (d.passenger) door.set(d.passenger, id);
    const bags = [...this.shown()].map(([id, b]) => {
      const owner = this.owner(b);
      const waiting = owner === null && !b.chosen && b.person !== null && !this.people.get(b.person)?.left;
      owned.set(owner, [...(owned.get(owner) ?? []), id]);
      return { id, name: this.bagName(b), photo: b.photo ? `/photos/${id}?v=${b.photo}` : null, owner, waiting,
        note: owner || waiting ? "" : "No owner found", maybe: b.removed ? [] : this.maybe(b), at_door: b.at_door, removed: b.removed };
    });
    const passengers = [...this.passengers.values()].map((p) => {
      const [status, boarded] = this.status(p.id);
      const offload = this.offloads.get(p.id);
      return { id: p.id, seat: p.seat, name: p.name, booking: p.booking, status, boarded_at: boarded === null ? null : this.clock(boarded),
        bag_ids: owned.get(p.id) ?? [], person: gate.get(p.id) ?? null, door_person: door.get(p.id) ?? null,
        offload: offload ? { ...offload, blocking: this.blocking(p.id).map((c) => c.id) } : null };
    });
    const { flight, gate: at, simulation, labels } = this.flight;
    return { flight, gate: at, simulation, labels, phase: "boarding", notice: "", views: [...this.views].map(([view, v]) => ({ view, ...v })),
      passengers, bags, checks: this.checks() };
  }

  // ----- what crew decide -----
  findBag(id) {
    if (!this.shown().has(id)) throw new Refused("This bag is no longer on the record.");
    return this.bags.get(id);
  }

  findPassenger(id) {
    if (!this.passengers.has(id)) throw new Refused("This passenger isn't on the list.");
    return id;
  }

  notOffloaded(...passengers) {
    for (const p of passengers) {
      if (p && this.status(p)[0] === "offloaded") throw new Refused(`${this.named(p)} has already been taken off. Their record can't be changed.`);
    }
  }

  settleBag(id, owner) {
    for (const c of this.checks()) if (c.bag === id) this.settled.add(c.id);
    const bag = this.bags.get(id);
    Object.assign(bag, { chosen: true, choice: owner, conflicts_settled: bag.conflicts.length, not_theirs: [] });
  }

  keep(id) {
    const check = this.checks().find((c) => c.id === id);
    if (!check) throw new Refused("This has already been settled.");
    this.settled.add(id);
    if (check.bag && ["owner_unsure", "door_conflict"].includes(check.kind)) this.settleBag(check.bag, this.owner(this.bags.get(check.bag)));
    if (check.kind === "door_unsure") this.door.get(check.person).sure = true;
  }

  move(id, { passenger }) {
    const bag = this.findBag(id);
    if (passenger !== null) this.findPassenger(passenger);
    if (passenger !== this.owner(bag)) {
      this.notOffloaded(passenger, bag.removed ? this.owner(bag) : null);
      bag.removed = false;
    }
    this.settleBag(id, passenger);
  }

  notABag(id) {
    const bag = this.findBag(id);
    if (bag.removed) this.notOffloaded(this.owner(bag));
    bag.not_a_bag = true;
  }

  setPerson(id, { passenger }) {
    this.findPassenger(passenger);
    const atDoor = this.door.has(id), group = atDoor ? this.door : this.people;
    const person = group.get(id);
    if (!person) throw new Refused("This person is no longer on the record.");
    const before = person.passenger;
    this.notOffloaded(before, passenger);
    if (atDoor && this.status(passenger)[0] === "expected") throw new Refused(`${this.named(passenger)} hasn't been scanned at the ticket check.`);
    const other = [...group].find(([key, p]) => key !== id && p.passenger === passenger)?.[0];
    if (other && other !== person.same_as && passenger !== before) group.get(other).passenger = before;
    Object.assign(person, { passenger, human: true });
    if (atDoor) person.sure = true;
  }

  // ----- taking a passenger off -----
  openOffload(passenger) {
    const offload = this.offloads.get(passenger);
    if (!offload || offload.by) throw new Refused("Choose “Passenger is leaving” first.");
    return offload;
  }

  startOffload(id) {
    const [status] = this.status(this.findPassenger(id));
    this.notOffloaded(id);
    if (status === "expected") throw new Refused(`${this.named(id)} hasn't been scanned at the ticket check.`);
    if (!this.offloads.has(id)) this.offloads.set(id, { by: null, at: null });
  }

  tick(id, { removed }) {
    const bag = this.findBag(id);
    this.notOffloaded(this.owner(bag));
    this.openOffload(this.owner(bag));
    bag.removed = removed;
  }

  answer(id, { passenger, theirs }) {
    const bag = this.findBag(id);
    this.openOffload(passenger);
    if (!this.maybe(bag).includes(passenger)) throw new Refused("This has already been settled.");
    if (theirs) this.settleBag(id, passenger);
    else bag.not_theirs.push(passenger);
  }

  cancelOffload(id) {
    this.openOffload(id);
    this.offloads.delete(id);
    for (const bag of this.shown().values()) if (this.owner(bag) === id) bag.removed = false;
  }

  confirmOffload(id, { name, bags }) {
    const offload = this.openOffload(id);
    const shown = this.shown();
    const theirs = [...shown].filter(([, b]) => this.owner(b) === id);
    if (theirs.some(([bag]) => !bags.includes(bag))) throw new Refused("A bag was added while you were checking. Look at the list again.");
    if (this.blocking(id).length) throw new Refused("Settle every “Please check” for this passenger first.");
    if ([...shown.values()].some((b) => !b.removed && this.maybe(b).includes(id))) throw new Refused("Answer “Could also be theirs” for every bag first.");
    if (!theirs.every(([, b]) => b.removed)) throw new Refused("Mark every bag as removed first.");
    if (!name.trim()) throw new Refused("Enter your name to confirm.");
    Object.assign(offload, { by: name.trim(), at: this.now() });
  }
}

/** The address each button of the crew screen sends to, and what it does. */
const ROUTES = [[/^\/api\/checks\/(.+)\/keep$/, "keep"], [/^\/api\/bags\/(.+)\/move$/, "move"], [/^\/api\/bags\/(.+)\/not-a-bag$/, "notABag"],
  [/^\/api\/bags\/(.+)\/tick$/, "tick"], [/^\/api\/bags\/(.+)\/answer$/, "answer"], [/^\/api\/people\/(.+)$/, "setPerson"],
  [/^\/api\/passengers\/(.+)\/offload\/start$/, "startOffload"], [/^\/api\/passengers\/(.+)\/offload\/cancel$/, "cancelOffload"],
  [/^\/api\/passengers\/(.+)\/offload\/confirm$/, "confirmOffload"]];

export function decide(flight, path, body) {
  for (const [route, name] of ROUTES) {
    const id = path.match(route)?.[1];
    if (id) return flight[name](decodeURIComponent(id), body);
  }
  throw new Refused("That isn't possible here.");
}
