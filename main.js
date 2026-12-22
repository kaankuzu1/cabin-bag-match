// Chooses the screen: setting up, or the crew screen while a flight is open.
import * as crew from "./crew.js";
import { html, listen, show } from "./page.js";
import * as setup from "./setup.js";

const app = document.querySelector("#app");
const alerts = document.querySelector("#alerts");
let snapshot = null;
let screen = null;
let trouble = "";
let offline = false;

function draw() {
  const next = snapshot && (["none", "ended"].includes(snapshot.phase) ? setup : crew);
  if (next && next !== screen) {
    screen = next;
    screen.open?.();
  }
  if (screen) show(app, screen.view(snapshot));
  show(alerts, html`${offline && html`<div class="alert" data-key="offline">The app isn't running, so this screen is out of date. Trying to reconnect…</div>`}
    ${snapshot?.notice && html`<div class="alert" data-key="notice">${snapshot.notice}</div>`}
    ${trouble && html`<div class="alert" data-key="trouble">${trouble} <button class="close" data-do="hush">Close</button></div>`}`);
  screen?.drawn?.();
}

/** Runs what a button asks for and shows what went wrong, if anything. */
async function act(name, data, element) {
  trouble = "";
  if (name !== "hush") {
    try {
      const working = screen.actions[name]?.(data, element, snapshot);
      draw();
      await working;
    } catch (e) {
      trouble = e.message;
    }
  }
  draw();
}

document.addEventListener("click", (e) => {
  const button = e.target.closest("[data-do]:not(form)"); // a form acts when it is sent, not when a field in it is clicked
  if (button && !button.disabled) act(button.dataset.do, button.dataset, button);
});
document.addEventListener("submit", (e) => {
  e.preventDefault();
  if (e.target.dataset.do) act(e.target.dataset.do, e.target.dataset, e.target);
});
for (const kind of ["input", "change"]) {
  document.addEventListener(kind, (e) => {
    if (e.target.dataset[kind]) act(e.target.dataset[kind], e.target.dataset, e.target);
  });
}
document.addEventListener("keydown", (e) => screen?.key?.(e, act));

listen((news) => {
  offline = news === null;
  if (news) snapshot = news;
  draw();
});
export const redraw = draw;
