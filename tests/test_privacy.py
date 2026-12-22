import numpy as np
import pytest

from cabinmatch.privacy import blur_heads, head_area

H, W = 400, 600
CHECKS = np.repeat((((np.indices((H, W)) // 2).sum(0) % 2) * 255).astype(np.uint8)[..., None], 3, 2)


def sharp(part):
    """How strongly neighbouring dots differ."""
    return np.abs(np.diff(part.astype(int), axis=1)).mean()


def test_head_of_a_standing_person_is_blurred():
    out = blur_heads(CHECKS, [(0.4, 0.2, 0.5, 0.8)])
    assert sharp(out[80:130, 240:300]) < 3 < 100 < sharp(out[150:300, 240:300])
    assert CHECKS.max() == 255 and sharp(CHECKS[80:130, 240:300]) > 100  # the original isn't touched


def test_half_hidden_person_is_blurred_further_down():
    out = blur_heads(CHECKS, [(0.4, 0.3, 0.6, 0.6)])  # 120 wide and 120 high
    assert sharp(out[120:190, 240:360]) < 3


@pytest.mark.parametrize("box", [(-0.05, -0.1, 0.1, 0.6), (0.95, 0.7, 1.05, 1.2), (0, 0, 1, 1), (1.1, 0, 1.2, 0.5), (0.5, 0.5, 0.5, 0.5)])
def test_box_at_the_picture_edge(box):
    assert blur_heads(CHECKS, [box]).shape == CHECKS.shape


def test_nothing_outside_changes():
    box = (0.4, 0.2, 0.5, 0.8)
    x0, y0, x1, y1 = head_area(box, (H, W))
    changed = (blur_heads(CHECKS, [box]) != CHECKS).any(-1)
    changed[y0:y1, x0:x1] = False
    assert not changed.any()


def test_a_narrow_box_still_covers_the_whole_head():
    """Boxes from the scene: half behind the door frame, the found box starts lower and is narrower than the person."""
    found, person = (0.946, 0.334, 0.987, 0.552), (0.95, 0.31, 0.99, 0.56)
    x0, y0, x1, y1 = head_area(found, (720, 1280))
    assert y0 <= person[1] * 720 and x1 >= person[2] * 1280 - 1
