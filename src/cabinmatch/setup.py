"""What the operator sets up once per recording: the views, the areas on them, and how passengers are named."""
import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Literal

from cabinmatch.sources import CameraSource, FileSource, Source
from cabinmatch.types import Box, Point

PLACE = {"gate": "ticket check", "door": "aircraft door"}


@dataclass
class ViewSetup:
    role: Literal["gate", "door"]
    source: str  # a file path, or "camera:0"
    starts_after: float = 0
    scanner: Box | None = None
    staff: Box | None = None
    door_line: tuple[Point, Point] | None = None
    inward: Literal["left", "right"] = "right"  # side of the line, going from its first to its second point


@dataclass
class Setup:
    name: str
    views: list[ViewSetup] = field(default_factory=list)
    labels: Literal["invented", "neutral"] = "neutral"
    simulation: bool = False

    def view(self, role: str) -> ViewSetup | None:
        return next((v for v in self.views if v.role == role), None)


def from_dict(d: dict) -> Setup:
    """Build a setup from JSON. Raises TypeError, KeyError or ValueError when it doesn't make sense."""
    views = []
    for v in d["views"]:
        v = dict(v)
        for area in ("scanner", "staff"):
            if v.get(area) is not None:
                x0, y0, x1, y1 = map(float, v[area])
                v[area] = (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
        if v.get("door_line") is not None:
            (ax, ay), (bx, by) = v["door_line"]
            v["door_line"] = ((float(ax), float(ay)), (float(bx), float(by)))
        v["starts_after"] = max(0.0, float(v.get("starts_after") or 0))
        views.append(ViewSetup(**v))
    return Setup(str(d["name"]).strip(), views, d.get("labels", "neutral"), bool(d.get("simulation")))


def file_name(name: str) -> str:
    return re.sub(r"[^\w]+", "-", name.lower()).strip("-") or "setup"


def save(s: Setup, folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{file_name(s.name)}.json"
    path.write_text(json.dumps(asdict(s), indent=2, ensure_ascii=False) + "\n")
    return path


def load(path: Path) -> Setup:
    return from_dict(json.loads(Path(path).read_text()))


def problems(s: Setup) -> list[str]:
    """What still has to be done before this setup can start, in plain words."""
    found = []
    if not s.name:
        found.append("Give this setup a name.")
    roles = [v.role for v in s.views]
    if "gate" not in roles:
        found.append("Add a video or camera for the ticket check.")
    if any(role not in PLACE for role in roles) or len(set(roles)) < len(roles):
        found.append("Use one view for the ticket check and at most one for the aircraft door.")
    for v in s.views:
        if v.role == "gate" and not v.scanner:
            found.append("Draw the scanner area on the ticket check picture.")
        if v.role == "door" and (not v.door_line or v.door_line[0] == v.door_line[1]):
            found.append("Draw the door line on the aircraft door picture.")
        if not v.source:
            found.append(f"Choose a video or camera for the {PLACE.get(v.role, 'view')}.")
    return found


def open_source(v: ViewSetup, base: Path = Path(".")) -> Source:
    """Relative paths are looked up in base, the project folder."""
    if v.source.startswith("camera:"):
        return CameraSource(v.role, int(v.source.removeprefix("camera:")))
    return FileSource(v.role, base / Path(v.source).expanduser(), v.starts_after)
