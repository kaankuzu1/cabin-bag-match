// Setting up: pick videos or cameras, draw the areas on a picture, start.
import { html, get, send } from "./page.js";
import { redraw } from "./main.js";

const ROLES = { gate: "Ticket check", door: "Aircraft door" };
const blank = (role) => ({ role, source: "", starts_after: 0, scanner: null, staff: null, door_line: null, inward: "right" });

let list = null; // saved setups, cameras, an unfinished flight
let edit = null; // the setup being made
let pictures = {}; // by role: image, cuts
let tool = { gate: "scanner", door: "door_line" };
let busy = "";
let problems = [];
let drag = null;

export async function open() {
  Object.assign(tool, { gate: "scanner", door: "door_line" });
  list = null; edit = null; busy = ""; problems = [];
  list = await get("/api/setups");
  redraw();
  while (list && !list.ready && !list.trouble) {
    await new Promise((done) => setTimeout(done, 700));
    list = await get("/api/setups");
    redraw();
  }
}

const part = (path) => path.split("/").at(-1);
const named = (source) => list.cameras.find((c) => c.source === source)?.name ?? part(source);

function savedSetups() {
  return html`<section class="card" data-key="saved"><h2>Saved setups</h2>${list.setups.length ? list.setups.map((s, i) => html`<div class="saved" data-key="${s.name}"><div><strong>${s.name}</strong>
      <small>${s.views.map((v) => `${ROLES[v.role]}: ${named(v.source)}`).join(". ")}${s.simulation && ". 3D simulation"}</small></div>
      <div class="choices"><button class="btn line" data-do="change" data-index="${i}">Change</button>
      <button class="btn" data-do="start" data-index="${i}" ${list.ready && !list.unfinished && !busy ? "" : html`disabled`}>Start</button></div></div>`)
    : html`<p class="empty">None yet. Make one for each recording; it takes a few minutes.</p>`}
    ${!list.ready && !list.trouble && html`<p class="hint" role="status">Getting ready to recognise people and bags. This takes a few seconds.</p>`}
    ${list.trouble && html`<p class="warn">${list.trouble}</p>`}</section>`;
}

function shapes(v) {
  const box = (b, name) => b && html`<rect class="area ${name}" x="${Math.min(b[0], b[2])}" y="${Math.min(b[1], b[3])}" width="${Math.abs(b[2] - b[0])}" height="${Math.abs(b[3] - b[1])}"/>`;
  return html`<svg viewBox="0 0 1 1" preserveAspectRatio="none" aria-hidden="true">${box(v.scanner, "scanner")}${box(v.staff, "staff")}${arrow(v)}</svg>`;
}

function arrow(v) {
  if (!v.door_line) return "";
  const [[ax, ay], [bx, by]] = v.door_line;
  const wide = pictures[v.role]?.ratio ?? 16 / 9;
  // At a right angle to the line as seen on screen, towards the aircraft.
  let [dx, dy] = [-(by - ay), (bx - ax) * wide];
  const length = Math.hypot(dx, dy) || 1, way = v.inward === "right" ? 0.12 : -0.12;
  dx = (dx / length) * way; dy = (dy / length) * way;
  const [mx, my] = [(ax + bx) / 2, (ay + by) / 2], [tx, ty] = [mx + dx / wide, my + dy];
  const head = (turn) => { const c = Math.cos(turn), s = Math.sin(turn); return [tx - ((dx * c - dy * s) * 0.35) / wide, ty - (dx * s + dy * c) * 0.35]; };
  const line = (a, b, c, d) => html`<line class="line" x1="${a}" y1="${b}" x2="${c}" y2="${d}"/>`;
  return html`${line(ax, ay, bx, by)}${line(mx, my, tx, ty)}${line(tx, ty, ...head(0.6))}${line(tx, ty, ...head(-0.6))}`;
}

const HELP = {
  scanner: "Drag over the floor where passengers stand to scan. Their feet decide.",
  staff: "Drag over the place where gate staff stay. People there never become passengers.",
  door_line: "Drag a line across the floor of the doorway. The arrow must point into the aircraft.",
};

function viewCard(v) {
  const p = pictures[v.role];
  const tools = v.role === "gate" ? [["scanner", "Scanner area"], ["staff", "Staff area (optional)"]] : [["door_line", "Door line"]];
  return html`<section class="card" data-key="${v.role}"><h2>${ROLES[v.role]}${v.role === "door" && html` <small>Optional. Without it, passengers count as boarded when they walk on from the ticket check.</small>`}</h2>
    <div class="fields"><div class="grow"><label for="source-${v.role}">Video file</label><input class="field" id="source-${v.role}" data-change="source" data-role="${v.role}" value="${v.source.startsWith("camera:") ? "" : v.source}" placeholder="Choose a file, or paste its path" autocomplete="off"></div>
      <button class="btn line" data-do="choose" data-role="${v.role}">Choose file</button>
      <label>or a camera<select class="field" data-change="source" data-role="${v.role}"><option value="">None</option>${list.cameras.map((c) => html`<option value="${c.source}" ${c.source === v.source ? html`selected` : ""}>${c.name}</option>`)}</select></label>
      ${v.role === "door" && html`<label>Starts later by (seconds)<input class="field short" type="number" min="0" step="0.1" value="${v.starts_after}" data-input="offset"></label>`}</div>
    ${busy === v.role && html`<p class="hint" role="status">Reading the video…</p>`}
    ${p?.cuts && html`<p class="warn">This video has cuts. Tracking needs one unbroken take.</p>`}
    ${p && html`<div class="tools">${tools.map(([id, words]) => html`<button class="tool" data-do="tool" data-role="${v.role}" data-tool="${id}" aria-pressed="${tool[v.role] === id}">${words}</button>`)}
        ${v.role === "door" && v.door_line && html`<button class="tool" data-do="flip">Turn the arrow round</button>`}
        ${v.staff && html`<button class="link" data-do="noStaff">Remove staff area</button>`}</div>
      <p class="hint">${HELP[tool[v.role]]}</p>
      <div class="draw" data-role="${v.role}"><img src="${p.image}" alt="First picture of the ${ROLES[v.role].toLowerCase()}, faces blurred" draggable="false">${shapes(v)}</div>`}</section>`;
}

function editor() {
  return html`<section class="card" data-key="about"><h2>${edit.known ? `Change ${edit.known}` : "New setup"}</h2>
      <div class="fields"><label class="grow">Name<input class="field" data-input="name" value="${edit.name}" autocomplete="off"></label></div>
      <fieldset><legend>Show passengers as</legend>
        <label class="radio"><input type="radio" name="labels" value="neutral" data-change="labels" ${edit.labels === "neutral" ? html`checked` : ""}><span>Numbers, such as “Passenger 12”<small>For a real recording. No invented name ends up on a real person.</small></span></label>
        <label class="radio"><input type="radio" name="labels" value="invented" data-change="labels" ${edit.labels === "invented" ? html`checked` : ""}><span>Invented names</span></label></fieldset>
      <label class="radio"><input type="checkbox" data-change="simulation" ${edit.simulation ? html`checked` : ""}><span>This is a 3D simulation<small>The crew screen says so.</small></span></label></section>
    ${edit.views.map(viewCard)}
    <section class="card" data-key="save">${problems.length > 0 && html`<p>Still to do:</p><ul class="todo">${problems.map((p) => html`<li>${p}</li>`)}</ul>`}
      <div class="choices"><button class="btn" data-do="save" ${problems.length ? html`disabled` : ""}>Save setup</button><button class="btn line" data-do="leave">Cancel</button></div></section>`;
}

export function view(snapshot) {
  if (!list) return html`<p class="empty">Opening…</p>`;
  return html`<div class="setup"><header data-key="head"><h1>Cabin bag match</h1><p>${snapshot.phase === "ended" ? "The flight has ended and everything recorded for it was deleted. The original videos are untouched."
      : "Links cabin bags to the people who bring them aboard."}</p></header>
    ${list.unfinished && html`<section class="card" data-key="unfinished"><h2>The last flight wasn't ended</h2><p class="empty">Its record is still on this Mac. Open it again, or delete it before starting another flight. The video doesn't continue.</p>
      <div class="choices"><button class="btn" data-do="resume">Open the record</button><button class="btn line" data-do="forget">Delete it</button></div></section>`}
    ${edit ? editor() : html`${savedSetups()}<div data-key="new"><button class="btn line" data-do="create">New setup</button></div>`}</div>`;
}

const payload = () => ({ name: edit.name, labels: edit.labels, simulation: edit.simulation, views: edit.views.filter((v) => v.role === "gate" || v.source) });
async function check() { problems = edit ? (await send("/api/problems", payload())).problems : []; }

async function still(v) {
  delete pictures[v.role];
  if (!v.source) return;
  busy = v.role;
  redraw();
  try {
    const p = await send("/api/still", { role: v.role, source: v.source });
    const size = new Image();
    size.src = p.image;
    await size.decode();
    pictures[v.role] = { ...p, ratio: size.naturalWidth / size.naturalHeight };
  } finally {
    busy = "";
  }
}

async function use(role, source) {
  const v = edit.views.find((x) => x.role === role);
  if (source === v.source) return;
  v.source = source;
  await check();
  await still(v);
}

async function begin(saved) {
  edit = { name: "", labels: "neutral", simulation: false, ...structuredClone(saved ?? {}), known: saved?.name };
  edit.views = ["gate", "door"].map((role) => edit.views?.find((v) => v.role === role) ?? blank(role));
  pictures = {};
  await check();
  redraw();
  for (const v of edit.views) await still(v);
}

export const actions = {
  start: async (d) => { busy = "start"; try { await send("/api/session", list.setups[d.index]); } finally { busy = ""; } },
  change: (d) => begin(list.setups[d.index]),
  create: () => begin(),
  leave() { edit = null; },
  resume: () => send("/api/session/resume"),
  async forget() { await send("/api/session/forget"); list = await get("/api/setups"); },
  async save() { await send("/api/setups", payload()); edit = null; list = await get("/api/setups"); },
  async choose(d) {
    const { path } = await send("/api/choose");
    if (!path) return;
    document.querySelector(`#source-${d.role}`).value = path;
    await use(d.role, path);
  },
  source: (d, field) => use(d.role, field.value.trim()),
  name(_, field) { edit.name = field.value; return check(); },
  labels(_, field) { edit.labels = field.value; },
  simulation(_, field) { edit.simulation = field.checked; },
  offset(_, field) { edit.views[1].starts_after = Number(field.value) || 0; },
  tool(d) { tool[d.role] = d.tool; },
  flip() { const v = edit.views[1]; v.inward = v.inward === "right" ? "left" : "right"; },
  noStaff() { edit.views[0].staff = null; },
};

// ----- drawing -----
const place = (e, area) => {
  const r = area.getBoundingClientRect();
  return [(e.clientX - r.left) / r.width, (e.clientY - r.top) / r.height].map((x) => Math.min(1, Math.max(0, x)));
};
document.addEventListener("pointerdown", (e) => {
  const area = e.target.closest?.(".draw");
  if (!area || !edit) return;
  e.preventDefault();
  area.setPointerCapture(e.pointerId);
  const v = edit.views.find((x) => x.role === area.dataset.role);
  drag = { area, v, from: place(e, area), before: v[tool[v.role]] };
});
document.addEventListener("pointermove", (e) => {
  if (!drag) return;
  const { v, from, area } = drag, to = place(e, area);
  v[tool[v.role]] = tool[v.role] === "door_line" ? [from, to] : [...from, ...to];
  redraw();
});
document.addEventListener("pointerup", async (e) => {
  if (!drag) return;
  const { v, from, area, before } = drag, to = place(e, area);
  drag = null;
  if (Math.hypot(to[0] - from[0], to[1] - from[1]) < 0.02) v[tool[v.role]] = before; // a click, not a drawing
  await check();
  redraw();
});
