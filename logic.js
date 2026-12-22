// What the crew screen works out from the record. No page, no network.

const fold = (text) => text.toLowerCase().normalize("NFD").replace(/\p{M}/gu, "")
  .replace(/ı/g, "i").replace(/ø/g, "o").replace(/ł/g, "l").replace(/æ/g, "ae").replace(/ß/g, "ss")
  .replace(/[^\p{L}\p{N}]/gu, "");

/** Whether a passenger fits what was typed: a name, a seat or a booking code. */
export function matches(passenger, query) {
  const q = fold(query);
  return q !== "" && [passenger.name, passenger.seat, passenger.booking].some((x) => fold(x).includes(q));
}

export const NO_MATCH = "No passenger matches that name or seat.";

/** The passengers that fit, those whose seat is exactly what was typed first, then those on board. */
export function search(passengers, query) {
  const rank = (p) => (fold(p.seat) === fold(query) ? 0 : p.status === "expected" ? 2 : 1);
  return passengers.filter((p) => matches(p, query)).sort((a, b) => rank(a) - rank(b));
}

/** Bags still on the aircraft, or on their way to it. */
export const bagsAboard = (record) => record.bags.filter((b) => !b.removed).length;

export const ROWS = 30;
export const LETTERS = ["F", "E", "D", "C", "B", "A"];

/** One line per seat letter, each with a place for all 30 rows; null where nobody is booked. */
export function seatRows(passengers) {
  const by = new Map(passengers.map((p) => [p.seat, p]));
  return LETTERS.map((letter) => ({
    letter,
    seats: Array.from({ length: ROWS }, (_, i) => by.get(`${i + 1}${letter}`) ?? null),
  }));
}

export const checksFor = (snapshot, passengerId) => snapshot.checks.filter((c) => c.passengers.includes(passengerId));

/** How a seat looks: offloaded, check, boarded, ticketed or expected. */
export function seatLook(snapshot, passenger) {
  if (passenger.status === "offloaded" && !checksFor(snapshot, passenger.id).length) return "offloaded";
  return checksFor(snapshot, passenger.id).length ? "check" : passenger.status;
}

export const count = (n, one, many = `${one}s`) => (n === 0 ? `No ${many}` : `${n} ${n === 1 ? one : many}`);

export const STATUS = { expected: "Not boarded", ticketed: "Ticket scanned", boarded: "Boarded", offloaded: "Taken off", check: "Please check" };

/** "14C, A. Yilmaz, 2 bags, please check" */
export function seatLabel(snapshot, passenger) {
  const look = seatLook(snapshot, passenger);
  return [passenger.seat, passenger.name, ...(look === "expected" ? [] : [count(passenger.bag_ids.length, "bag").toLowerCase()]),
    STATUS[look].toLowerCase()].join(", ");
}

/** Where taking this passenger off stands. The server has the last word; this decides what the screen offers. */
export function offloadState(snapshot, passengerId) {
  const passenger = snapshot.passengers.find((p) => p.id === passengerId);
  const bags = snapshot.bags.filter((b) => b.owner === passengerId);
  const maybe = snapshot.bags.filter((b) => b.maybe.includes(passengerId));
  const blocking = passenger.offload?.blocking ?? [];
  const open = snapshot.checks.filter((c) => blocking.includes(c.id));
  const left = bags.filter((b) => !b.removed).length;
  const todo = open.length ? "Settle every “Please check” first."
    : maybe.length ? "Answer “Could also be theirs” for every bag first."
      : left ? "Mark every bag as removed first." : "";
  return {
    bags, maybe, open, left, todo, canConfirm: Boolean(passenger.offload) && !todo,
    warnings: snapshot.bags.filter((b) => b.owner === null && !b.waiting && !b.maybe.includes(passengerId)),
  };
}

export const time = (iso) => (iso ? iso.slice(11, 16) : "");

/** Where a bag was seen, in words. asked: crew still have a question about it to answer. */
export function whereSeen(bag, asked = false) {
  if (bag.removed) return "Removed from the cabin";
  if (bag.id.startsWith("door-")) return "Seen at the aircraft door only";
  return { waiting: "Seen at the ticket check", seen: "Seen at the ticket check and aircraft door",
    hidden: "Seen at the ticket check. Not visible at the door", conflict: `Seen at the ticket check${asked ? ". Please check" : ""}` }[bag.at_door];
}
