import io

import numpy as np
import pytest
from PIL import Image

from cabinmatch.door import KnownBag
from cabinmatch.lookup import NOTHING_ALIKE, NOTHING_RECORDED, UNREADABLE, find_owner
from cabinmatch.types import Detection


def unit(*parts):
    v = np.array(parts, float)
    return v / np.linalg.norm(v)


class MeanColor:
    """Looks are the average colour of the box, top and bottom apart, so a photo upside down looks different."""

    def of(self, image, box, kind="person"):
        h, w = image.shape[:2]
        part = image[int(box[1] * h):int(box[3] * h), int(box[0] * w):int(box[2] * w)].astype(float)
        self.seen = part.shape
        half = len(part) // 2
        return unit(*part[:half].mean((0, 1)), *part[half:].mean((0, 1)))


class Finds:
    def __init__(self, *found):
        self.found, self.size = found, None

    def detect(self, image):
        self.size = image.shape[:2]
        return list(self.found)


def photo(top=(200, 20, 20), bottom=(20, 20, 20), size=(300, 400), turn=0, form="JPEG"):
    image = np.zeros((size[1], size[0], 3), np.uint8)
    image[:size[1] // 2], image[size[1] // 2:] = top, bottom
    picture, exif = Image.fromarray(image), Image.Exif()
    if turn:  # as a phone held sideways saves it
        picture = picture.transpose(Image.Transpose.ROTATE_90)
        exif[0x0112] = 6
    out = io.BytesIO()
    picture.save(out, form, exif=exif, quality=95)
    return out.getvalue()


RED = KnownBag("red", "suitcase", unit(200, 20, 20, 20, 20, 20))
REDDISH = KnownBag("reddish", "suitcase", unit(200, 60, 20, 20, 20, 40))
PINK = KnownBag("pink", "suitcase", unit(200, 90, 40, 20, 40, 40))
ORANGE = KnownBag("orange", "suitcase", unit(200, 100, 50, 20, 40, 50))
BLUE = KnownBag("blue", "suitcase", unit(20, 20, 200, 20, 20, 90))


def test_the_right_bag_comes_first():
    answer = find_owner(photo(), [BLUE, REDDISH, RED], MeanColor(), Finds())
    assert answer.matches == [("red", "Closest match"), ("reddish", "Similar")] and answer.message == ""


def test_never_more_than_three_and_one_closest():
    answer = find_owner(photo(), [ORANGE, PINK, REDDISH, RED], MeanColor(), Finds())
    assert [w for _, w in answer.matches] == ["Closest match", "Similar", "Similar"]


def test_nothing_alike():
    assert find_owner(photo(), [BLUE], MeanColor(), Finds()) .matches == []
    assert find_owner(photo(), [BLUE], MeanColor(), Finds()).message == NOTHING_ALIKE
    assert find_owner(photo(), [], MeanColor(), Finds()).message == NOTHING_RECORDED


def test_largest_bag_in_the_photo_is_used():
    looks = MeanColor()
    finds = Finds(Detection("bag", "backpack", (0, 0, 0.1, 0.1), 0.9), Detection("bag", "suitcase", (0.2, 0.25, 0.8, 0.75), 0.5),
                  Detection("person", "person", (0, 0, 1, 1), 0.9))
    find_owner(photo(), [RED], looks, finds)
    assert looks.seen == (200, 180, 3)
    find_owner(photo(), [RED], looks, Finds())
    assert looks.seen == (400, 300, 3)


def test_rotated_photo_gives_the_same_answer():
    bags = [RED, KnownBag("upside down", "suitcase", unit(20, 20, 20, 200, 20, 20))]
    assert find_owner(photo(turn=1), bags, MeanColor(), Finds()) == find_owner(photo(), bags, MeanColor(), Finds())


def test_48_megapixels_are_scaled_down_first():
    finds = Finds()
    assert find_owner(photo(size=(6000, 8000)), [RED], MeanColor(), finds).matches
    assert max(finds.size) <= 1280


@pytest.mark.parametrize("data", [b"", b"just text", b"\0\0\0\x18ftypheic\0\0\0\0mif1heic" + b"\0" * 99, photo()[:300]])
def test_unreadable_photo(data):
    assert find_owner(data, [RED], MeanColor(), Finds()).message == UNREADABLE


def test_png_works():
    assert find_owner(photo(form="PNG"), [RED], MeanColor(), Finds()).matches
