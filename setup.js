// The first page of the web demo: choose a flight.
import { FLIGHTS } from "./flights.js";
import { html } from "./page.js";
import { redraw } from "./main.js";
import { start } from "./server.js";

let loading = null; // { name, part }

const card = (f) => html`<section class="card flight-card" data-key="${f.name}"><img src="flights/${f.name}/poster.jpg" width="960" height="540" alt="${f.picture}">
  <div><h2>${f.title}</h2><p>${f.text}</p><button class="btn full" data-do="start" data-name="${f.name}" ${loading ? html`disabled` : ""}>
    ${loading?.name === f.name ? `Loading, ${Math.round(loading.part * 100)}%` : `Start ${f.title.toLowerCase()}`}</button></div></section>`;

export function view(snapshot) {
  return html`<div class="setup"><header data-key="head"><h1>Cabin bag match</h1><p>${snapshot.phase === "ended" ? "The flight has ended and its record is cleared. Choose another one, or start again."
      : "Two ordinary cameras link each cabin bag to the passenger carrying it. Choose a flight, watch people board, then use the crew screen yourself."}</p></header>
    <div class="flights" data-key="flights">${FLIGHTS.map(card)}</div>
    <section class="card facts" data-key="facts"><h2>What you are looking at</h2>
      <ul><li><strong>Simulated:</strong> the boarding scene is made in 3D, and the passenger list and ticket scans are invented.</li>
      <li><strong>Real:</strong> the system found the people and bags, linked them and recognised passengers at the aircraft door by itself, live on a Mac. This page replays that run.</li>
      <li><strong>Yours to try:</strong> every button on the crew screen works. What you do stays in this page.</li>
      <li><strong>Privacy:</strong> there is no face recognition, and heads are blurred.</li></ul>
      <p><a href="https://github.com/kaankuzu1/cabin-bag-match">Code, results and known limits on GitHub</a></p></section></div>`;
}

export const actions = {
  async start(d) {
    loading = { name: d.name, part: 0 };
    try {
      await start(d.name, (part) => { loading = { name: d.name, part }; redraw(); });
      scrollTo(0, 0);
    } finally {
      loading = null;
    }
  },
};
