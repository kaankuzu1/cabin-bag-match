"""The answer sheet: who carries what, in which order, and where everyone is in each picture.

Only the scoring command may read it. Nothing is rendered: visibility is measured with rays from the camera.
"""
import json
import math

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

import moments

EVERY = 3                                        # pictures between samples: 5 a second
SEEN = .30                                       # smallest share of an object that counts as visible
GRID = 36                                        # rays across and down each object
NOTE = ("Boxes are sampled 5 times a second, as fractions of the picture, around the part that can be seen. A row exists "
        "only while at least 30% of the object's outline is unobstructed and inside the picture. A person's box leaves "
        "out their bags; a backpack's box leaves out its shoulder straps.")


def surface_of(objects, dg):
    """World-space points and faces of posed objects."""
    points, faces, first = [], [], 0
    for o in objects:
        e = o.evaluated_get(dg)
        me = e.to_mesh()
        v = np.empty(len(me.vertices) * 3, dtype=np.float32)
        me.vertices.foreach_get('co', v)
        m = np.array(e.matrix_world)
        points.append(v.reshape(-1, 3) @ m[:3, :3].T + m[:3, 3])
        me.calc_loop_triangles()
        t = np.empty(len(me.loop_triangles) * 3, dtype=np.int32)
        me.loop_triangles.foreach_get('vertices', t)
        faces.append(t.reshape(-1, 3) + first)
        first += len(me.vertices)
        e.to_mesh_clear()
    points = np.concatenate(points)
    return points, BVHTree.FromPolygons(points.tolist(), np.concatenate(faces).tolist())


class Eye:
    """A camera as plain maths: picture fractions to rays and back."""

    def __init__(self, camera):
        m = camera.matrix_world.normalized()
        self.at, self.turn = m.translation.copy(), np.array(m.to_3x3())
        self.half_w = camera.data.sensor_width / 2 / camera.data.lens
        self.half_h = self.half_w * 720 / 1280

    def project(self, points, nearest=.15):
        p = (np.asarray(points) - np.array(self.at)) @ self.turn
        depth = np.maximum(-p[:, 2], nearest)
        return np.stack([.5 + p[:, 0] / depth / self.half_w / 2, .5 - p[:, 1] / depth / self.half_h / 2], axis=1)

    def ray(self, x, y):
        return Vector(self.turn @ np.array([(2 * x - 1) * self.half_w, (1 - 2 * y) * self.half_h, -1])).normalized()


def visible_box(eye, name, shapes, straps, scenery):
    """Box around the visible part of an object, or None when too little of it can be seen."""
    points, tree = shapes[name]
    flat = eye.project(points)
    (x0, y0), (x1, y1) = flat.min(0), flat.max(0)
    if x1 <= 0 or y1 <= 0 or x0 >= 1 or y0 >= 1:
        return None
    blockers = [t for n, (_, t) in shapes.items() if n != name] + straps + [scenery]
    whole, seen = [], []
    for j in range(GRID):
        for i in range(GRID):
            x, y = x0 + (x1 - x0) * (i + .5) / GRID, y0 + (y1 - y0) * (j + .5) / GRID
            ray = eye.ray(x, y)
            distance = tree.ray_cast(eye.at, ray)[3]
            if distance is None:
                continue
            whole.append((i, j))
            if 0 <= x <= 1 and 0 <= y <= 1 and all(b.ray_cast(eye.at, ray, distance - .004)[0] is None for b in blockers):
                seen.append((i, j))
    if not whole or len(seen) < SEEN * len(whole):
        return None
    whole, seen = np.array(whole), np.array(seen)
    low, high, wlow, whigh = seen.min(0), seen.max(0), whole.min(0), whole.max(0)
    corner, size = np.array([x0, y0]), np.array([x1 - x0, y1 - y0]) / GRID
    # Where the outermost ray that hits the object is unobstructed, the true outline is the edge.
    start = np.where(low <= wlow, corner, corner + low * size)
    end = np.where(high >= whigh, corner + GRID * size, corner + (high + 1) * size)
    return [round(float(v), 4) for v in np.clip(np.concatenate([start, end]), 0, 1)]


def boxes(cameras, solid, movers, straps):
    """movers: name -> (object, first picture, last picture). Straps block the view but have no box."""
    scene, dg = bpy.context.scene, bpy.context.evaluated_depsgraph_get()
    scenery = surface_of(solid, dg)[1]
    eyes = {view: Eye(camera) for view, camera in cameras.items()}
    out = {view: {} for view in cameras}
    for frame in range(0, int(moments.DURATION * moments.FPS), EVERY):
        scene.frame_set(frame)
        dg = bpy.context.evaluated_depsgraph_get()
        here = {n: o for n, (o, a, b) in movers.items() if a <= frame <= b}
        shapes = {n: surface_of([o], dg) for n, o in here.items()}
        bands = [surface_of([o], dg)[1] for o, a, b in straps if a <= frame <= b]
        for view, eye in eyes.items():
            for name in here:
                if name != "agent" and (b := visible_box(eye, name, shapes, bands, scenery)):
                    out[view].setdefault(name, []).append([round(frame / moments.FPS, 3), *b])
        if frame % 150 == 0:
            print('TRUTH', round(frame / moments.FPS), 's', sorted(here), flush=True)
    return {view: dict(sorted(rows.items())) for view, rows in out.items()}


def write(path, routes, found):
    def order(when):
        return {name: i + 1 for i, name in enumerate(sorted(routes, key=lambda n: when(routes[n])))}
    scan, door = order(lambda r: r.scan_time()), order(lambda r: r.door_time())
    data = {
        "people": [{"id": n, "scan_order": scan[n], "door_order": door[n],
                    "bags": [b["id"] for b in moments.BAGS if b["owner"] == n]} for n in sorted(routes)],
        "bags": [{"id": b["id"], "kind": b["kind"], "color": b["color"]} for b in moments.BAGS],
        "planned_flags": moments.PLANNED_FLAGS,
        "allowed_flags": moments.ALLOWED_FLAGS,
        "note": NOTE,
        "boxes": found,
    }
    body = json.dumps(data)
    path.write_text(body.replace('], [', '],\n [').replace('"boxes"', '\n"boxes"') + '\n')


def print_areas(cameras):
    """The areas a person would draw when setting this scene up, as fractions of each picture."""
    for view, named in moments.AREAS.items():
        for name, corners in named.items():
            print('AREA', view, name, np.round(Eye(cameras[view]).project(corners), 4).tolist())
