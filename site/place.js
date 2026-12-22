// What is different when the crew screen runs as a web demo: recorded video, a player, and photos to choose from.
import * as crew from "./crew.js";
import { FLIGHTS } from "./flights.js";
import { html, show } from "./page.js";
import * as server from "./server.js";

export const picture = (view, alt) => html`<video data-own data-key="run-${server.playing?.run}" data-view="${view}" src="${server.playing?.urls[view]}" aria-label="${alt}" muted playsinline disablepictureinpicture></video>`;

const clock = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

function controls() {
  const p = server.playing;
  const { hints, leaving } = FLIGHTS.find((f) => f.name === p.name);
  const hint = p.broken ? "This browser can't play the video. Choose “Skip to the end” to use the crew screen." : hints.filter(([at]) => at <= p.at).at(-1)?.[1];
  const who = p.about.passengers.find((x) => x.id === leaving);
  return html`<div class="line"><button class="btn line small" data-do="${p.over ? "again" : "pause"}">${p.over ? "Play again" : p.paused ? "Play" : "Pause"}</button>
      <div class="track" role="progressbar" aria-label="How far the recording is" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${Math.round((p.at / p.about.seconds) * 100)}"><div style="width:${((p.at / p.about.seconds) * 100).toFixed(1)}%"></div></div>
      <span class="clock">${clock(p.at)} / ${clock(p.about.seconds)}</span>
      ${!p.over && html`<button class="btn line small" data-do="speed" aria-pressed="${p.rate === 2}">Double speed</button>
        <button class="btn line small" data-do="skip">Skip to the end</button>`}</div>
    ${p.over ? html`<p data-key="over">Everyone is aboard. Now it's your turn:</p><div class="choices" data-key="try"><button class="btn small" data-do="passenger" data-passenger="${leaving}">${who.name} wants to leave</button>
        <button class="btn small" data-do="photo">Find a bag's owner</button></div>` : html`<p data-key="hint">${hint}</p>`}`;
}

export const player = () => html`<section class="player box" data-own data-key="player" aria-label="Recording">${controls()}</section>`;

if (typeof document !== "undefined") {
  setInterval(() => {
    const place = document.querySelector(".player");
    if (place && server.playing) show(place, controls());
  }, 200);
}

export const PHOTO_INTRO = "Choose a photo of a bag. In the app, crew take one with the camera and it is compared on the spot. Here you see what the system answered for these photos, cut from the door camera's video.";
export const photoButtons = () => html`<div class="samples">${server.playing?.about.samples.map((s) => html`<button data-key="${s.photo}" data-do="sample" data-photo="${s.photo}">
    <img src="flights/${server.playing.name}/samples/${s.photo}" alt=""><span>${s.name}</span></button>`)}</div>`;
export const NONE_ALIKE = "None of the recorded bags. Try another photo, or search by name.";

export const ENDING = { text: "This clears everything recorded for this flight and all you decided. The app deletes its record in the same way: bag photos, matches and who was taken off.",
  yes: "End flight" };
export const REAL = " The boarding scene is a 3D simulation. The system found the people and bags in it live on a Mac, and this page replays that run.";

export const actions = {
  pause() { server.pause(!server.playing.paused); },
  speed() { server.playing.rate = server.playing.rate === 2 ? 1 : 2; },
  skip() { server.skip(); },
  async again() { crew.open(); await server.start(server.playing.name); },
  sample: (d) => crew.compareWith(`flights/${server.playing.name}/samples/${d.photo}`, { sample: d.photo }),
};
