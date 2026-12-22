import numpy as np
import pytest

from cabinmatch.appearance import _colors, color_name, crop, similar

WHOLE = (0, 0, 1, 1)


@pytest.mark.parametrize("rgb, name", [
    ((25, 25, 28), "Black"), ((185, 188, 192), "Silver"), ((190, 35, 35), "Red"), ((28, 38, 90), "Navy"),
    ((240, 150, 185), "Pink"), ((40, 120, 210), "Blue"), ((30, 130, 70), "Green"), ((245, 245, 245), "White"),
    ((115, 115, 118), "Grey"), ((101, 121, 133), "Grey"), ((119, 137, 148), "Grey"), ((240, 130, 20), "Orange"), ((110, 70, 40), "Brown"),
])
def test_color_name(rgb, name):
    assert color_name(np.full((80, 60, 3), rgb, np.uint8), WHOLE) == name


def test_color_ignores_what_is_around_the_bag():
    image = np.full((100, 100, 3), 200, np.uint8)
    image[15:85, 15:85] = (190, 35, 35)
    assert color_name(image, WHOLE) == "Red"


def test_color_comparison_knows_top_from_bottom():
    even = np.ones((16, 8))

    def outfit(top, trousers):
        image = np.zeros((224, 112, 3), np.uint8)
        image[:112], image[112:] = top, trousers
        return _colors(image, even)
    red_on_blue, blue_on_red = outfit((200, 30, 30), (30, 60, 200)), outfit((30, 60, 200), (200, 30, 30))
    darker = outfit((170, 25, 25), (25, 50, 170))
    assert similar(red_on_blue, darker) > 0.95 > 0.6 > similar(red_on_blue, blue_on_red)


def test_crop_at_the_edge_is_never_empty():
    assert min(crop(np.zeros((50, 50, 3), np.uint8), (0.999, 0.999, 1, 1)).shape[:2]) >= 1
