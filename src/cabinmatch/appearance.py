"""What a person or bag looks like, as numbers that can be compared. No faces: clothing, shape and colour.

Get the model once, while online: python -m cabinmatch.appearance --download
Learn what people and bags have in common: python -m cabinmatch.appearance --learn-usual <pictures>
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from cabinmatch import config
from cabinmatch.gpu import GPU
from cabinmatch.types import Box

MODEL = "facebook/dinov2-small"
PATCH = 14
SIZES = {"person": (224, 112), "bag": (168, 140)}  # height and width the model sees, in whole patches
BANDS = 3  # a person's hair, top and trousers fall in different thirds
HUES, SHADES = 12, 5
USUAL = Path(__file__).parent / "data" / "usual_looks.npz"


def crop(image: np.ndarray, box: Box, margin: float = 0) -> np.ndarray:
    """The part of the picture inside the box; at least 2 x 2 pixels."""
    height, width = image.shape[:2]
    x0, y0, x1, y1 = box
    dx, dy = (x1 - x0) * margin, (y1 - y0) * margin
    left, top = min(width - 2, max(0, int((x0 - dx) * width))), min(height - 2, max(0, int((y0 - dy) * height)))
    right, bottom = int(np.ceil((x1 + dx) * width)), int(np.ceil((y1 + dy) * height))
    return image[top:max(top + 2, bottom), left:max(left + 2, right)]


def _hsv(image: np.ndarray, size: tuple[int, ...]) -> np.ndarray:
    small = Image.fromarray(image).resize(size, Image.Resampling.BOX).convert("HSV")
    return np.asarray(small, np.float32) / 255


def _unit(v: np.ndarray) -> np.ndarray:
    return v / (np.linalg.norm(v) + 1e-9)


def _thirds(height: int) -> list[np.ndarray]:
    return np.array_split(np.arange(height), BANDS)


def _subject(patches: np.ndarray) -> np.ndarray:
    """How surely each patch shows the person or bag: unlike the patches along the edge, and near the middle."""
    q = patches / np.linalg.norm(patches, axis=-1, keepdims=True)
    edge = np.concatenate([q[:, 0], q[:, -1], q[0]])
    unlike = 1 - np.sort(q @ edge.T, axis=-1)[..., -5:].mean(-1)
    unlike = (unlike - unlike.min()) / (np.ptp(unlike) + 1e-9)
    middle = np.exp(-np.linspace(-1, 1, patches.shape[1]) ** 2 / 0.5)
    return np.clip(unlike - 0.2, 0, 1) * middle + 1e-6


def _shapes(patches: np.ndarray, subject: np.ndarray) -> np.ndarray:
    parts = [_unit((patches[r] * subject[r][..., None]).sum((0, 1))) for r in _thirds(len(patches))]
    return np.concatenate(parts) / np.sqrt(BANDS)


def _colors(image: np.ndarray, subject: np.ndarray) -> np.ndarray:
    """How much of each colour the subject has in its top, middle and bottom third."""
    hsv = _hsv(image, image.shape[1::-1])
    weight = np.asarray(Image.fromarray(subject.astype(np.float32)).resize(image.shape[1::-1], Image.Resampling.BILINEAR))
    parts = []
    for rows in _thirds(len(image)):
        h, s, v = (hsv[rows][..., i].ravel() for i in range(3))
        w = weight[rows].ravel()
        colored = np.clip((s - 0.15) / 0.2, 0, 1) * np.clip((v - 0.12) / 0.15, 0, 1)
        hue = np.histogram(h, HUES, (0, 1), weights=w * colored)[0]
        shade = np.histogram(v, SHADES, (0, 1), weights=w * (1 - colored))[0]
        hue = (hue + 0.5 * np.roll(hue, 1) + 0.5 * np.roll(hue, -1)) / 2  # small shifts in light change little
        parts.append(_unit(np.concatenate([hue, np.convolve(shade, [0.25, 0.5, 0.25], "same")])))
    return np.concatenate(parts) / np.sqrt(BANDS)


class Looks:
    def __init__(self):
        import torch
        from transformers import AutoModel

        self._torch = torch
        self._device = "mps" if torch.backends.mps.is_available() else "cpu"
        self._model = AutoModel.from_pretrained(MODEL, local_files_only=True).eval().to(self._device)
        self._mean = torch.tensor([0.485, 0.456, 0.406], device=self._device).view(1, 3, 1, 1)
        self._usual = dict(np.load(USUAL)) if USUAL.exists() else {}
        self._std = torch.tensor([0.229, 0.224, 0.225], device=self._device).view(1, 3, 1, 1)

    def of(self, image: np.ndarray, box: Box, kind: str = "person") -> np.ndarray:
        """Unit vector of what sets this person or bag apart: what they all have in common is taken out."""
        look = self._raw(image, box, kind)
        return _unit(look - config.USUAL_SHARE[kind] * self._usual[kind]) if kind in self._usual else look

    def _raw(self, image: np.ndarray, box: Box, kind: str) -> np.ndarray:
        """Unit vector. The parts are weighted so that a dot product mixes shape and colour similarity."""
        height, width = SIZES[kind]
        part = np.array(Image.fromarray(crop(image, box)).resize((width, height), Image.Resampling.BICUBIC))
        patches = self._patches(part)
        subject = _subject(patches)
        share = config.SHAPE_SHARE
        return np.concatenate([_shapes(patches, subject) * np.sqrt(share), _colors(part, subject) * np.sqrt(1 - share)]
                              ).astype(np.float32)

    def _patches(self, part: np.ndarray) -> np.ndarray:
        with GPU:
            return self._run(part).reshape(part.shape[0] // PATCH, part.shape[1] // PATCH, -1)

    def _run(self, part: np.ndarray) -> np.ndarray:
        torch = self._torch
        pixels = torch.from_numpy(part).to(self._device).permute(2, 0, 1)[None].float() / 255
        with torch.inference_mode():
            tokens = self._model((pixels - self._mean) / self._std).last_hidden_state[0, 1:].float().cpu()
        return tokens.numpy()


def similar(a: np.ndarray, b: np.ndarray) -> float:
    """0 to 1."""
    return float(np.clip(np.dot(a, b), 0, 1))


def color_name(image: np.ndarray, box: Box) -> str:
    """The main colour of the middle of the box, in everyday words."""
    x0, y0, x1, y1 = box
    dx, dy = (x1 - x0) * 0.22, (y1 - y0) * 0.2
    hsv = _hsv(crop(image, (x0 + dx, y0 + dy, x1 - dx, y1 - dy)), (24, 24)).reshape(-1, 3)
    names = [_name(h * 360, s, v) for h, s, v in hsv]
    return max(sorted(set(names)), key=names.count)


def _name(hue: float, s: float, v: float) -> str:
    if v < 0.22 or (v < 0.32 and s < 0.35):
        return "Black"
    if s < (0.28 if 170 <= hue < 255 else 0.16):  # daylight and dim halls give grey and silver a blue tint
        return "White" if v > 0.9 else "Silver" if v > 0.6 else "Grey"
    if hue < 14 or hue >= 345:
        return "Pink" if s < 0.5 and v > 0.65 else "Brown" if v < 0.45 and s < 0.65 else "Red"
    if hue < 42:
        return "Brown" if v < 0.7 or s < 0.45 else "Orange"
    if hue < 70:
        return "Yellow"
    if hue < 170:
        return "Green"
    if hue < 255:
        return "Navy" if v < 0.5 else "Blue"
    if hue < 290:
        return "Purple"
    return "Pink" if v > 0.6 else "Purple"


def learn_usual(pictures: list[str]) -> None:
    """Averages how people and bags look over many pictures, as found by the detector."""
    from cabinmatch.detector import RFDETRDetector
    detector, looks, seen = RFDETRDetector(), Looks(), {"person": [], "bag": []}
    for path in pictures:
        image = np.array(Image.open(path).convert("RGB"))
        for d in detector.detect(image):
            x0, y0, x1, y1 = d.box
            whole = min(x0, y0, 1 - x1, 1 - y1) > config.CLEAR_EDGE
            if whole and (d.kind == "bag" or y1 - y0 > 0.25):  # not someone far away or behind a counter
                seen[d.kind].append(looks._raw(image, d.box, d.kind))
    np.savez(USUAL, **{kind: np.mean(all, axis=0).astype(np.float32) for kind, all in seen.items()})
    print({kind: len(all) for kind, all in seen.items()}, "->", USUAL)


if __name__ == "__main__":
    if sys.argv[1:] == ["--download"]:
        from huggingface_hub import snapshot_download
        print(snapshot_download(MODEL, allow_patterns=["config.json", "model.safetensors", "preprocessor_config.json"]))
    elif sys.argv[1:2] == ["--learn-usual"] and sys.argv[2:]:
        learn_usual(sys.argv[2:])
    else:
        sys.exit(__doc__)
