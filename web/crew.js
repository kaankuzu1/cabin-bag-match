// The crew screen: cameras, seat map, and one passenger at a time.
import { NO_MATCH, bagsAboard, checksFor, count, offloadState, search, seatLabel, seatLook, seatRows, STATUS, time, whereSeen } from "./logic.js";
import { html, send } from "./page.js";
import { redraw } from "./main.js";

const VIEW = { gate: "Ticket check", door: "Aircraft door" };

// What is open on this screen. Everything else comes from the record.
const fresh = () => ({ query: "", panel: "overview", passenger: null, pick: null, pickQuery: "", crewName: "", photo: null, answer: null,
  busy: false, camera: null, ending: false });
let ui = fresh();

export function open() { closeCamera(); ui = fresh(); }

let record; // the snapshot being drawn
const find = (id) => record.passengers.find((p) => p.id === id);
const named = (p) => html`<span class="mono">${p.seat}</span> ${p.name}`;

// ----- pieces -----
const picture = (bag) => html`<div class="photo">${bag.photo ? html`<img src="${bag.photo}" alt="${bag.name}">` : html`<span>No photo</span>`}</div>`;

const bagCard = (bag, actions) => html`<li class="bag ${bag.removed ? "gone" : ""}" data-key="${bag.id}">${picture(bag)}
  <div><strong>${bag.name}</strong><small>${whereSeen(bag)}</small>${actions}</div></li>`;

const bagLinks = (bag) => html`<div class="links"><button class="link" data-do="pickOwner" data-bag="${bag.id}">Change owner</button>
  <button class="link" data-do="notABag" data-bag="${bag.id}">Not a bag</button></div>`;

function checkCard(check) {
  const [first, ...others] = check.passengers.map(find);
  const bag = record.bags.find((b) => b.id === check.bag);
  const keep = (text) => html`<button class="btn small" data-do="keep" data-check="${check.id}">${text}</button>`;
  const buttons = {
    owner_unsure: () => [keep(`Yes, it's ${first?.name}'s`), others.map((p) => html`<button class="btn line small" data-do="move" data-bag="${check.bag}"
        data-passenger="${p.id}">It's ${p.name}'s</button>`), html`<button class="btn line small" data-do="pickOwner" data-bag="${check.bag}">Someone else's</button>`],
    door_conflict: () => [keep(others.length ? `It's ${first?.name}'s` : `Keep it with ${first?.name}`), others.map((p) => html`<button class="btn line small"
        data-do="move" data-bag="${check.bag}" data-passenger="${p.id}">It's ${p.name}'s now</button>`),
      html`<button class="btn line small" data-do="pickOwner" data-bag="${check.bag}">Someone else's</button>`],
    same_bag: () => [html`<button class="btn small" data-do="notABag" data-bag="${check.bag}">Same bag, list it once</button>`,
      html`<button class="btn line small" data-do="keep" data-check="${check.id}">Two different bags</button>`],
    door_unsure: () => [first && keep(`Yes, ${first.name}`), others.map((p) => html`<button class="btn line small" data-do="setPerson" data-person="${check.person}"
        data-passenger="${p.id}">It was ${p.name}</button>`), html`<button class="btn line small" data-do="pickPerson" data-person="${check.person}">${first ? "Someone else" : "Choose passenger"}</button>`,
      !first && html`<button class="btn line small" data-do="keep" data-check="${check.id}">Not a passenger</button>`],
    same_person: () => [html`<button class="btn small" data-do="setPerson" data-person="${check.person}" data-passenger="${check.passengers.at(-1)}">Same person</button>`,
      html`<button class="btn line small" data-do="keep" data-check="${check.id}">Two different people</button>`],
  }[check.kind]();
  return html`<li class="warn" data-key="${check.id}">${bag?.photo && picture(bag)}<div><span class="tag check">Please check</span><p>${check.text}</p></div>
    <div class="choices">${buttons}</div></li>`;
}

const checkList = (checks) => checks.length > 0 && html`<ul class="plain" data-key="checks">${checks.map(checkCard)}</ul>`;

const who = (p) => html`<div class="who"><span class="big mono">${p.seat}</span><span><strong>${p.name}</strong>
  <small>Booking <span class="mono">${p.booking}</span>${p.boarded_at && `, boarded ${time(p.boarded_at)}`}</small></span></div>`;

const back = (text = "Back to all") => html`<button class="back" data-do="${text === "Back to all" ? "overview" : "closePanel"}">${text}</button>`;

/** A list of passengers to choose from, for a bag or for a person. */
function picker() {
  const { bag, person } = ui.pick;
  const able = record.passengers.filter((p) => p.status !== "offloaded");
  const people = ui.pickQuery ? search(able, ui.pickQuery) : able.filter((p) => p.status !== "expected");
  const thing = bag && record.bags.find((b) => b.id === bag);
  return html`<section class="sheet" data-key="picker" aria-label="Choose a passenger">${back("Cancel")}
    <h2>${bag ? `Whose is the ${thing?.name.toLowerCase() ?? "bag"}?` : "Who is this person?"}</h2>
    ${thing && html`<div class="wide">${picture(thing)}</div>`}
    <input class="field" id="pick" type="search" data-input="pickQuery" placeholder="Search name or seat" aria-label="Search name or seat" autocomplete="off">
    <ul class="plain rows">${people.slice(0, 40).map((p) => html`<li data-key="${p.id}"><button class="row" data-do="picked" data-passenger="${p.id}">
      <span class="seat mono">${p.seat}</span><span>${p.name}<small>${STATUS[p.status]}</small></span></button></li>`)}
      ${!people.length && html`<li class="empty">${ui.pickQuery ? NO_MATCH : "Nobody has been scanned yet."}</li>`}</ul>
    ${bag && html`<button class="btn line full" data-do="picked">No owner</button>`}</section>`;
}

// ----- the panel on the right -----
function overview() {
  const unowned = record.bags.filter((b) => b.owner === null && !b.waiting);
  const recent = record.passengers.filter((p) => p.boarded_at).sort((a, b) => b.boarded_at.localeCompare(a.boarded_at)).slice(0, 8);
  return html`<section class="sheet" data-key="overview" aria-label="Overview">
    ${record.checks.length > 0 && html`<h2>${count(record.checks.length, "thing")} to check</h2>${checkList(record.checks)}`}
    ${unowned.length > 0 && html`<h2>No owner found</h2><ul class="plain bags">${unowned.map((b) => bagCard(b, bagLinks(b)))}</ul>`}
    <h2>Boarded <small>Newest first</small></h2>
    ${recent.length ? html`<ul class="plain rows">${recent.map((p) => html`<li data-key="${p.id}"><button class="row" data-do="passenger" data-passenger="${p.id}">
        <span class="seat mono">${p.seat}</span><span>${p.name}<small>${count(p.bag_ids.length, "bag")}, ${time(p.boarded_at)}</small></span></button></li>`)}</ul>`
      : html`<p class="empty">Nobody has boarded yet. Passengers appear here as they walk past the cameras.</p>`}</section>`;
}

function passengerSheet() {
  const p = find(ui.passenger);
  const bags = record.bags.filter((b) => b.owner === p.id);
  const look = seatLook(record, p);
  const checks = checksFor(record, p.id);
  if (p.offload && !p.offload.by) return offloadSheet(p);
  return html`<section class="sheet" data-key="passenger-${p.id}" aria-label="Passenger ${p.name}">${back()}${who(p)}
    ${p.status === "offloaded" ? html`<p class="done">${bags.length ? `${bags.length} of ${count(bags.length, "bag")} removed` : "No bags to remove"}.
        Confirmed by ${p.offload.by} at ${time(p.offload.at)}.</p>` : html`<span class="tag ${look}">${STATUS[look === "check" ? p.status : look]}</span>`}
    ${checkList(checks)}
    ${bags.length ? html`<ul class="plain bags">${bags.map((b) => bagCard(b, p.status !== "offloaded" && bagLinks(b)))}</ul>`
      : html`<p class="empty">${p.status === "expected" ? "This passenger hasn't been to the ticket check yet." : "No bags were seen with this passenger."}</p>`}
    ${!["offloaded", "expected"].includes(p.status) && html`<div class="acts"><button class="btn full" data-do="startOffload" data-passenger="${p.id}">Passenger is leaving</button>
      ${p.person && html`<button class="link" data-do="pickPerson" data-person="${p.person}">This isn't ${p.name}. Change passenger</button>`}</div>`}</section>`;
}

function offloadSheet(p) {
  const s = offloadState(record, p.id);
  const removed = s.bags.length - s.left;
  return html`<section class="sheet" data-key="offload-${p.id}" aria-label="Leaving the aircraft: ${p.name}">
    <button class="back" data-do="cancelOffload" data-passenger="${p.id}">Cancel, passenger stays</button>${who(p)}
    ${checkList(s.open)}
    <h2>Leaving the aircraft: ${s.bags.length ? `${removed} of ${count(s.bags.length, "bag")} removed` : "no bags to remove"}</h2>
    ${s.bags.length > 0 && html`<div class="prog"><div style="width:${(removed / s.bags.length) * 100}%"></div></div>`}
    ${s.bags.length ? html`<ul class="plain bags">${s.bags.map((b) => bagCard(b, html`<button class="tick" data-do="tick" data-bag="${b.id}" data-removed="${!b.removed}"
        aria-pressed="${b.removed}">${b.removed ? "Removed" : "Mark as removed"}</button>`))}</ul>` : html`<p class="empty">No bags were seen with this passenger.</p>`}
    ${s.maybe.length > 0 && html`<h2>Could also be theirs</h2><ul class="plain bags">${s.maybe.map((b) => bagCard(b, html`<small>Now linked to ${find(b.owner)?.name ?? "nobody"}</small>
      <div class="choices"><button class="btn small" data-do="answer" data-bag="${b.id}" data-passenger="${p.id}" data-theirs="yes">Theirs</button>
      <button class="btn line small" data-do="answer" data-bag="${b.id}" data-passenger="${p.id}">Not theirs</button></div>`))}</ul>`}
    ${s.warnings.length > 0 && html`<div class="note">${count(s.warnings.length, "bag")} on board ${s.warnings.length === 1 ? "has" : "have"} no owner yet. Ask the passenger if one is theirs.
      <ul class="plain bags">${s.warnings.map((b) => bagCard(b, html`<button class="link" data-do="move" data-bag="${b.id}" data-passenger="${p.id}">It's theirs</button>`))}</ul></div>`}
    <p class="empty">Ask the passenger if they have anything else. Small items may not be on camera.</p>
    <form data-do="confirmOffload" data-passenger="${p.id}"><label for="crew">Your name</label>
      <input class="field" id="crew" data-key="crew-${p.id}" data-input="crewName" autocomplete="off">
      <button class="btn full" ${s.canConfirm && ui.crewName.trim() ? "" : html`disabled`}>${s.bags.length ? "Confirm all bags removed" : "Confirm there are no bags"}</button>
      <p class="hint">${s.todo || (!ui.crewName.trim() && "Enter your name to confirm.")}</p></form></section>`;
}

function photoSheet() {
  const { photo, answer, camera, busy } = ui;
  return html`<section class="sheet" data-key="photo" aria-label="Whose bag is this?">${back()}<h2>Whose bag is this?</h2>
    ${camera ? html`<div class="shot" data-key="camera"><video id="camera" data-own autoplay playsinline muted></video></div>
        <div class="choices"><button class="btn" data-do="takePhoto">Take photo</button><button class="btn line" data-do="stopCamera">Cancel</button></div>`
      : photo ? html`<div class="shot" data-key="shot"><img src="${photo}" alt="The photo of the bag"></div>`
        : html`<p class="empty">Take a photo of the bag, or choose one. It is compared with every bag seen at boarding and isn't saved.</p>`}
    ${busy && html`<p class="empty" role="status">Comparing with the bags on board…</p>`}
    ${answer && html`<div role="status"><p class="empty">${answer.message || (answer.matches.length === 1 ? "One bag looks like this. Compare the photos."
      : `${answer.matches.length} bags look like this. Compare the photos and pick the owner.`)}</p>
      <ul class="plain bags">${answer.matches.map(([id, words]) => {
        const bag = record.bags.find((b) => b.id === id);
        const owner = bag && find(bag.owner);
        return bag && html`<li class="bag" data-key="${id}">${picture(bag)}<div>${owner ? named(owner) : "No owner found"}<small>${words}. ${bag.name}</small>
          ${owner ? html`<button class="tick" data-do="passenger" data-passenger="${owner.id}">This is the owner</button>`
            : html`<button class="tick" data-do="pickOwner" data-bag="${id}">Choose owner</button>`}</div></li>`;
      })}</ul></div>`}
    ${!camera && !busy && html`<div class="acts">${answer?.matches.length > 0 && html`<button class="btn line full" data-do="noneOfThese">None of these</button>`}
      <button class="btn ${photo ? "line" : ""} full" data-do="startCamera">${photo ? "Take another photo" : "Take a photo"}</button>
      <label class="btn line full file">Choose a photo<input type="file" accept="image/jpeg,image/png" data-change="choosePhoto"></label></div>`}</section>`;
}

// ----- the rest of the screen -----
function camera(view) {
  const stopped = view.state !== "playing" && view.message;
  return html`<figure class="cam" data-key="${view.view}">${record.phase === "boarding" && html`<img src="/video/${view.view}" alt="Live picture from the ${VIEW[view.view].toLowerCase()} camera, faces blurred">`}
    <figcaption>${VIEW[view.view]}</figcaption>${stopped && html`<p class="state">${view.message}</p>`}</figure>`;
}

function seatMap() {
  const seat = (p) => {
    if (!p) return html`<span class="st"></span>`;
    const look = seatLook(record, p);
    const chosen = p.id === ui.passenger && ui.panel === "passenger";
    const label = seatLabel(record, p);
    return html`<button class="st ${look} ${chosen ? "sel" : ""}" data-key="${p.seat}" data-do="passenger" data-passenger="${p.id}" data-seat="${p.seat}"
      tabindex="${p.seat === (ui.seat ?? "1F") ? 0 : -1}" aria-label="${label}" title="${label}">${look !== "expected" && p.bag_ids.slice(0, 3).map(() => html`<i></i>`)}</button>`;
  };
  return html`<section class="box" aria-label="Seat map"><h2>Cabin <small>Rows 1 to 30, front on the left</small></h2>
    <div class="cabin"><div class="plane"><span></span>${Array.from({ length: 30 }, (_, i) => html`<span class="lab mono">${i + 1}</span>`)}
      ${seatRows(record.passengers).map((row, i) => html`${i === 3 && html`<div class="aisle">Aisle</div>`}<span class="lab mono">${row.letter}</span>${row.seats.map(seat)}`)}</div></div>
    <div class="key"><span><span class="st boarded"><i></i></span>Boarded, one mark per bag</span><span><span class="st ticketed"></span>Ticket scanned</span>
      <span><span class="st check"></span>Please check</span><span><span class="st offloaded"></span>Taken off</span><span><span class="st"></span>Not boarded</span></div></section>`;
}

function searchBox() {
  const found = ui.query.trim() ? search(record.passengers, ui.query) : null;
  return html`<div class="search"><input id="search" type="search" data-input="query" placeholder="Search name or seat" aria-label="Search name or seat" autocomplete="off">
    ${found && html`<ul class="found plain rows">${found.slice(0, 8).map((p) => html`<li data-key="${p.id}"><button class="row" data-do="passenger" data-passenger="${p.id}">
      <span class="seat mono">${p.seat}</span><span>${p.name}<small>${STATUS[seatLook(record, p)]}${p.bag_ids.length > 0 && `, ${count(p.bag_ids.length, "bag")}`}</small></span></button></li>`)}
      ${!found.length && html`<li class="empty">${NO_MATCH}</li>`}</ul>`}</div>`;
}

export function view(snapshot) {
  record = snapshot;
  const bags = bagsAboard(record);
  const aboard = record.passengers.filter((p) => p.status === "boarded").length;
  const panel = ui.pick ? picker() : { overview, passenger: passengerSheet, photo: photoSheet }[ui.panel]();
  return html`<header class="top" data-key="top"><div class="flight"><b class="mono">${record.flight}</b><span>Gate ${record.gate}</span>${record.simulation && html`<span class="tag sim">3D simulation</span>`}</div>
      <div class="count"><b class="mono">${aboard}</b> of ${record.passengers.length} boarded, <b class="mono">${bags}</b> ${bags === 1 ? "bag" : "bags"}</div>
      ${searchBox()}<button class="btn line" data-do="photo">Whose bag is this?</button><button class="btn quiet" data-do="end">End flight</button></header>
    <div class="grid" data-key="grid"><div class="stack"><div class="${record.views.length > 1 ? "two" : "one"}">${record.views.map(camera)}</div>${seatMap()}</div><div class="side">${panel}</div></div>
    <p class="sample" data-key="sample">Passenger data is invented: ${record.labels === "neutral" ? "seats and booking codes" : "names, seats and booking codes"} don't belong to real people, and the ticket scan is simulated.
      Faces are blurred.${record.simulation && " The boarding scene is a 3D simulation; finding people and bags in it is real."}</p>
    ${ui.ending && html`<div class="veil" data-key="end"><div class="dialog" role="alertdialog" aria-modal="true" aria-labelledby="end-title" aria-describedby="end-text">
      <h2 id="end-title">End flight ${record.flight}?</h2><p id="end-text">This deletes everything recorded for this flight from this Mac: bag photos, matches, passenger assignments and who was taken off. The original video files aren't deleted.</p>
      <div class="choices"><button class="btn" data-do="keepGoing" id="keep-going">Keep the flight open</button><button class="btn danger" data-do="endNow">End flight and delete</button></div></div></div>`}`;
}

/** After each drawing: things HTML alone can't say. */
let focus = null;
export function drawn() {
  const video = document.querySelector("#camera");
  if (video && ui.camera && video.srcObject !== ui.camera) video.srcObject = ui.camera;
  if (focus) {
    document.querySelector(focus)?.focus();
    focus = null;
  }
}

function closeCamera() {
  ui?.camera?.getTracks().forEach((t) => t.stop());
  if (ui) ui.camera = null;
}

async function compare(blob) {
  if (ui.photo) URL.revokeObjectURL(ui.photo);
  ui.photo = URL.createObjectURL(blob);
  ui.answer = null;
  ui.busy = true;
  redraw();
  try {
    ui.answer = await send("/api/lookup", blob);
  } finally {
    ui.busy = false;
  }
}

function go(panel, passenger = null) {
  if (passenger !== ui.passenger) ui.crewName = ""; // each confirmation is signed anew
  if (panel !== "photo") closeCamera();
  Object.assign(ui, { panel, passenger, pick: null, pickQuery: "" });
}

function setField(id, value) {
  const field = document.querySelector(id);
  if (field) field.value = value;
}

export const actions = {
  query(_, field) { ui.query = field.value; },
  pickQuery(_, field) { ui.pickQuery = field.value; },
  crewName(_, field) { ui.crewName = field.value; },
  overview() { go("overview"); },
  closePanel() { ui.pick = null; ui.pickQuery = ""; },
  passenger(d) {
    go("passenger", d.passenger);
    ui.seat = find(d.passenger).seat;
    ui.query = "";
    setField("#search", "");
    focus = ".sheet .back";
  },
  pickOwner(d) { ui.pick = { bag: d.bag }; ui.pickQuery = ""; focus = "#pick"; },
  pickPerson(d) { ui.pick = { person: d.person }; ui.pickQuery = ""; focus = "#pick"; },
  async picked(d) {
    const { bag, person } = ui.pick;
    await (bag ? send(`/api/bags/${bag}/move`, { passenger: d.passenger ?? null }) : send(`/api/people/${person}`, { passenger: d.passenger }));
    actions.closePanel();
    if (d.passenger && ui.panel === "passenger") go("passenger", d.passenger);
  },
  keep: (d) => send(`/api/checks/${encodeURIComponent(d.check)}/keep`),
  move: (d) => send(`/api/bags/${d.bag}/move`, { passenger: d.passenger }),
  notABag: (d) => send(`/api/bags/${d.bag}/not-a-bag`),
  setPerson: (d) => send(`/api/people/${d.person}`, { passenger: d.passenger }),
  async startOffload(d) { ui.crewName = ""; await send(`/api/passengers/${d.passenger}/offload/start`); focus = ".sheet .back"; },
  cancelOffload: (d) => send(`/api/passengers/${d.passenger}/offload/cancel`),
  tick: (d) => send(`/api/bags/${d.bag}/tick`, { removed: d.removed === "true" }),
  answer: (d) => send(`/api/bags/${d.bag}/answer`, { passenger: d.passenger, theirs: d.theirs === "yes" }),
  confirmOffload(d, _, snapshot) {
    return send(`/api/passengers/${d.passenger}/offload/confirm`, { name: ui.crewName, bags: offloadState(snapshot, d.passenger).bags.map((b) => b.id) });
  },
  photo() { go("photo"); Object.assign(ui, { photo: null, answer: null }); focus = ".sheet .back"; },
  noneOfThese() { ui.answer = { matches: [], message: "None of the recorded bags. Try a photo from the side the camera saw, or search by name." }; },
  async startCamera() {
    try {
      ui.camera = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment", width: { ideal: 1280 } } });
    } catch {
      throw new Error("The camera couldn't be opened. Allow it in the browser, or choose a photo instead.");
    }
    Object.assign(ui, { photo: null, answer: null });
  },
  stopCamera: closeCamera,
  async takePhoto() {
    const video = document.querySelector("#camera");
    const canvas = Object.assign(document.createElement("canvas"), { width: video.videoWidth, height: video.videoHeight });
    canvas.getContext("2d").drawImage(video, 0, 0);
    const blob = await new Promise((done) => canvas.toBlob(done, "image/jpeg", 0.92));
    closeCamera();
    if (blob) await compare(blob);
  },
  async choosePhoto(_, field) {
    const [file] = field.files;
    field.value = "";
    if (file) await compare(file);
  },
  end() { ui.ending = true; focus = "#keep-going"; },
  keepGoing() { ui.ending = false; focus = '[data-do="end"]'; },
  async endNow() { ui.ending = false; await send("/api/end"); },
};

/** Arrow keys move around the seat map and down the search results; Escape goes back. */
export function key(e, act) {
  if (ui.ending) {
    const buttons = [...document.querySelectorAll(".dialog button")];
    if (e.key === "Escape") act("keepGoing", {});
    if (e.key === "Tab") {
      e.preventDefault();
      buttons[(buttons.indexOf(document.activeElement) + 1) % buttons.length].focus();
    }
    return;
  }
  const seat = e.target.dataset?.seat;
  if (seat) {
    const letters = "FEDCBA";
    const row = parseInt(seat, 10), line = letters.indexOf(seat.at(-1));
    const next = { ArrowLeft: [row - 1, line], ArrowRight: [row + 1, line], ArrowUp: [row, line - 1], ArrowDown: [row, line + 1] }[e.key];
    const button = next && document.querySelector(`[data-seat="${next[0]}${letters[next[1]]}"]`);
    if (button) {
      e.preventDefault();
      ui.seat = button.dataset.seat;
      redraw();
      button.focus();
    }
    return;
  }
  const list = e.target.closest?.(".search, .sheet");
  if (!list) return;
  if (e.key === "Escape" && list.matches(".search")) {
    ui.query = "";
    setField("#search", "");
    redraw();
    document.querySelector("#search").focus();
  }
  if (e.key === "Enter" && e.target.type === "search") {
    e.preventDefault();
    list.querySelector(".row")?.click();
  }
  if (["ArrowDown", "ArrowUp"].includes(e.key) && (e.target.type === "search" || e.target.matches(".row"))) {
    const all = [list.querySelector("input[type=search]"), ...list.querySelectorAll(".row")].filter(Boolean);
    const next = all[all.indexOf(e.target) + (e.key === "ArrowDown" ? 1 : -1)];
    if (next) { e.preventDefault(); next.focus(); }
  }
}
