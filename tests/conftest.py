"""Small made-up videos."""
from fractions import Fraction

import av
import numpy as np
import pytest


def room(shift=0, tone=90):
    """A still room with a darker 'person' at some place."""
    image = np.full((180, 320, 3), tone, np.uint8)
    image[:, 200:] = tone + 60
    image[60:160, 20 + shift:50 + shift] = 20
    return image


@pytest.fixture
def make_video(tmp_path):
    def make(pictures, times=None, fps=30, name="clip.mp4"):
        path = tmp_path / name
        with av.open(str(path), "w") as out:
            stream = out.add_stream("libx264", rate=fps, options={"g": "15", "bf": "0"})
            coder = stream.codec_context
            coder.height, coder.width = pictures[0].shape[:2]
            coder.pix_fmt = "yuv420p"
            stream.time_base = coder.time_base = Fraction(1, 1000)
            for i, picture in enumerate(pictures):
                frame = av.VideoFrame.from_ndarray(picture, "rgb24")
                frame.time_base = Fraction(1, 1000)
                frame.pts = round(1000 * (times[i] if times else i / fps))
                out.mux(stream.encode(frame))
            out.mux(stream.encode())
        return path
    return make


def grey(value, size=(180, 320)):
    return np.full((*size, 3), value, np.uint8)
