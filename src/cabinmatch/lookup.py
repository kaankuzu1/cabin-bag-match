"""Finds which recorded bag a photo shows. The photo is only ever held in memory."""
import io
from dataclasses import dataclass
from typing import Literal

import numpy as np
from PIL import Image, ImageOps

from cabinmatch import config
from cabinmatch.appearance import Looks, similar
from cabinmatch.door import KnownBag
from cabinmatch.tracker import area
from cabinmatch.types import Detector

UNREADABLE = "This photo couldn't be read. Use a JPEG or PNG."
NOTHING_ALIKE = "No recorded bag looks like this one."
NOTHING_RECORDED = "No bags have been recorded yet."
MOST_DOTS = 120_000_000  # more than any phone takes; a bigger file is a mistake or an attack


@dataclass(frozen=True)
class Answer:
    matches: list[tuple[str, Literal["Closest match", "Similar"]]]
    message: str


def read_photo(data: bytes) -> np.ndarray | None:
    """Upright and scaled down, or None if it can't be read."""
    side = config.LOOKUP_SIDE
    try:
        with Image.open(io.BytesIO(data), formats=("JPEG", "PNG")) as photo:
            if photo.width * photo.height > MOST_DOTS:
                return None
            photo.draft("RGB", (side, side))  # lets a large JPEG be read at a fraction of its size
            photo.thumbnail((side, side), Image.Resampling.LANCZOS)
            return np.array(ImageOps.exif_transpose(photo).convert("RGB"))
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return None


def find_owner(data: bytes, bags: list[KnownBag], looks: Looks, detector: Detector) -> Answer:
    photo = read_photo(data)
    if photo is None:
        return Answer([], UNREADABLE)
    if not bags:
        return Answer([], NOTHING_RECORDED)
    found = [d.box for d in detector.detect(photo) if d.kind == "bag"]
    look = looks.of(photo, max(found, key=area, default=(0, 0, 1, 1)), "bag")
    alike = sorted(((similar(look, b.look), b.id) for b in bags), reverse=True)
    best = [id for score, id in alike if score >= config.LOOKUP_MIN][:config.LOOKUP_SHOWN]
    return Answer([(id, "Similar" if i else "Closest match") for i, id in enumerate(best)], "" if best else NOTHING_ALIKE)
