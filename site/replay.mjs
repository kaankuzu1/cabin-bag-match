// For tests/test_site.py: plays events and decisions through the page's record and prints what it says after each step.
import { readFileSync } from "node:fs";
import { decide, Flight, Refused } from "./record.js";

const { flight, runs } = JSON.parse(readFileSync(0, "utf8"));
const clock = (t) => new Date(Date.UTC(2026, 0, 1, 12, 0, 0) + Math.floor(t * 1000)).toISOString().slice(0, 19);
const out = runs.map((steps) => {
  const record = new Flight(flight, clock, () => "now");
  return steps.map(({ event, ask }) => {
    let refused = null;
    try {
      if (event) record.apply(event);
      else decide(record, ask[0], ask[1]);
    } catch (e) {
      if (!(e instanceof Refused)) throw e;
      refused = e.message;
    }
    return { refused, snapshot: record.snapshot() };
  });
});
process.stdout.write(JSON.stringify(out));
