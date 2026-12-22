"""What happens in the boarding scene, as plain data. build_scene.py turns it into pictures and truth.json.

Metres and seconds. The aircraft is towards +x and the scanner is near x = 0.6. Passengers walk along +x, so
their right-hand side is towards -y, where both cameras are.
"""
FPS = 15
DURATION = 100.0

FLIGHT, GATE = "ZZ 0417", "B12"

CAMERAS = {
    "gate": {"at": (-1.5, -4.5, 2.6), "look_at": (-0.1, 0.3, 1.05), "lens": 23},
    "door": {"at": (6.35, -1.75, 2.25), "look_at": (9.3, 0.25, 0.85), "lens": 19},
}
LIGHT = {"sun": 2.2, "sky": 0.9, "hall_lamps": 38, "bridge_lamps": 26, "exposure": 0.2}

# Where the later setup should draw its areas, on the floor of the scene (corners in order).
AREAS = {
    "gate": {"scanner_area": [(-0.4, -0.4, 0), (0.75, -0.4, 0), (0.75, 0.6, 0), (-0.4, 0.6, 0)],
             "staff_area": [(-0.75, 1.85, 0.9), (0.95, 1.85, 0.9), (0.95, 1.85, 2.0), (-0.75, 1.85, 2.0)]},
    "door": {"door_line": [(9.3, 0.8, 0), (9.3, -0.8, 0)]},
}
DOOR_X = 9.86                                    # the aircraft skin: passing it is boarding

AGENT = {"look": "Business_Female_01", "sex": "f", "at": (0.12, 1.85), "clip": "f_idle_neutral_01"}

# path: (x, y) corners, joined smoothly. The walk through the aircraft door is added by the builder.
# stops: at x, for a number of seconds. "scan" holds the phone to the scanner. "park" stands the suitcase upright.
# start: when the person is at the first corner, out of view.
PEOPLE = [
    {"id": "P1", "look": "Male_Adult_14", "sex": "m", "walk": "m_walk_neutral_03", "speed": 1.30, "start": 0.4,
     "path": [(-5.4, -0.10), (0.1, 0.05), (2.2, 0.0), (4.6, -0.42), (6.2, -0.42), (9.0, 0.12)],
     "stops": [{"x": 0.10, "seconds": 2.0, "do": "scan"}, {"x": 5.2, "seconds": 11.4}]},
    {"id": "P2", "look": "Male_Adult_08", "sex": "m", "walk": "m_walk_neutral", "speed": 1.45, "start": 10.4,
     "path": [(-5.4, -0.15), (0.1, 0.05), (2.2, 0.05), (4.2, 0.50), (6.0, 0.50), (9.0, 0.12)],
     "stops": [{"x": 0.12, "seconds": 2.0, "do": "scan"}]},
    {"id": "P4", "look": "Male_Adult_17", "sex": "m", "walk": "m_walk_neutral_02", "speed": 1.25, "start": 24.0,
     "path": [(-5.4, 0.30), (0.1, 0.25), (2.0, 0.30), (7.6, 0.30), (9.0, 0.05)],
     "stops": [{"x": 0.14, "seconds": 1.9, "do": "scan"}, {"x": 1.75, "seconds": 2.2}]},
    {"id": "P5", "look": "Female_Adult_05", "sex": "f", "walk": "f_walk_neutral", "idle": "f_idle_neutral_03",
     "speed": 1.25, "start": 24.0,
     "path": [(-5.4, -0.30), (-1.2, -0.30), (0.18, 0.12), (1.75, -0.30), (7.6, -0.30), (9.0, 0.12)],
     "stops": [{"x": -1.15, "seconds": 2.1}, {"x": 0.18, "seconds": 1.9, "do": "scan"},
               {"x": 7.7, "seconds": 0.5, "park": False}]},
    {"id": "P6", "look": "Business_Male_02", "sex": "m", "walk": "m_walk_neutral_02", "speed": 1.35, "start": 44.0,
     "path": [(-5.4, -0.10), (0.1, 0.05), (2.2, -0.05), (6.0, -0.05), (9.0, 0.12)],
     "stops": [{"x": 0.12, "seconds": 2.0, "do": "scan"}]},
    {"id": "P7", "look": "Business_Male_05", "sex": "m", "walk": "m_walk_neutral", "idle": "m_idle_neutral_03",
     "speed": 1.35, "start": 46.0,
     "path": [(-5.4, -0.20), (-1.6, -0.20), (0.1, 0.05), (2.2, 0.0), (6.0, 0.0), (9.0, 0.12)],
     "stops": [{"x": -1.6, "seconds": 2.6}, {"x": 0.12, "seconds": 2.0, "do": "scan"}]},
    {"id": "P8", "look": "Female_Adult_01", "sex": "f", "walk": "f_walk_neutral_01", "speed": 1.25, "start": 66.0,
     "path": [(-5.4, -0.10), (0.18, 0.12), (2.2, 0.0), (4.4, 0.30), (6.2, 0.30), (9.0, 0.05)],
     "stops": [{"x": 0.18, "seconds": 2.1, "do": "scan"}, {"x": 5.5, "seconds": 10.5}]},
    {"id": "P3", "look": "Female_Adult_03", "sex": "f", "walk": "f_walk_neutral_02", "speed": 1.25, "start": 74.0,
     "path": [(-5.4, -0.15), (0.18, 0.12), (2.2, 0.0), (4.4, -0.46), (6.2, -0.46), (9.0, -0.12)],
     "stops": [{"x": 0.18, "seconds": 2.0, "do": "scan"}, {"x": 5.5, "seconds": 5.0}]},
]

BAGS = [
    {"id": "B1", "kind": "suitcase", "color": "silver", "style": "ribbed", "owner": "P1", "hand": "R"},
    {"id": "B2", "kind": "suitcase", "color": "black", "style": "soft", "owner": "P2", "hand": "R"},
    {"id": "B3", "kind": "backpack", "color": "red", "owner": "P2"},
    {"id": "B4", "kind": "backpack", "color": "navy", "owner": "P4"},
    {"id": "B5", "kind": "suitcase", "color": "blue", "style": "ribbed", "owner": "P5", "hand": "R"},
    {"id": "B6", "kind": "suitcase", "color": "black", "style": "ribbed", "owner": "P6", "hand": "R"},
    {"id": "B7", "kind": "suitcase", "color": "black", "style": "ribbed", "owner": "P7", "hand": "R", "tag": True},
    {"id": "B8", "kind": "suitcase", "color": "green", "style": "ribbed", "owner": "P8", "hand": "R"},
]

# Between the two views. Both are standing still with the suitcase upright between them.
HANDOVERS = [{"bag": "B8", "to": "P3", "hand": "L", "at": 87.0}]

PLANNED_FLAGS = [{"moment": 6, "people": ["P8", "P3"], "bags": ["B8"], "kind": "door_conflict"}]
ALLOWED_FLAGS = [{"moment": 4, "people": ["P4", "P5"]}, {"moment": 5, "people": ["P6", "P7"]}]

# Pictures for checking each moment by eye: (name, view, second).
STILLS = [
    ("moment-1-one-suitcase", "gate", 3.6),
    ("moment-1-scanning", "gate", 6.0),
    ("moment-2-suitcase-and-backpack", "gate", 13.2),
    ("moment-2-at-the-door", "door", 22.0),
    ("moment-3-no-bags", "gate", 77.6),
    ("moment-4-side-by-side", "gate", 26.6),
    ("moment-4-together-again", "gate", 35.8),
    ("moment-4-at-the-door", "door", 39.4),
    ("moment-5-two-black-suitcases", "gate", 50.0),
    ("moment-5-second-one", "door", 61.4),
    ("moment-6-before-the-handover", "gate", 69.4),
    ("moment-6-after-the-handover", "door", 93.0),
    ("moment-7-agent-alone", "gate", 20.0),
    ("moment-8-overtaken-p1-second", "door", 25.4),
]
