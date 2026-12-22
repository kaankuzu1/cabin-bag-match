"""Video files and plug-in cameras, played at normal speed."""
import threading
import time
from collections import deque
from pathlib import Path
from typing import Literal, Protocol

import av
import numpy as np

from cabinmatch import config
from cabinmatch.types import Frame

State = Literal["ready", "playing", "finished", "failed"]

AHEAD, BEHIND = 0.6, 1.5  # seconds of pictures kept before and after the present
GAP = 1 / config.MAX_FPS


class Source(Protocol):
    view: str
    state: State
    message: str

    def still(self) -> np.ndarray: ...
    def start(self, began: float) -> None: ...
    def latest(self) -> Frame | None: ...
    def at(self, t: float) -> Frame | None: ...
    def stop(self) -> None: ...


def upright(frame: av.VideoFrame) -> np.ndarray:
    """RGB picture the right way up, at most PICTURE_SIZE on its longest side."""
    scale = min(1, config.PICTURE_SIZE / max(frame.width, frame.height))
    size = {"width": round(frame.width * scale / 2) * 2, "height": round(frame.height * scale / 2) * 2}
    image = frame.reformat(format="rgb24", **size).to_ndarray()
    turns = round(frame.rotation / 90) % 4
    return np.ascontiguousarray(np.rot90(image, turns)) if turns else image


class _Player:
    """Decodes on its own thread and keeps the pictures around the present. `began` is when the session started."""

    failure = ""

    def __init__(self, view: str):
        self.view, self.message = view, ""
        self._pictures: deque[Frame] = deque()
        self._lock, self._stop = threading.Lock(), threading.Event()
        self._began: float | None = None
        self._ended: float | None = None  # session time of the end of the video
        self._failed = False
        self._thread: threading.Thread | None = None

    @property
    def state(self) -> State:
        if self._failed:
            return "failed"
        if self._began is None:
            return "ready"
        return "finished" if self._ended is not None and self._now() >= self._ended else "playing"

    def start(self, began: float) -> None:
        self._began = began
        if not self._failed:
            self._thread = threading.Thread(target=self._run, name=f"video-{self.view}", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=3)

    def at(self, t: float) -> Frame | None:
        """The picture on show at session time t."""
        with self._lock:
            return next((f for f in reversed(self._pictures) if f.t <= t), None)

    def latest(self) -> Frame | None:
        return self.at(self._now()) if self.state == "playing" else None

    def _now(self) -> float:
        return time.monotonic() - self._began

    def _run(self) -> None:
        try:
            self._play()
        except Exception:  # whatever goes wrong here, the other view must keep running
            self._fail()

    def _play(self) -> None: ...

    def _fail(self) -> None:
        self._failed, self.message = True, self.failure

    def _keep(self, t: float, frame: av.VideoFrame) -> None:
        picture = Frame(self.view, t, upright(frame))
        with self._lock:
            self._pictures.append(picture)
            while len(self._pictures) > 1 and self._pictures[1].t < self._now() - BEHIND:
                self._pictures.popleft()


class FileSource(_Player):
    failure = "This video couldn't be opened."

    def __init__(self, view: str, path: Path, starts_after: float = 0):
        super().__init__(view)
        self.path, self.starts_after = Path(path), starts_after
        try:
            self._first = self._read_first()
        except (OSError, ValueError, IndexError, StopIteration):  # av's errors are OSError or ValueError
            self._fail()

    def _read_first(self) -> np.ndarray:
        with av.open(str(self.path)) as video:
            return upright(next(video.decode(video.streams.video[0])))

    def still(self) -> np.ndarray:
        if self._failed:
            raise OSError(self.message)
        return self._first

    def _play(self) -> None:
        with av.open(str(self.path)) as video:
            stream = video.streams.video[0]
            stream.codec_context.thread_type = "AUTO"
            first = kept = None
            t = self.starts_after
            for frame in video.decode(stream):
                first = frame.time if first is None else first
                t = frame.time - first + self.starts_after
                while t > self._now() + AHEAD:
                    if self._stop.wait(0.01):
                        return
                if self._stop.is_set():
                    return
                late = t < self._now() - GAP  # catch up by not converting pictures nobody will see
                if kept is None or (t - kept >= GAP - 0.002 and not late):
                    self._keep(t, frame)
                    kept = t
            self._ended = t + 1 / float(stream.average_rate or 25)


class CameraSource(_Player):
    failure = "This camera stopped or couldn't be opened. Check that it's plugged in and allowed under Privacy & Security."

    def __init__(self, view: str, index: int):
        super().__init__(view)
        self.index = index

    def _open(self):
        wanted = {"framerate": "30", "video_size": "1280x720", "pixel_format": "uyvy422"}
        try:
            return av.open(f"{self.index}:none", format="avfoundation", options=wanted)
        except (OSError, ValueError):  # a camera without that size: take what it offers
            return av.open(f"{self.index}:none", format="avfoundation", options={"framerate": "30"})

    def still(self) -> np.ndarray:
        try:
            with self._open() as camera:
                for i, frame in enumerate(camera.decode(video=0)):
                    if i == 12:  # the first pictures are dark while the camera adjusts
                        return upright(frame)
        except (OSError, ValueError, IndexError):
            self._fail()
        raise OSError(self.message or self.failure)

    def _play(self) -> None:
        with self._open() as camera:
            kept = -1.0
            for frame in camera.decode(video=0):
                if self._stop.is_set():
                    return
                now = self._now()
                if now - kept >= GAP - 0.002:
                    self._keep(now, frame)
                    kept = now
        raise OSError("the camera went away")


def cameras() -> list[tuple[int, str]]:
    """Plug-in cameras on this Mac, without screen recording or microphones."""
    found: dict[int, str] = {}
    for device in av.enumerate_input_devices("avfoundation"):
        index, name = int(device.name), device.description.split("  [uid")[0]
        if index in found or name.startswith("Capture screen"):
            break  # numbering starts again at the microphones
        found[index] = name
    return list(found.items())


def has_cuts(path: Path) -> bool:
    """True when the video switches scene or the camera moves, judged from its key frames.

    People walking change a small part of the picture; a cut changes most of it.
    """
    before = None
    with av.open(str(path)) as video:
        stream = video.streams.video[0]
        stream.codec_context.skip_frame = "NONKEY"
        for frame in video.decode(stream):
            small = frame.reformat(width=64, height=36, format="gray").to_ndarray().astype(np.float32) / 255
            if before is not None and np.median(np.abs(small - before)) > config.CUT_CHANGE:
                return True
            before = small
    return False
