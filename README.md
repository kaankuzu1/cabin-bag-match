# Cabin bag match

Links each cabin bag to the passenger carrying it, live from two ordinary cameras: one at the ticket check and one at
the aircraft door. When someone has to leave the aircraft, crew see at once which bags are theirs and tick each one off.

**[Try it in your browser](https://kaankuzu1.github.io/cabin-bag-match/)**: two boardings in 3D, played on the real crew
screen. Nothing to install, and nothing you do there is sent anywhere.

![The crew screen during boarding, with both cameras, the seat map and the passengers on board](docs/images/boarding.jpg)

## What crew can do

- **See who is on board with which bags**, on a seat map that fills in as people walk past the cameras.
- **Take a passenger off with all their bags.** A checklist shows every bag with its photo. It can only be confirmed when
  each one is marked as removed, and it is signed with a name.
- **Find the owner of a bag.** Take or choose a photo of it, and the closest bags appear with their owners.
- **Decide when it isn't sure.** Doubtful matches turn amber and ask. What a person has decided is never changed.

![A green suitcase was scanned with one passenger but came aboard with another, so the screen asks crew to check](docs/images/please-check.jpg)

## What is real and what is simulated

| Real, worked out live | Simulated |
| --- | --- |
| Finding people and bags in the video | The boarding scene, made in 3D |
| Linking a bag to its carrier | The passenger list |
| Recognising the passenger again at the aircraft door | The boarding-pass scan |
| Comparing the photo of a bag | |

## Privacy

- No face recognition. It compares clothing and overall appearance, for one flight only.
- Heads are blurred on screen and in saved photos.
- Everything stays on the computer it runs on, and no internet is needed once installed.
- Ending the flight deletes everything recorded for it.

## How well it does

In both 3D scenes it linked every bag to the right passenger, and showed no wrong match as if it were certain. When two
passengers have the same suitcase, it often asks crew to confirm. The numbers, and what went wrong on the way, are in
[docs/results.md](docs/results.md). They come from simulated scenes and say nothing yet about a real gate.

Known limits:

- Small things, such as a bag under a coat, may never be on camera. The checklist reminds crew to ask.
- It knows whose bag it is, not where in the cabin it is.
- Crowded boarding, with people hiding each other, will lead to more questions for crew.
- It doesn't notice by itself that someone leaves. Crew start the checklist.

## Install

For a Mac with Apple silicon and 16 GB of memory. You need [uv](https://docs.astral.sh/uv/) and, once, internet:

```bash
uv sync
```

The first start downloads the two recognition models (RF-DETR Small and DINOv2-small).

## Start

```bash
uv run python -m cabinmatch
```

The browser opens at http://127.0.0.1:8417. Choose **3D boarding** and press **Start**. The scene lasts 1 minute 40.
To try **Whose bag is this?**, use [this photo of a suitcase](docs/images/blue-suitcase.jpg) once everyone has boarded.

Control-C closes the app. A flight that wasn't ended can be opened again next time, without its video.

## Use your own recording

You need one or two unbroken recordings from fixed cameras: the ticket check, and if possible the aircraft door.

1. **New setup**, then **Choose file** for each camera.
2. Ticket check: drag the scanner area over the floor where passengers stand to scan, and the staff area over the place
   where gate staff stay.
3. Aircraft door: drag the line across the floor of the doorway. The arrow must point into the aircraft.
4. If the door recording starts later than the other, enter by how many seconds.
5. Show passengers as **Numbers**, so that no invented name ends up on a real person.
6. **Save setup**, then **Start**.

The recording is read where it is and never copied or changed.

## For developers

```bash
uv run python -m pytest
```

```bash
node --test web/*.test.js
```

Play a 3D scene in real time and compare the result with what really happened in it:

```bash
uv run python -m cabinmatch.score --truth scene/out/truth.json --setup 3d-boarding --runs 3
```

The web demo is in `site`; [its README](site/README.md) says how it works and how to build it.

`scene/render.sh` renders the scene again with Blender 5.3. Its people come from Microsoft Rocketbox and aren't in this
repository. Only `score.py` may read a truth file.

Models, libraries and assets, with their licences: [LICENSES.md](LICENSES.md).
