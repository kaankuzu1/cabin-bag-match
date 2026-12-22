"""Makes heads unrecognisable. Pictures of people pass through here before they leave the program or reach the disk."""
import numpy as np
from PIL import Image

from cabinmatch.types import Box

STANDING = 0.24  # share of a standing person's box that holds the head, with room to spare
PARTLY_HIDDEN = 0.6  # when only the upper body shows, the head fills much more of the box
ABOVE = 0.12  # of the height: the box of someone half hidden can start below the hair
BESIDE = 0.08  # of the height: someone half behind a door has a narrow box, which can miss the edge of the head
UPRIGHT = 2.1  # a whole standing person is at least this much taller than wide


def head_area(b: Box, size: tuple[int, int]) -> tuple[int, int, int, int]:
    """x0, y0, x1, y1 in pixels of a picture with this height and width."""
    height, width = size
    x0, y0, x1, y1 = b[0] * width, b[1] * height, b[2] * width, b[3] * height
    w, h = x1 - x0, y1 - y0
    share = STANDING if h >= UPRIGHT * w else PARTLY_HIDDEN
    side = max(0.06 * w, BESIDE * h)
    x0, x1, top, bottom = x0 - side, x1 + side, y0 - ABOVE * h, y0 + share * h
    return (max(0, int(x0)), max(0, int(top)), min(width, int(np.ceil(x1))), min(height, int(np.ceil(bottom))))


def blur_heads(image: np.ndarray, people: list[Box]) -> np.ndarray:
    """A copy with every head blurred. At most four dots are left from top to bottom, so nothing can be restored."""
    out = image.copy()
    for b in people:
        x0, y0, x1, y1 = head_area(b, image.shape[:2])
        if x1 <= x0 or y1 <= y0:
            continue
        dot = max((y1 - y0) / 4, 6)
        few = max(1, round((x1 - x0) / dot)), max(1, round((y1 - y0) / dot))
        part = Image.fromarray(image[y0:y1, x0:x1]).resize(few, Image.Resampling.BOX)
        out[y0:y1, x0:x1] = np.asarray(part.resize((x1 - x0, y1 - y0), Image.Resampling.BILINEAR))
    return out
