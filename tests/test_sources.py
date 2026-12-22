import subprocess
import time

import numpy as np
import pytest
from conftest import grey, room

from cabinmatch.sources import FileSource, has_cuts


def play(source):
    source.start(time.monotonic())
    return source


def ramp(seconds, fps=30):
    """Each picture is as bright as its time: 100 a second."""
    return [grey(round(100 * i / fps)) for i in range(int(seconds * fps))]


def shown_time(frame):
    return frame.image.mean() / 100


def test_plays_at_normal_speed(make_video):
    source = play(FileSource("gate", make_video(ramp(2))))
    for _ in range(5):
        time.sleep(0.2)
        frame = source.latest()
    assert shown_time(frame) == pytest.approx(1.0, abs=0.1)
    assert frame.t == pytest.approx(1.0, abs=0.1)
    assert source.state == "playing"
    source.stop()


def test_older_pictures_can_still_be_shown(make_video):
    source = play(FileSource("gate", make_video(ramp(2))))
    time.sleep(1.0)
    assert shown_time(source.at(0.5)) == pytest.approx(0.5, abs=0.08)
    source.stop()


def test_variable_frame_rate_keeps_time(make_video):
    times = [i / 30 for i in range(15)] + [0.5 + i / 8 for i in range(12)]
    source = play(FileSource("gate", make_video([grey(round(100 * t)) for t in times], times)))
    time.sleep(1.2)
    assert shown_time(source.latest()) == pytest.approx(1.2, abs=0.17)
    source.stop()


def test_sideways_phone_video_is_upright(make_video, tmp_path):
    lying = grey(30)
    lying[:, :160] = 220  # the bright half is at the left of the stored picture
    flat, turned = make_video([lying] * 10), tmp_path / "turned.mp4"
    # Tell players to turn it a quarter clockwise, as phones do: left becomes top.
    subprocess.run(["ffmpeg", "-v", "error", "-display_rotation", "-90", "-i", flat, "-c", "copy", turned], check=True)
    image = FileSource("gate", turned).still()
    assert image.shape == (320, 180, 3)
    assert image[:140].mean() > 180 and image[180:].mean() < 70


def test_4k_is_scaled_to_1280_wide(make_video):
    assert FileSource("gate", make_video([grey(90, (2160, 3840))] * 2)).still().shape == (720, 1280, 3)


def test_second_recording_starts_later(make_video):
    source = FileSource("door", make_video(ramp(1)), starts_after=2)
    source.start(time.monotonic() - 1.5)
    time.sleep(0.2)
    assert source.latest() is None and source.state == "playing"
    time.sleep(0.6)
    frame = source.latest()
    assert frame.t == pytest.approx(2.3, abs=0.12) and shown_time(frame) == pytest.approx(0.3, abs=0.12)
    source.stop()


def test_end_of_file_is_finished_not_failed(make_video):
    source = play(FileSource("gate", make_video(ramp(0.4))))
    time.sleep(0.8)
    assert (source.state, source.message) == ("finished", "")
    assert source.latest() is None and source.at(5) is not None


@pytest.mark.parametrize("content", [None, b"this is not a video"])
def test_missing_or_broken_file_is_failed_with_plain_message(tmp_path, content):
    path = tmp_path / "gone.mp4"
    if content:
        path.write_bytes(content)
    source = FileSource("gate", path)
    assert (source.state, source.message) == ("failed", "This video couldn't be opened.")
    source.start(time.monotonic())
    assert source.latest() is None and source.state == "failed"


def test_cut_is_detected(make_video):
    assert has_cuts(make_video([room()] * 40 + [np.fliplr(room(tone=20))] * 40))


def test_walking_person_is_not_a_cut(make_video):
    assert not has_cuts(make_video([room(shift=2 * i) for i in range(90)]))
