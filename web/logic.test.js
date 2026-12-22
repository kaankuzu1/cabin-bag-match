import assert from "node:assert/strict";
import test from "node:test";
import { bagsAboard, matches, offloadState, search, seatLabel, seatLook, seatRows, whereSeen } from "./logic.js";

const passenger = (id, seat, name, more = {}) =>
  ({ id, seat, name, booking: "QX7M2P", status: "boarded", bag_ids: [], offload: null, ...more });
const bag = (id, owner, more = {}) => ({ id, owner, maybe: [], removed: false, waiting: false, at_door: "seen", ...more });
const record = (more = {}) => ({ passengers: [passenger("p1", "14C", "A. Yilmaz", { offload: { by: null, blocking: [] } })],
  bags: [], checks: [], ...more });

test("search ignores case, accents, the dotless i and spaces", () => {
  for (const [name, typed] of [["A. Yılmaz", "yilmaz"], ["A. Yilmaz", "YILMAZ"], ["A. Yilmaz", "yılmaz"], ["A. Yilmaz", "Yİlmaz"],
    ["E. Novotná", "novotna"], ["E. Novotna", "Novotná"], ["C. Van Dalen", "vandalen"], ["Ø. Sørensen", "sorensen"], ["A. Yilmaz", "14 c"],
    ["A. Yilmaz", "14C"], ["A. Yilmaz", "a yil"], ["A. Yilmaz", "qx7"]]) {
    assert.ok(matches(passenger("p1", "14C", name), typed), `${typed} finds ${name}`);
  }
  assert.ok(!matches(passenger("p1", "14C", "A. Yilmaz"), "okafor"));
  assert.ok(!matches(passenger("p1", "14C", "A. Yilmaz"), "  "));
});

test("an exact seat comes first", () => {
  const all = [passenger("p1", "11A", "A. One"), passenger("p2", "21A", "B. Two"), passenger("p3", "1A", "C. Three", { status: "expected" })];
  assert.deepEqual(search(all, "1a").map((p) => p.seat), ["1A", "11A", "21A"]);
});

test("30 rows of 6 seats", () => {
  const rows = seatRows([passenger("p1", "14C", "A. Yilmaz")]);
  assert.equal(rows.length, 6);
  assert.ok(rows.every((r) => r.seats.length === 30));
  assert.equal(rows.find((r) => r.letter === "C").seats[13].id, "p1");
});

test("a seat shows what matters most", () => {
  const p = passenger("p1", "14C", "A. Yilmaz", { bag_ids: ["a", "b"] });
  const check = { passengers: ["p1"] };
  assert.equal(seatLook(record(), p), "boarded");
  assert.equal(seatLook(record({ checks: [check] }), p), "check");
  assert.equal(seatLook(record(), { ...p, status: "offloaded" }), "offloaded");
  assert.equal(seatLook(record({ checks: [check] }), { ...p, status: "offloaded" }), "check");
  assert.equal(seatLabel(record({ checks: [check] }), p), "14C, A. Yilmaz, 2 bags, please check");
  assert.equal(seatLabel(record(), { ...p, status: "expected", bag_ids: [] }), "14C, A. Yilmaz, not boarded");
});

test("confirming needs every bag removed", () => {
  assert.equal(offloadState(record({ bags: [bag("a", "p1")] }), "p1").canConfirm, false);
  assert.equal(offloadState(record({ bags: [bag("a", "p1")] }), "p1").left, 1);
  assert.equal(offloadState(record({ bags: [bag("a", "p1", { removed: true })] }), "p1").canConfirm, true);
  assert.equal(offloadState(record(), "p1").canConfirm, true);
});

test("open checks and bags that may be theirs come first, bags without an owner only warn", () => {
  const checks = [{ id: "c1", passengers: ["p1"] }];
  const blocked = record({ checks });
  blocked.passengers[0].offload.blocking = ["c1"];
  assert.match(offloadState(blocked, "p1").todo, /Settle/);
  const maybe = offloadState(record({ bags: [bag("a", "p2", { maybe: ["p1"] })] }), "p1");
  assert.equal(maybe.canConfirm, false);
  assert.match(maybe.todo, /Could also be theirs/);
  const unowned = offloadState(record({ bags: [bag("a", null), bag("b", null, { waiting: true })] }), "p1");
  assert.deepEqual([unowned.canConfirm, unowned.warnings.map((b) => b.id)], [true, ["a"]]);
});

test("where a bag was seen", () => {
  assert.equal(whereSeen(bag("gate-1", "p1", { at_door: "hidden" })), "Seen at the ticket check. Not visible at the door");
  assert.equal(whereSeen(bag("gate-1", "p1", { at_door: "conflict" }), true), "Seen at the ticket check. Please check");
  assert.equal(whereSeen(bag("gate-1", "p1", { at_door: "conflict" })), "Seen at the ticket check");
  assert.equal(whereSeen(bag("door-1", "p1", { at_door: "conflict" })), "Seen at the aircraft door only");
});

test("a removed bag no longer counts as on board", () => {
  assert.equal(bagsAboard(record({ bags: [bag("a", "p1", { removed: true }), bag("b", "p1"), bag("c", null)] })), 2);
});
