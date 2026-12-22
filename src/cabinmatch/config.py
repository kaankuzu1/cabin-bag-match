"""Every threshold in the project."""
from pathlib import Path


# Lowest score at which a detection is believed. Objects not listed are ignored.
MIN_SCORE = {"person": 0.5, "suitcase": 0.4, "handbag": 0.4, "backpack": 0.25}

# Two boxes of the same kind overlapping more than this are one object.
DUPLICATE_OVERLAP = 0.55

# RF-DETR size and number format; measured with `python -m cabinmatch.detector --bench`.
DETECTOR = "small"
PRECISION = "float16"  # float32 gives 9 pictures per second per camera, under the 10 needed

FLIGHT, GATE = "ZZ 0417", "B12"

# Video. Longest side of a picture after scaling, and the most pictures kept per second.
PICTURE_SIZE = 1280
MAX_FPS = 20
CUT_CHANGE = 0.10  # half of the picture changing by more than this between key frames is a cut or a moving camera

# Appearance: how much of the comparison is shape and texture; the rest is colour.
SHAPE_SHARE = 0.5
USUAL_SHARE = {"person": 0.8, "bag": 0.6}  # how much of what all people, or all bags, have in common is taken out

# Tracking, in seconds unless said otherwise.
KEEP_LOST = 0.7        # a track not seen for this long is no longer looked for at its old place
SETTLE = 1.5           # after this long a track keeps its id, even if it was never seen clearly
REJOIN_WITHIN = 20.0   # how long someone out of sight can come back as the same track
REJOIN_MIN = 0.72      # look alike enough to be the same without asking
REJOIN_MAYBE = 0.55    # look alike enough to ask
REJOIN_MARGIN = 0.10   # and this much more than anyone else
REJOIN_LOOKS = 3       # looks before "perhaps the same" is reported; until then it can still be dropped
NEW_TRACK_MIN = 0.5    # score needed to start following something; weaker ones only carry on what is already followed
BAG_PICTURES = 5       # pictures a bag is seen in before it counts; fewer is a flicker
BAG_STEADY = 0.5       # and the share of the last second's pictures, once; a real bag isn't found only now and then
LOOK_EVERY = 1.0       # seconds between comparisons of appearance, per track
CLEAR_EDGE = 0.004     # distance from the picture's edge for a view to count as complete
CLEAR_COVERED = 0.4    # largest share of a box covered by others of its kind

# Simulated ticket scan.
SCAN_SECONDS = 1.0     # standing this long in the scanner area is a scan
STANDING = 0.35        # moving less than this share of one's own height is standing
STAFF_SHARE = 0.8      # share of the time seen in the staff area that makes someone staff

# Linking bags to people.
LINK_PICTURES = 8      # analysed pictures of evidence before anything is decided
LINK_SHARE = 0.7       # best owner's share of the evidence, against the second best, to be sure
LINK_KEEP = 0.62       # a sure link stays sure down to this share, so it doesn't flicker
LINK_WEAK = 0.3        # average evidence per picture below this is never sure
RUNNER_UP = 0.15       # smallest share worth remembering as "could also be theirs"
RECENT = 3.0           # seconds; when the latest evidence points to somebody else, ask
SAME_BAG_MIN = 0.70    # two pieces of one owner's bag tracks look alike enough to be one bag
SAME_BAG_MAYBE = 0.45  # alike enough to ask
BAG_SEAM = 0.3         # longest, in seconds, that one bag is found as two overlapping ones where its tracking broke
BAG_LOST = 2.0         # seconds within which a bag lost before it had an owner is found again nearby

# Recognising ticketed passengers at the aircraft door.
DOOR_MIN = 0.42        # look alike enough to be sure
DOOR_MARGIN = 0.15     # and this much more than anyone else
DOOR_MAYBE = 0.25      # below this it is nobody we know
DOOR_ORDER = 0.03      # most that boarding order can add
DOOR_WAIT = 0.5        # seconds after crossing the line before deciding, so trailing bags are seen
DOOR_BAG_MIN = 0.38    # a bag at the door looks enough like a recorded one
DOOR_BAG_MAYBE = 0.25  # their own bag, less alike than that: ask whether it is the same one
DOOR_FULL_VIEW = 6     # pictures in full view before a missing suitcase means anything

# Session data stays off the Desktop, which iCloud copies to the internet.
SESSIONS = Path.home() / "Library" / "Application Support" / "cabin-bag-match" / "sessions"

# "Whose bag is this?"
LOOKUP_MIN = 0.38      # a recorded bag less alike than this isn't offered
LOOKUP_SHOWN = 3       # most answers shown
LOOKUP_SIDE = 1280     # longest side of a photo after scaling down

# Live session, in seconds.
SHOWN_BEHIND = 0.5     # the video on screen runs this far behind, so outlines can be placed between analysed pictures
BLUR_NEARBY = 0.7      # a head is blurred this long before someone is first found and after they are last found
BLUR_GROWN = 0.25      # and that area is larger by this share
BLUR_AROUND = 0.25     # someone whose box changes a lot within this long is coming into view or leaving it:
BLUR_CHANGE = 0.15     # by this share of its height. Their head may then be anywhere those boxes were
RESEND = 1.0           # between updates about the same person or bag
GONE = 2.0             # out of view this long means they walked on
