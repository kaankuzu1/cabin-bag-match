"""A second, different boarding, only for checking the settings that were tuned on the first (moments.py).

Other clothes in every role, other bags, a new order, dimmer light, and both cameras moved by 40 cm.
"""
from moments import AGENT, AREAS, DOOR_X, FLIGHT, FPS, GATE  # noqa: F401

DURATION = 64.0

CAMERAS = {
    "gate": {"at": (-1.2, -4.75, 2.7), "look_at": (-0.1, 0.3, 1.05), "lens": 23},
    "door": {"at": (6.42, -1.42, 2.06), "look_at": (9.3, 0.25, 0.85), "lens": 19},
}
LIGHT = {"sun": 1.2, "sky": 0.55, "hall_lamps": 24, "bridge_lamps": 17, "exposure": 0.1}

PEOPLE = [
    {"id": "P1", "look": "Male_Adult_14", "sex": "m", "walk": "m_walk_neutral_03", "speed": 1.25, "start": 0.4,
     "path": [(-5.4, -0.10), (0.18, 0.12), (2.2, 0.0), (4.4, 0.30), (6.2, 0.30), (9.0, 0.05)],
     "stops": [{"x": 0.18, "seconds": 2.1, "do": "scan"}, {"x": 5.5, "seconds": 10.5}]},
    {"id": "P2", "look": "Business_Male_02", "sex": "m", "walk": "m_walk_neutral_02", "speed": 1.25, "start": 8.4,
     "path": [(-5.4, -0.15), (0.18, 0.12), (2.2, 0.0), (4.4, -0.46), (6.2, -0.46), (9.0, -0.12)],
     "stops": [{"x": 0.18, "seconds": 2.0, "do": "scan"}, {"x": 5.5, "seconds": 5.0}]},
    {"id": "P3", "look": "Male_Adult_08", "sex": "m", "walk": "m_walk_neutral", "speed": 1.25, "start": 21.0,
     "path": [(-5.4, 0.30), (0.1, 0.25), (2.0, 0.30), (7.6, 0.30), (9.0, 0.05)],
     "stops": [{"x": 0.14, "seconds": 1.9, "do": "scan"}, {"x": 1.75, "seconds": 2.2}]},
    {"id": "P4", "look": "Female_Adult_01", "sex": "f", "walk": "f_walk_neutral_01", "idle": "f_idle_neutral_03",
     "speed": 1.25, "start": 21.0,
     "path": [(-5.4, -0.30), (-1.2, -0.30), (0.18, 0.12), (1.75, -0.30), (7.6, -0.30), (9.0, 0.12)],
     "stops": [{"x": -1.15, "seconds": 2.1}, {"x": 0.18, "seconds": 1.9, "do": "scan"},
               {"x": 7.7, "seconds": 0.5, "park": False}]},
    {"id": "P5", "look": "Female_Adult_05", "sex": "f", "walk": "f_walk_neutral", "speed": 1.35, "start": 40.0,
     "path": [(-5.4, -0.10), (0.1, 0.05), (2.2, -0.05), (6.0, -0.05), (9.0, 0.12)],
     "stops": [{"x": 0.12, "seconds": 2.0, "do": "scan"}]},
    {"id": "P6", "look": "Female_Adult_03", "sex": "f", "walk": "f_walk_neutral_02", "idle": "f_idle_neutral_03",
     "speed": 1.35, "start": 42.0,
     "path": [(-5.4, -0.20), (-1.6, -0.20), (0.1, 0.05), (2.2, 0.0), (6.0, 0.0), (9.0, 0.12)],
     "stops": [{"x": -1.6, "seconds": 2.6}, {"x": 0.12, "seconds": 2.0, "do": "scan"}]},
]

BAGS = [
    {"id": "B1", "kind": "suitcase", "color": "black", "style": "soft", "owner": "P1", "hand": "R"},
    {"id": "B2", "kind": "backpack", "color": "navy", "owner": "P3"},
    {"id": "B3", "kind": "suitcase", "color": "green", "style": "ribbed", "owner": "P4", "hand": "R"},
    {"id": "B4", "kind": "suitcase", "color": "silver", "style": "ribbed", "owner": "P5", "hand": "R"},
    {"id": "B5", "kind": "suitcase", "color": "silver", "style": "ribbed", "owner": "P6", "hand": "R", "tag": True},
]

HANDOVERS = [{"bag": "B1", "to": "P2", "hand": "L", "at": 21.4}]

PLANNED_FLAGS = [{"moment": 6, "people": ["P1", "P2"], "bags": ["B1"], "kind": "door_conflict"}]
ALLOWED_FLAGS = [{"moment": 4, "people": ["P3", "P4"]}, {"moment": 5, "people": ["P5", "P6"]}]
STILLS = [
    ("second-handover-before", "gate", 4.6),
    ("second-side-by-side", "gate", 24.0),
    ("second-same-suitcases", "gate", 46.0),
    ("second-handover-after", "door", 27.4),
    ("second-pair-at-the-door", "door", 38.0),
    ("second-same-suitcase-at-the-door", "door", 57.4),
]
