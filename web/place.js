// What depends on where the screen runs: here, the app on a Mac. The web demo replaces this file.
import { html } from "./page.js";

export const player = () => "";
export const picture = (view, alt) => html`<img src="/video/${view}" alt="${alt}">`;

export const PHOTO_INTRO = "Take a photo of the bag, or choose one. It is compared with every bag seen at boarding and isn't saved.";
export const photoButtons = (photo) => html`<button class="btn ${photo ? "line" : ""} full" data-do="startCamera">${photo ? "Take another photo" : "Take a photo"}</button>
  <label class="btn line full file">Choose a photo<input type="file" accept="image/jpeg,image/png" data-change="choosePhoto"></label>`;
export const NONE_ALIKE = "None of the recorded bags. Try a photo from the side the camera saw, or search by name.";

export const ENDING = { text: "This deletes everything recorded for this flight from this Mac: bag photos, matches, passenger assignments and who was taken off. The original video files aren't deleted.",
  yes: "End flight and delete" };
export const REAL = " The boarding scene is a 3D simulation; finding people and bags in it is real.";
export const actions = {};
