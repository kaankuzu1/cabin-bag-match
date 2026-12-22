"""Finds people and cabin bags in one picture.

Speed check: python -m cabinmatch.detector --bench <picture>
"""
import argparse
import statistics
import time
from typing import Literal

import numpy as np
from PIL import Image

from cabinmatch import config
from cabinmatch.gpu import GPU
from cabinmatch.types import Detection, Detector

Size = Literal["nano", "small", "medium"]

WARMUP_RUNS = 5
TIMED_RUNS = 60
CAMERAS = 2


def _shared(a: Detection, b: Detection) -> tuple[float, float, float]:
    """Areas: what both boxes cover, a, b."""
    ax0, ay0, ax1, ay1 = a.box
    bx0, by0, bx1, by1 = b.box
    both = max(0.0, min(ax1, bx1) - max(ax0, bx0)) * max(0.0, min(ay1, by1) - max(ay0, by0))
    return both, (ax1 - ax0) * (ay1 - ay0), (bx1 - bx0) * (by1 - by0)


def _same_thing(weaker: Detection, stronger: Detection) -> bool:
    if weaker.kind != stronger.kind:
        return False
    both, a, b = _shared(weaker, stronger)
    if both > config.DUPLICATE_OVERLAP * (a + b - both):
        return True
    # A bag is sometimes found twice, whole and in part. Two real bags in one place both score well.
    return weaker.kind == "bag" and weaker.score < config.NEW_TRACK_MIN and both > 0.5 * min(a, b)


def tidy(raw: list[Detection]) -> list[Detection]:
    """Drop unwanted objects, weak boxes and duplicates. Strongest first."""
    strong = [d for d in raw if d.label in config.MIN_SCORE and d.score >= config.MIN_SCORE[d.label]]
    kept: list[Detection] = []
    for d in sorted(strong, key=lambda d: d.score, reverse=True):
        if not any(_same_thing(d, k) for k in kept):
            kept.append(d)
    return kept


class RFDETRDetector(Detector):
    def __init__(self, size: Size = config.DETECTOR, *, precision: str = config.PRECISION):
        import rfdetr  # slow to import, and tidy() does not need it

        model = {"nano": rfdetr.RFDETRNano, "small": rfdetr.RFDETRSmall, "medium": rfdetr.RFDETRMedium}[size]
        # Compiled for one picture at a time; this takes several seconds.
        self._predictor = model(device="mps").inference(dtype=precision, batch_size=1)

    def detect(self, image: np.ndarray) -> list[Detection]:
        with GPU:
            found = self._predictor.predict(image, threshold=min(config.MIN_SCORE.values()), include_source_image=False)
        height, width = image.shape[:2]
        boxes = np.clip(found.xyxy / (width, height, width, height), 0, 1)
        return tidy([
            Detection("person" if label == "person" else "bag", str(label), tuple(box), float(score))
            for box, label, score in zip(boxes.tolist(), found.data["class_name"], found.confidence)
        ])


def bench(picture: str, sizes: list[Size]) -> None:
    image = np.array(Image.open(picture).convert("RGB"))
    print(f"{picture}  {image.shape[1]}x{image.shape[0]}, {WARMUP_RUNS} warm-up and {TIMED_RUNS} timed runs")
    print(f"{'size':<8}{'precision':<11}{'median ms':>10}{'per second per camera':>24}  found")
    for size in sizes:
        for precision in ("float32", "float16"):
            detector = RFDETRDetector(size, precision=precision)
            for _ in range(WARMUP_RUNS):
                detector.detect(image)
            times = []
            for _ in range(TIMED_RUNS):
                start = time.perf_counter()
                found = detector.detect(image)
                times.append(time.perf_counter() - start)
            median = statistics.median(times)
            labels = ", ".join(f"{d.label} {d.score:.2f}" for d in found)
            print(f"{size:<8}{precision:<11}{median * 1000:>10.1f}{1 / median / CAMERAS:>24.1f}  {labels}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m cabinmatch.detector")
    parser.add_argument("--bench", metavar="PICTURE", required=True, help="time the detector on this picture")
    parser.add_argument("--sizes", nargs="+", default=["small", "nano"], choices=["nano", "small", "medium"])
    args = parser.parse_args()
    bench(args.bench, args.sizes)


if __name__ == "__main__":
    main()
