// The small parts every screen shares: safe HTML, updating the page in place, and talking to the server.
import { ask } from "./server.js";

class Html {
  constructor(text) { this.text = text; }
  toString() { return this.text; }
}
const escape = (x) => String(x).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const fill = (x) => (x instanceof Html ? x.text : Array.isArray(x) ? x.map(fill).join("") : x === null || x === undefined || x === false ? "" : escape(x));

/** html`<b>${name}</b>` escapes everything that isn't html itself. */
export const html = (parts, ...values) => new Html(parts.reduce((all, part, i) => all + fill(values[i - 1]) + part));

function same(a, b) {
  return a.nodeType === b.nodeType && a.nodeName === b.nodeName && (a.dataset?.key ?? "") === (b.dataset?.key ?? "");
}

function morph(from, to) {
  if (from.nodeType === Node.TEXT_NODE) {
    if (from.data !== to.data) from.data = to.data;
    return;
  }
  for (const { name } of [...from.attributes]) if (!to.hasAttribute(name) && name !== "open") from.removeAttribute(name);
  for (const { name, value } of to.attributes) if (from.getAttribute(name) !== value) from.setAttribute(name, value);
  if (from.hasAttribute("data-own")) return; // looks after its own content, such as the camera picture
  morphChildren(from, to);
}

function morphChildren(from, to) {
  let old = from.firstChild;
  for (const wanted of [...to.childNodes]) {
    let match = old;
    while (match && !same(match, wanted)) match = match.nextSibling;
    if (!match) {
      from.insertBefore(wanted, old);
      continue;
    }
    if (match === old) old = old.nextSibling;
    else from.insertBefore(match, old);
    morph(match, wanted);
  }
  while (old) {
    const next = old.nextSibling;
    old.remove();
    old = next;
  }
}

/** Shows new HTML while keeping what is already there, so typing, focus, scrolling and video carry on. */
export function show(target, content) {
  const next = document.createElement("template");
  next.innerHTML = content.text;
  morphChildren(target, next.content);
}

/** Sends something to the server. Throws an Error with a message for people when it isn't possible. */
export async function send(path, body = {}) {
  let answer;
  try {
    const raw = body instanceof Blob;
    answer = await ask(path, { method: "POST", body: raw ? body : JSON.stringify(body),
      headers: { "Content-Type": raw ? "application/octet-stream" : "application/json" } });
  } catch {
    throw new Error("The app isn't answering. Check that it is still running on this Mac.");
  }
  const result = await answer.json().catch(() => ({}));
  if (!answer.ok) throw new Error(result.message ?? "That didn't work. Try again.");
  return result;
}

export async function get(path) {
  const answer = await ask(path);
  if (!answer.ok) throw new Error("The app isn't answering.");
  return answer.json();
}

/** Calls back with every new snapshot, and with null while the app can't be reached. */
export async function listen(hear) {
  let seen = "";
  for (;;) {
    try {
      const { version, snapshot } = await get(`/api/record?seen=${seen}`);
      if (snapshot) hear(snapshot);
      seen = version;
      await new Promise((done) => setTimeout(done, 250));
    } catch {
      seen = ""; // ask for everything once it is back
      hear(null);
      await new Promise((done) => setTimeout(done, 1000));
    }
  }
}
