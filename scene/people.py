"""People: their route and timing, and how a motion-captured walk is put on each body.

A character faces -Y at yaw 0, so its right-hand side is -X. Bone axes (from the Rocketbox rigs): X runs along
the bone, a hand's Y is perpendicular to the palm, and elbows and fingers bend about Z.
"""
import math
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector

import moments

ASSETS = Path(__file__).resolve().parent / "assets"
UP = Vector((0, 0, 1))
BODY = ['Pelvis', 'Spine', 'Spine1', 'Spine2', 'Neck', 'Head']
for _s in 'LR':
    BODY += [f'{_s} {b}' for b in ('Clavicle', 'UpperArm', 'Forearm', 'Hand', 'Thigh', 'Calf', 'Foot', 'Toe0')]
    BODY += [f'{_s} Finger{f}{j}' for f in range(5) for j in ('', '1', '2')]


def smooth(x):
    x = max(0, min(1, x))
    return x * x * (3 - 2 * x)


def turn(yaw):
    return Quaternion((0, 0, 1), yaw)


# ---------- fast keying: collect every value first, then write whole curves at once ----------
KEYS = {}


def key(o, path, frame, value):
    KEYS.setdefault((o, path), []).append((frame, *value))


def flush():
    curves = {}
    for (o, path), rows in KEYS.items():
        o.keyframe_insert(path, frame=rows[0][0])
    for (o, path), rows in KEYS.items():
        if o not in curves:
            ad = o.animation_data
            bag = ad.action.layers[0].strips[0].channelbag(ad.action_slot)
            curves[o] = {(c.data_path, c.array_index): c for c in bag.fcurves}
        a = np.array(rows, dtype=np.float32)
        for i in range(a.shape[1] - 1):
            points = curves[o][(path, i)].keyframe_points
            points.add(len(a) - len(points))
            points.foreach_set('co', a[:, (0, i + 1)].ravel())
            points.foreach_set('interpolation', np.ones(len(a), dtype=np.int32))
            curves[o][(path, i)].update()
    KEYS.clear()


def show_between(objects, first, last):
    """Objects exist only while their person is on the set."""
    for o in objects:
        for f, hidden in ((0, first > 0), (first, False), (last + 1, True)):
            o.hide_render = o.hide_viewport = hidden
            o.keyframe_insert('hide_render', frame=f)
            o.keyframe_insert('hide_viewport', frame=f)


# ---------- route and timing ----------
class Path2D:
    """The corners of a route joined smoothly, then through the aircraft door and right into the cabin."""
    CABIN_X, RADIUS, CABIN_END = 10.6, .7, -3.4

    def __init__(self, corners):
        points = [Vector(corners[0])]
        ends = corners + [(self.CABIN_X - self.RADIUS, corners[-1][1])]
        for (xa, ya), (xb, yb) in zip(ends, ends[1:]):
            n = max(2, int((xb - xa) / .02))
            points += [Vector((xa + (xb - xa) * i / n, ya + (yb - ya) * smooth(i / n))) for i in range(1, n + 1)]
        centre = points[-1] - Vector((0, self.RADIUS))
        points += [centre + self.RADIUS * Vector((math.sin(a), math.cos(a))) for a in np.linspace(.03, math.pi / 2, 50)]
        points += [Vector((self.CABIN_X, y)) for y in np.arange(points[-1].y - .02, self.CABIN_END, -.02)]
        self.points = np.array(points)
        self.s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(self.points, axis=0), axis=1))])
        self.length = self.s[-1]

    def pos(self, s):
        return Vector((np.interp(s, self.s, self.points[:, 0]), np.interp(s, self.s, self.points[:, 1]), 0))

    def yaw(self, s, reach=.22):
        d = self.pos(min(s + reach, self.length)) - self.pos(max(s - reach, 0))
        return math.atan2(d.x, -d.y)

    def at_x(self, x):
        return float(np.interp(x, self.points[:, 0], self.s))


class Route:
    """Where a person is at any time, and how much they are stopped, scanning or parking their suitcase."""
    EASE = .6                                                # seconds to slow down or set off

    def __init__(self, spec):
        self.spec, self.path, self.speed = spec, Path2D(spec["path"]), spec["speed"]
        self.stops, t, d = [], spec["start"], 0
        for stop in spec["stops"]:
            s = self.path.at_x(stop["x"])
            brake = t + (s - d - self.speed * self.EASE / 2) / self.speed
            go = brake + self.EASE + stop["seconds"]
            self.stops.append({**stop, "s": s, "brake": brake, "still": brake + self.EASE, "go": go})
            t, d = go + self.EASE / 2, s                     # as if they had set off at full speed half an ease later
        self.end = t + (self.path.length - d) / self.speed
        self.frames = range(math.ceil(spec["start"] * moments.FPS), int(self.end * moments.FPS) + 1)

    def distance(self, t):
        s0, t0 = 0, self.spec["start"]
        for stop in self.stops:
            if t < stop["brake"]:
                break
            if t < stop["go"]:
                x = min(1, (t - stop["brake"]) / self.EASE)
                return stop["s"] - self.speed * self.EASE * (.5 - (x - x ** 3 + x ** 4 / 2))
            x = (t - stop["go"]) / self.EASE
            if x < 1:
                return stop["s"] + self.speed * self.EASE * (x ** 3 - x ** 4 / 2)
            s0, t0 = stop["s"], stop["go"] + self.EASE / 2
        return s0 + self.speed * (t - t0)

    def _during(self, t, rise, fall, wanted=lambda stop: True):
        """0 to 1 while stopped: rise is (delay, seconds) after braking starts, fall the same around setting off."""
        return max([smooth((t - s["brake"] - rise[0]) / rise[1]) * (1 - smooth((t - s["go"] - fall[0]) / fall[1]))
                    for s in self.stops if wanted(s)], default=0)

    def stopped(self, t):
        return self._during(t, (0, self.EASE), (0, self.EASE))

    def scanning(self, t):
        return self._during(t, (.25, .55), (-.35, .6), lambda s: s.get("do") == "scan")

    def parked(self, t):
        return self._during(t, (.15, .75), (0, 1.0), lambda s: s.get("park", True))

    def scan_time(self):
        return next(s["still"] for s in self.stops if s.get("do") == "scan")

    def door_time(self):
        s = self.path.at_x(moments.DOOR_X)
        ts = np.arange(self.spec["start"], self.end, .02)
        return float(ts[np.argmax([self.distance(t) >= s for t in ts])])


# ---------- motion capture ----------
class Clip:
    FADE = 25                                                # pictures over which a standing clip joins its own start

    def __init__(self, name):
        d = dict(np.load(ASSETS / "motion" / f"{name}.npz"))  # dict() reads it once; reading lazily is very slow
        self.names = {n[6:]: i for i, n in enumerate(d['names'])}
        self.q = [[Matrix(r).to_quaternion() for r in frame] for frame in d['R']]
        self.n, travel = len(self.q) - 1, d['M'][-1] - d['M'][0]
        self.stride = float(np.linalg.norm(travel))
        self.loops = self.stride > .1
        self.t = d['T'] - np.linspace(0, 1, self.n + 1)[:, None] * travel
        if not self.loops:
            self.t[:, :2] -= self.t[:, :2].mean(0)

    def _exact(self, f):
        a = min(int(f), self.n - 1)
        k = f - a
        g = {b: self.q[a][self.names[b]].slerp(self.q[a + 1][self.names[b]], k) for b in BODY if b in self.names}
        return g, Vector(self.t[a] * (1 - k) + self.t[a + 1] * k)

    def at(self, f):
        """Bone directions and body offset at a picture number, repeating for ever."""
        if self.loops:
            return self._exact(f % self.n)
        f %= self.n - self.FADE
        g, t = self._exact(f)
        if f < self.FADE:
            k = smooth(f / self.FADE)
            old, told = self._exact(f + self.n - self.FADE)
            g, t = mix(old, g, k), told.lerp(t, k)
        return g, t


def mix(a, b, k):
    out = {}
    for bone, q in a.items():
        r = b[bone].copy()
        if r.dot(q) < 0:
            r.negate()
        out[bone] = q.slerp(r, k)
    return out


_clips = {}


def clip(name):
    if name not in _clips:
        _clips[name] = Clip(name)
    return _clips[name]


def skin(m, folder, prefix, kind):
    m.use_nodes = True
    n, l = m.node_tree.nodes, m.node_tree.links
    n.clear()
    o, p = n.new('ShaderNodeOutputMaterial'), n.new('ShaderNodeBsdfPrincipled')
    l.new(p.outputs[0], o.inputs[0])

    def picture(name, data=False):
        t = n.new('ShaderNodeTexImage')
        t.image = bpy.data.images.load(str(folder / name))
        if data:
            t.image.colorspace_settings.name = 'Non-Color'
        return t

    if kind == 'opacity':                                    # hair and eyelashes
        c = picture(f'{prefix}_opacity_color.png')
        l.new(c.outputs[0], p.inputs['Base Color'])
        l.new(c.outputs[1], p.inputs['Alpha'])
        p.inputs['Roughness'].default_value = .6
        return
    c = picture(f'{prefix}_{kind}_color.jpg')
    l.new(c.outputs[0], p.inputs['Base Color'])
    bumps, nm = picture(f'{prefix}_{kind}_normal.jpg', True), n.new('ShaderNodeNormalMap')
    l.new(bumps.outputs[0], nm.inputs['Color'])
    l.new(nm.outputs[0], p.inputs['Normal'])
    p.inputs['Roughness'].default_value = .5 if kind == 'head' else .82
    if kind == 'head':
        p.inputs['Subsurface Weight'].default_value = .08
        p.inputs['Subsurface Radius'].default_value = (.02, .008, .004)


class Person:
    def __init__(self, look, sex, walk=None, idle=None):
        folder, before = ASSETS / "people" / look, set(bpy.data.objects)
        bpy.ops.wm.fbx_import(filepath=str(folder / f'{look}.fbx'))
        new = [o for o in bpy.data.objects if o not in before]
        self.arm = next(o for o in new if o.type == 'ARMATURE')
        self.mesh = next(o for o in new if o.type == 'MESH')
        self.look, self.walk, self.idle = look, clip(walk) if walk else None, clip(idle or f'{sex}_idle_neutral_01')
        prefix = next(folder.glob('*_body_color.jpg')).name[:-len('_body_color.jpg')]
        for m in self.mesh.data.materials:
            skin(m, folder, prefix, m.name.split('.')[0].rsplit('_', 1)[1])
        for p in self.mesh.data.polygons:
            p.use_smooth = True
        for o in new:
            o.animation_data_clear()
        self._measure()
        self.last, self.feet = {}, {s: {"touch": None, "step": None, "off": Vector((0, 0))} for s in 'LR'}
        if walk:
            self.passing = self._passing_phase()
            self.lift_walk = self._lift(self.walk)
        self.lift_idle = self._lift(self.idle)

    def _measure(self):
        """Bone lengths, resting directions and the points under the shoes."""
        world, bones = self.arm.matrix_world.copy(), self.arm.data.bones
        self.rest_world = world
        self.pre, self.scale = bones[0].name[:6], self.arm.scale.x
        self.q0 = world.to_quaternion()
        self.arm.rotation_mode = 'QUATERNION'
        names = [b.name[len(self.pre):] for b in bones]
        self.order = [b for b in names if b in BODY]
        self.rest = {b: self.q0 @ bones[self.pre + b].matrix_local.to_quaternion() for b in self.order}
        self.head = {b: world @ bones[self.pre + b].head_local for b in self.order}
        self.root = world.translation.copy()
        self.parent, self.offset, self.twist = {}, {}, {}
        for b in self.order:
            up = bones[self.pre + b].parent
            p = self.parent[b] = up.name[len(self.pre):] if up else None
            assert p is None or p in BODY, (self.look, b, p)
            self.twist[b] = self.rest[p].inverted() @ self.rest[b] if p else self.rest[b]
            self.offset[b] = self.rest[p].inverted() @ (self.head[b] - self.head[p]) if p else self.head[b] - self.root
            self.arm.pose.bones[self.pre + b].rotation_mode = 'QUATERNION'
        self.palm = {}                                       # +1 where a hand's Y points out of the palm
        for s in 'LR':
            along = self.rest[f'{s} Hand'] @ Vector((1, 0, 0))
            thumb = self.head[f'{s} Finger1'] - self.head[f'{s} Finger4']
            palm = thumb.cross(along) if s == 'R' else along.cross(thumb)
            self.palm[s] = 1 if palm.dot(self.rest[f'{s} Hand'] @ Vector((0, 1, 0))) > 0 else -1
        self.soles = {}
        groups = {g.index: g.name[len(self.pre):] for g in self.mesh.vertex_groups}
        self.vertices = [(self.mesh.matrix_world @ v.co, groups[max(v.groups, key=lambda g: g.weight).group])
                         for v in self.mesh.data.vertices if v.groups]
        for s in 'LR':
            low = [(b, self.rest[b].inverted() @ (co - self.head[b])) for co, b in self.vertices
                   if b in (f'{s} Foot', f'{s} Toe0') and co.z < .025]
            assert low, (self.look, 'no shoe soles found')
            self.soles[s] = low[::max(1, len(low) // 40)]

    # ----- skeleton maths -----
    def _place(self, q, root):
        """Where every joint is, given world directions."""
        P = {}
        for b in self.order:
            p = self.parent[b]
            P[b] = P[p] + q[p] @ self.offset[b] if p else root + self.offset[b]
        return P

    def _sole(self, s, q, P):
        """Points under a shoe."""
        return [P[b] + q[b] @ v for b, v in self.soles[s]]

    def _low(self, s, q, P):
        return min(v.z for v in self._sole(s, q, P))

    def _still(self, clip_, f):
        g, off = clip_.at(f)
        P = self._place(g, off)
        return g, P

    def _lift(self, clip_):
        """How far to raise a clip so that this body's lower shoe just touches the floor."""
        lows = []
        for f in np.linspace(0, clip_.n, 24, endpoint=False):
            g, P = self._still(clip_, f)
            lows.append(min(self._low('L', g, P), self._low('R', g, P)))
        return -float(np.median(lows))

    def _passing_phase(self):
        """The point in the walk where one foot stands under the body and the other swings past it."""
        def spread(f):
            g, P = self._still(self.walk, f)
            return abs(P['L Foot'].y - P['R Foot'].y)
        return min(np.arange(0, self.walk.n, .5), key=spread)

    def _bend(self, q, P, upper, lower, end, target):
        """Turn a leg so its end joint reaches the target, keeping the way the knee points."""
        a, b, c = P[upper], P[lower], P[end]
        la, lb = (b - a).length, (c - b).length
        reach = target - a
        dist = max(abs(la - lb) + .01, min(reach.length, la + lb - .003))
        along = reach.normalized()
        out = (b - a) - along * (b - a).dot(along)
        x = (la * la + dist * dist - lb * lb) / (2 * dist)
        knee = a + along * x + out.normalized() * math.sqrt(max(0, la * la - x * x))
        r = (b - a).rotation_difference(knee - a)
        q[upper], q[lower] = r @ q[upper], r @ q[lower]
        q[lower] = (r @ (c - b)).rotation_difference(a + along * dist - knee) @ q[lower]

    def _plant(self, q, P, k, frame_time):
        """Keep standing shoes still and on the floor. While stopped, take small steps back under the body.

        Returns how far the hips must drop for both legs to reach."""
        ankles, drop = {}, 0
        for s in 'LR':
            foot, other = self.feet[s], self.feet['R' if s == 'L' else 'L']
            sole, lift = self._sole(s, q, P), 0
            point = min(range(len(sole)), key=lambda i: sole[i].z)
            low = sole[point].z
            slip = Vector((0, 0))                            # how far the walk itself moved the touching point
            if foot["touch"] is not None:
                slip = sole[foot["touch"][0]].xy - foot["touch"][1]
            standing = k > .5 or (low < .014 and slip.length < .5 * frame_time)      # a skimming toe is not standing
            if foot["step"] is not None:
                foot["step"] += frame_time / .42
                x = min(1, foot["step"])
                foot["off"] = foot["from"] * (1 - smooth(x))
                lift = .045 * math.sin(math.pi * x)
                if x >= 1:
                    foot["step"] = None
            elif standing:                                   # the point on the floor stays where it was
                foot["off"] = foot["off"] - slip
                if k > .6 and foot["off"].length > .05 and other["step"] is None and foot["off"].length >= other["off"].length:
                    foot["step"], foot["from"] = 0, foot["off"]
            else:
                foot["off"] = foot["off"] * .55
            foot["touch"] = (point, sole[point].xy)
            ankle = P[f'{s} Foot'].copy()
            ankle.xy += foot["off"]
            ankle.z += lift - low if standing else max(0, .015 * min(1, slip.length / .06) - low)
            ankles[s] = ankle
            if standing:
                hip, leg = P[f'{s} Thigh'], self.offset[f'{s} Calf'].length + self.offset[f'{s} Foot'].length - .004
                level = math.sqrt(max(0, leg ** 2 - (ankle - hip).xy.length_squared))
                drop = max(drop, hip.z - ankle.z - level)
        drop = min(drop, .07)
        for b in P:
            P[b].z -= drop
        for s, ankle in ankles.items():
            self._bend(q, P, f'{s} Thigh', f'{s} Calf', f'{s} Foot', ankle)
        return drop

    def reach(self, q, P, s, wrist, along, palm, elbow, w, curl):
        """Bring a hand to a place: fingers pointing along, palm facing palm, elbow pushed towards elbow."""
        upper, lower, hand = f'{s} UpperArm', f'{s} Forearm', f'{s} Hand'
        fingers = {b: q[hand].inverted() @ q[b] for b in self.order if b.startswith(f'{s} Finger')}
        a, la, lb = P[upper], self.offset[lower].length, self.offset[hand].length
        dist = max(.12, min((wrist - a).length, la + lb - .004))
        line = (wrist - a).normalized()
        out = (elbow - line * elbow.dot(line)).normalized()
        x = (la * la + dist * dist - lb * lb) / (2 * dist)
        bend = a + line * x + out * math.sqrt(max(0, la * la - x * x))
        end = a + line * dist

        def frame(X, Y):
            X = X.normalized()
            Y = (Y - X * Y.dot(X)).normalized()
            return Matrix((X, Y, X.cross(Y))).transposed().to_quaternion()

        fold = -1 if (self.twist[lower] @ Vector((1, 0, 0))).y < 0 else 1      # the way this rig's elbow folds
        q_up = frame(bend - a, fold * -out)
        q_low = frame(end - bend, fold * -out)
        q_hand = frame(along, self.palm[s] * palm)
        rel = (q_low @ self.twist[hand]).inverted() @ q_hand
        roll = 2 * math.atan2(rel.x, rel.w)
        roll = (roll + math.pi) % (2 * math.pi) - math.pi
        q_low = q_low @ Quaternion((1, 0, 0), roll * .5)
        for b, new in ((upper, q_up), (lower, q_low), (hand, q_hand)):
            if new.dot(q[b]) < 0:
                new.negate()
            q[b] = q[b].slerp(new, w)
        for b, r in fingers.items():
            q[b] = q[hand] @ r
        self.close(q, s, curl, w)

    def close(self, q, s, curl, w=1):
        """Bend the fingers of a hand; curl holds one angle per joint."""
        for f in range(1, 5):
            for j, angle in zip(('', '1', '2'), curl):
                b = f'{s} Finger{f}{j}'
                closed = q[self.parent[b]] @ self.twist[b] @ Quaternion((0, 0, 1), self.palm[s] * angle)
                if closed.dot(q[b]) < 0:
                    closed.negate()
                q[b] = q[b].slerp(closed, w)

    def pose(self, frame, pos, yaw, g, offset, lift, stopped=1, hands=(), look=0, phone=False):
        """Write one picture. Returns world directions and joint places, for the things the person carries."""
        Y = turn(yaw)
        if look:                                             # glance down at the scanner, ahead on the left
            glance = Quaternion((0, 0, 1), .45) @ Quaternion((1, 0, 0), .38)
            for b, share in (('Neck', .4), ('Head', 1)):
                g[b] = Quaternion().slerp(glance, share * look) @ g[b]
        q = {b: Y @ g[b] if b in g else None for b in self.order}
        for b in self.order:
            if q[b] is None:
                q[b] = q[self.parent[b]] @ self.twist[b]
        root = Vector(pos) + Y @ offset + UP * lift
        P = self._place(q, root)
        root.z -= self._plant(q, P, stopped, 1 / moments.FPS)
        if phone:
            self.close(q, 'L', (.35, .5, .3))
        for hand in hands:
            self.reach(q, P, **hand)
        P = self._place(q, root)
        self.arm.location, self.arm.rotation_quaternion = root, self.q0
        key(self.arm, 'location', frame, root)
        key(self.arm, 'rotation_quaternion', frame, self.q0)
        for b in self.order:
            p = self.parent[b]
            r = ((q[p] if p else self.q0) @ (self.twist[b] if p else self.q0.inverted() @ self.rest[b])).inverted() @ q[b]
            if b in self.last and r.dot(self.last[b]) < 0:
                r.negate()
            self.last[b] = r
            key(self.arm, f'pose.bones["{self.pre}{b}"].rotation_quaternion', frame, r)
        return q, P

    def stride_pose(self, route, t, seed):
        """The walk or the standing pose, or the change between them, at time t."""
        d, k = route.distance(t), route.stopped(t)
        since = [s for s in route.stops if t >= s["go"] - .3]
        base = since[-1]["s"] if since else route.stops[0]["s"]
        g, off = self.walk.at(self.passing + (d - base) / self.walk.stride * self.walk.n)
        gi, oi = self.idle.at(t * 30 + seed)
        return d, k, mix(g, gi, k), off.lerp(oi, k), self.lift_walk * (1 - k) + self.lift_idle * k
