// Stands in for the app's server: plays a recorded flight and keeps the record in this page. Nothing is sent anywhere.
import { decide, Flight, Refused } from "./record.js";

const NOTHING = { phase: "none", notice: "", passengers: [], bags: [], checks: [], views: [] };
let version = 0;
let runs = 0;
let phase = "none";
export let playing = null; // { name, run, about, urls, record, at, next, paused, rate, over, broken }

const two = (n) => String(n).padStart(2, "0");
const written = (ms) => {
  const d = new Date(ms);
  return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}T${two(d.getHours())}:${two(d.getMinutes())}:${two(d.getSeconds())}.${String(d.getMilliseconds()).padStart(3, "0")}`;
};

/** A whole file, so that playing never has to wait for the network. */
async function fetched(path, hear) {
  const answer = await fetch(path);
  if (!answer.ok) throw new Error();
  const total = Number(answer.headers.get("Content-Length")) || 0;
  if (!answer.body || !total) return answer.blob();
  const parts = [], reader = answer.body.getReader();
  for (let got = 0; ;) {
    const { done, value } = await reader.read();
    if (done) return new Blob(parts, { type: answer.headers.get("Content-Type") ?? "" });
    parts.push(value);
    got += value.length;
    hear(Math.min(1, got / total));
  }
}

const kept = new Map(); // flights already loaded

async function load(name, hear) {
  if (!kept.has(name)) {
    const share = {};
    const report = (view) => (part) => { share[view] = part; hear(((share.gate ?? 0) + (share.door ?? 0)) / 2); };
    const [about, ...videos] = await Promise.all([fetch(`flights/${name}/flight.json`).then((r) => r.json()),
      ...["gate", "door"].map((view) => fetched(`flights/${name}/${view}.mp4`, report(view)))]);
    const urls = Object.fromEntries(["gate", "door"].map((view, i) => [view, URL.createObjectURL(new Blob([videos[i]], { type: "video/mp4" }))]));
    kept.set(name, { about, urls });
  }
  return kept.get(name);
}

export async function start(name, hear = () => {}) {
  let flight;
  try {
    flight = await load(name, hear);
  } catch {
    throw new Error("The flight couldn't be loaded. Check your connection and try again.");
  }
  const walls = new Map(); // when each moment of the recording was played here
  const record = new Flight(flight.about, (t) => written(walls.get(t) ?? Date.now()), () => written(Date.now()).slice(0, 19));
  playing = { name, run: (runs += 1), ...flight, record, walls, last: 0, at: 0, next: 0, paused: false, rate: 1, over: false, broken: false };
  phase = "boarding";
  version += 1;
}

/** Tells the record everything the cameras had reported by this moment of the recording. */
function reach(at) {
  const p = playing;
  p.at = at;
  while (p.next < p.about.events.length && p.about.events[p.next].at <= at) {
    const event = p.about.events[p.next++];
    p.last = Math.max(p.last + 1, Date.now());
    if (!p.walls.has(event.t)) p.walls.set(event.t, p.last);
    p.record.apply(event);
    version += 1;
  }
}

const video = (view) => document.querySelector(`video[data-view="${view}"]`);

/** Keeps both cameras together and the record in step with them. */
export function tick() {
  const p = playing;
  const views = p && !p.over ? ["gate", "door"].map(video) : [];
  if (!views.length || views.some((v) => !v)) return;
  p.broken = views.some((v) => v.error);
  if (p.broken) return;
  for (const v of views) {
    v.muted = true;
    v.playbackRate = p.rate;
    if (p.paused && !v.paused) v.pause();
    if (!p.paused && v.paused && !v.ended) v.play().catch((e) => { if (e.name === "NotAllowedError") p.paused = true; });
  }
  const [gate, door] = views;
  if (!gate.ended && !door.ended && Math.abs(gate.currentTime - door.currentTime) > 0.15) door.currentTime = gate.currentTime;
  if (gate.ended) finish();
  else reach(gate.currentTime);
}

function finish() {
  reach(Infinity);
  Object.assign(playing, { at: playing.about.seconds, over: true });
  version += 1;
}

/** Called from the click itself: some phones only start a video then. */
export function pause(stop) {
  playing.paused = stop;
  tick();
}

export function skip() {
  for (const v of ["gate", "door"].map(video).filter(Boolean)) {
    v.pause();
    v.currentTime = Math.max(0, v.duration - 0.05) || 0;
  }
  finish();
}

function snapshot() {
  if (phase !== "boarding") return { ...NOTHING, phase };
  const s = playing.record.snapshot();
  const photo = (id, address) => address && `flights/${playing.name}/photos/${id}-${address.split("v=")[1]}.jpg`;
  return { ...s, bags: s.bags.map((b) => ({ ...b, photo: photo(b.id, b.photo) })) };
}

/** What the system answered for this photo, among the bags on the record now. */
function lookup({ sample }) {
  const shown = playing.record.shown();
  if (!shown.size) return { matches: [], message: "No bags have been recorded yet." };
  const ids = playing.about.samples.find((s) => s.photo === sample).matches.filter((id) => shown.has(id));
  return { matches: ids.map((id, i) => [id, i ? "Similar" : "Closest match"]), message: ids.length ? "" : "No recorded bag looks like this one." };
}

function answer(path, body) {
  if (path.startsWith("/api/record")) {
    const seen = path.split("seen=")[1];
    return { version: String(version), snapshot: seen === String(version) ? null : snapshot() };
  }
  if (phase !== "boarding") throw new Refused("This flight has ended.");
  if (path === "/api/lookup") return lookup(body);
  if (path === "/api/end") {
    phase = "ended";
    Object.assign(playing, { record: null, over: true }); // the rest stays until the screen has changed
  } else {
    decide(playing.record, path, body);
  }
  version += 1;
  return {};
}

export async function ask(path, { body } = {}) {
  try {
    const result = answer(path, body ? JSON.parse(body) : {});
    return { ok: true, json: async () => result };
  } catch (e) {
    if (!(e instanceof Refused)) console.error(e);
    return { ok: false, json: async () => (e instanceof Refused ? { message: e.message } : {}) };
  }
}

if (typeof document !== "undefined") setInterval(tick, 100);
