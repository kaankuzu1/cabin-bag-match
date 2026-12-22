# Results

These numbers describe our own 3D scenes. **They say nothing about how it does at a real gate**; only a recording from
one can show that.

"Wrong without a flag" is the number that matters: a mistake shown as if it were certain. A flag means the screen asks
crew to check.

## First scene, the one the settings were tuned on

2026-12-22, Apple M1 with 16 GB, RF-DETR Small in float16, DINOv2-small, settings in `src/cabinmatch/config.py`.
8 passengers and 8 bags, 100 seconds, played in real time with both views on screen.

| Run | Pictures analysed a second, each view | Bag links: correct / flagged / wrong without a flag | Door: correct / flagged / wrong without a flag | Bags missed | Planned flags missing | Unplanned flags | Ready to show |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 10.5 | 8 / 0 / 0 | 7 / 1 / 0 | 0 | 0 | 0 | yes |
| 2 | 10.5 | 8 / 0 / 0 | 7 / 1 / 0 | 0 | 0 | 0 | yes |
| 3 | 10.4 | 8 / 0 / 0 | 8 / 0 / 0 | 0 | 0 | 0 | yes |

These are the runs with the final code. Three runs earlier that day, before the blurred area grew and the bag photos
were chosen differently, gave 8 / 0 / 0 and 7 / 1 / 0 each time.

The flagged door match is one of two men in dark suits with the same suitcase. The system names the right one. In two of
the three runs it also asks crew to confirm.

Before these runs, an earlier version failed in real time (two bags recorded twice), although it had passed when stepped
through. The detector sometimes draws two boxes on one bag for a moment, and the tracker followed the wrong one. That was
fixed in the tracker and the detector's clean-up, not by moving a threshold until it passed.

## Second scene, never used for tuning

Other clothes in every role, other bags, a new order, dimmer light and both cameras moved by about 40 cm. 6 passengers
and 5 bags, 64 seconds. Same hardware and settings, scored once, on the first try.

| Run | Pictures analysed a second, each view | Bag links: correct / flagged / wrong without a flag | Door: correct / flagged / wrong without a flag | Bags missed | Planned flags missing | Unplanned flags | Ready to show |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 10.4 | 5 / 0 / 0 | 5 / 1 / 0 | 0 | 0 | 0 | yes |

The flagged door match is one of two women with the same silver suitcase, again named correctly. Both scenes share the
same 3D people, building and maker, so this shows the settings aren't fitted to one clip. It doesn't show more.

## Privacy

**Heads:** at every moment checked where the scene knows a passenger's true position (525 in the first scene, 410 in the
second), the area of the head was fully blurred on screen. This was counted by stepping through the recordings.
The first count found 5 that were partly uncovered, on people half hidden by a door frame; the blurred area is now larger.
