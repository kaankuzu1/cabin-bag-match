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

Three runs earlier that day, before the blurred area grew and the bag photos
were chosen differently, gave 8 / 0 / 0 and 7 / 1 / 0 each time.

The flagged door match is one of two men in dark suits with the same suitcase. The system names the right one. In two of
the three runs it also asks crew to confirm.

Before these runs, an earlier version failed in real time (two bags recorded twice), although it had passed when stepped
through. The detector sometimes draws two boxes on one bag for a moment, and the tracker followed the wrong one. That was
fixed in the tracker and the detector's clean-up, not by moving a threshold until it passed.

## Second scene

Other clothes in every role, other bags, a new order, dimmer light and both cameras moved by about 40 cm. 6 passengers
and 5 bags, 64 seconds.

It was first scored once, untuned, and gave 5 / 0 / 0 for bags and 5 / 1 / 0 at the door. **That one run was too kind.**
Which pictures get analysed differs a little from run to run, and with other timings the same code recorded one backpack
twice: in 7 of 19 tries. A bag whose tracking broke before it had an owner, or that was found twice in the one picture
where its tracking broke, stayed on the record as a second bag. Two more things were off: silver suitcases were
called blue in dim light, and a suitcase that looked different at the door raised two contradicting questions.

All of this is fixed, so this scene is no longer unseen. What it showed is why the next section exists.

## Many timings

Both scenes stepped through with the pictures to analyse picked at random, about 9 to 10 a second, as on a busy computer. "Right" means:
every bag with the right passenger, or crew are asked; nobody wrong at the door without a question; no bag missed or
listed twice without a question. None of these timings was looked at while fixing the double bag.

| Scene | Timings | Right |
| --- | --- | --- |
| First | 7 | 7 |
| Second | 24 | 24 |

In the second scene crew are asked more than they should be: whether two backpacks are the same one in 8 of 24, and
something about the two passengers with the same silver suitcase every time.

## The runs in the web demo

Recorded in real time with the code as it is now. The first recording of the first scene wasn't used: the Mac was busy
with something else, only 7.7 pictures a second were analysed, and crew got one question too many.

| Scene | Pictures analysed a second, each view | Bag links: correct / flagged / wrong without a flag | Door: correct / flagged / wrong without a flag | Bags missed |
| --- | --- | --- | --- | --- |
| First | 10.3 | 7 / 1 / 0 | 7 / 1 / 0 | 0 |
| Second | 9.7 | 5 / 0 / 0 | 5 / 1 / 0 | 0 |

## Privacy

**Heads:** every picture on screen, 15 a second, compared with what the detector finds in exactly that picture. In 10
timings (4 of the first scene, 6 of the second) that is 25,817 people. In 33 cases the top of the found person wasn't
fully blurred. Each different moment was looked at: they show an arm, a hand or a body whose head is out of view, and
once the peak of a cap. No face.

An earlier count looked at five moments a second only and missed a real gap: for one or two pictures, someone just
coming into view could be seen unblurred, because only their arm had been found so far. While somebody's outline
changes that quickly, the whole area is blurred now. That makes the blur jump in size as people come in.
