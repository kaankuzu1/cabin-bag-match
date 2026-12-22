"""Draws outlines and labels on the live pictures, after every head in them has been blurred."""
import io
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from cabinmatch.types import Box

WIDTH = 960
FONT = Path(__file__).parents[2] / "web" / "fonts" / "B612-Bold.ttf"
INK, PERSON, CHECK, BAG, OTHER = "#14263a", "#9fd0ff", "#ffc45c", "#ffffff", "#c6d0d8"


@dataclass(frozen=True)
class Outline:
    box: Box
    text: str = ""
    color: str = PERSON
    carrier: Box | None = None  # for a bag: the person it belongs to


@cache
def _font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(FONT, size)


def jpeg(image: np.ndarray | Image.Image, quality: int = 80) -> bytes:
    out = io.BytesIO()
    (image if isinstance(image, Image.Image) else Image.fromarray(image)).save(out, "JPEG", quality=quality)
    return out.getvalue()


def smaller(image: np.ndarray, width: int = WIDTH) -> np.ndarray:
    height, wide = image.shape[:2]
    if wide <= width:
        return image
    return np.asarray(Image.fromarray(image).resize((width, round(height * width / wide)), Image.Resampling.BILINEAR))


def _dashed(draw: ImageDraw.ImageDraw, a, b, color: str) -> None:
    a, b = np.array(a, float), np.array(b, float)
    length = float(np.hypot(*(b - a)))
    for start in np.arange(0, length, 9):
        ends = [tuple(a + (b - a) * min(at, length) / length) for at in (start, start + 5)]
        draw.line(ends, fill=color, width=2)


def draw(image: np.ndarray, people: list[Outline], bags: list[Outline]) -> Image.Image:
    picture = Image.fromarray(image)
    pen, (width, height) = ImageDraw.Draw(picture), picture.size

    def pixels(b: Box):
        x0, y0 = max(1, b[0] * width), max(1, b[1] * height)
        return x0, y0, max(x0 + 1, min(width - 2, b[2] * width)), max(y0 + 1, min(height - 2, b[3] * height))
    for o in bags:
        x0, y0, x1, y1 = pixels(o.box)
        pen.rectangle((x0, y0, x1, y1), outline=o.color, width=2)
        if o.carrier:
            cx0, cy0, cx1, cy1 = pixels(o.carrier)
            _dashed(pen, ((x0 + x1) / 2, y0), ((cx0 + cx1) / 2, cy0 + 0.45 * (cy1 - cy0)), o.color)
    for o in people:
        pen.rectangle(pixels(o.box), outline=o.color, width=2)
    for o in people:  # labels last, so no outline crosses them
        if not o.text:
            continue
        x0, y0, _, _ = pixels(o.box)
        size = round(width / 60)
        wide, tall = pen.textlength(o.text, _font(size)) + size, round(size * 1.6)
        left, top = min(max(0, x0 - 1), width - wide), max(0, y0 - tall)
        pen.rectangle((left, top, left + wide, top + tall), fill=o.color)
        pen.text((left + size / 2, top + tall / 2), o.text, fill=INK, font=_font(size), anchor="lm")
    return picture
