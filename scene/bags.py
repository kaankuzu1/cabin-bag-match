"""Suitcases and backpacks: their shapes, and where they are in every picture."""
import math

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector, noise
from mathutils.bvhtree import BVHTree

from airport import box, cyl, link, material
from people import UP, key, smooth, turn

GRIP = 1.00                                      # height of the handle above the floor when upright
TUBES = -.08                                     # the handle and the front wheels sit on this side of the middle
WHEEL = .028


def make_materials():
    material('case_black', (.018, .019, .022), .32, bump=.15, scale=400, coat=.2)
    material('case_blue', (.03, .13, .34), .3, bump=.15, scale=400, coat=.3)
    material('case_green', (.03, .2, .085), .3, bump=.15, scale=400, coat=.3)
    material('case_silver', (.5, .52, .54), .3, metal=.75, bump=.1, scale=400)
    material('soft_black', (.02, .021, .024), .85, bump=.6, scale=700, noise=.2)
    material('pack_red', (.34, .028, .025), .88, bump=.6, scale=650, noise=.14)
    material('pack_navy', (.022, .045, .13), .88, bump=.6, scale=650, noise=.16)
    material('strap', (.03, .03, .032), .8, bump=.5, scale=600)
    material('zip', (.09, .09, .095), .45, metal=.5)
    material('trim_red', (.17, .014, .014), .85, bump=.5, scale=650)
    material('trim_navy', (.011, .02, .055), .85, bump=.5, scale=650)
    material('tag', (.75, .3, .03), .5)


def one_mesh(parts, name):
    """Join the parts into one object standing at the origin."""
    with bpy.context.temp_override(selected_editable_objects=parts, selected_objects=parts, active_object=parts[0], object=parts[0]):
        bpy.ops.object.convert(target='MESH')
        bpy.ops.object.join()
    o = parts[0]
    o.data.transform(o.matrix_basis)
    o.matrix_basis = Matrix()
    o.name = name
    return o


def loop(w, h, corner, y):
    """Closed line round a case: half width, half height, corner radius, distance from the middle."""
    points = []
    for n, (qx, qz) in enumerate(((1, 1), (-1, 1), (-1, -1), (1, -1))):
        for a in np.linspace(n * math.pi / 2, (n + 1) * math.pi / 2, 7):
            points.append((qx * (w - corner) + corner * math.cos(a), y, .33 + qz * (h - corner) + corner * math.sin(a)))
    return points + points[:1]


def tube(points, radius, m, flat=0):
    c = bpy.data.curves.new('tube', 'CURVE')
    c.dimensions, c.bevel_depth, c.extrude, c.bevel_resolution = '3D', radius, flat, 2
    sp = c.splines.new('POLY')
    sp.points.add(len(points) - 1)
    for p, q in zip(sp.points, points):
        p.co = (*q, 1)
    return link(bpy.data.objects.new('tube', c), m)


def suitcase(name, color, style, tag=False):
    m = 'soft_black' if style == 'soft' else f'case_{color}'
    parts = [box((.37, .23, .54), (0, 0, .33), m, .05 if style == 'soft' else .045, seg=5)]
    if style == 'ribbed':
        parts += [box((.022, .242, .46), (-.135 + i * .045, 0, .33), m, .009) for i in range(7)]
        parts.append(tube(loop(.186, .271, .045, 0), .003, 'dark', .005))
    else:                                                    # fabric case with two front pockets and piping
        parts += [box((.31, .05, .27), (0, .115, .235), m, .022, seg=4), box((.31, .035, .16), (0, .112, .485), m, .016, seg=4)]
        parts += [box((.29, .006, .008), (0, .141, .345), 'zip', .002), box((.29, .006, .008), (0, .13, .55), 'zip', .002)]
        parts += [tube(loop(.180, .265, .045, y), .0045, 'dark') for y in (-.088, .088)]
    parts += [cyl(.008, GRIP - .57, (x, TUBES, (GRIP + .57) / 2), 'steel') for x in (-.1, .1)]
    parts += [box((.235, .03, .035), (0, TUBES, GRIP), 'dark', .012), box((.14, .02, .025), (0, 0, .615), 'dark', .01)]
    for x in (-.14, .14):
        for y in (-.08, .08):
            parts.append(cyl(WHEEL, .022, (x, y, .03), 'rubber', rot=(0, math.pi / 2, 0)))
            parts.append(box((.035, .035, .04), (x, y, .05), 'dark', .008))
    if tag:
        parts.append(box((.05, .008, .085), (.03, .03, .565), 'tag', .003, rot=(.5, 0, .3)))
    o = one_mesh(parts, name)
    o.rotation_mode = 'QUATERNION'
    return o


class Pull:
    """How one person moves one suitcase: tilted behind a hand while walking, upright beside them while standing."""

    def __init__(self, person, hand):
        self.side = 1 if hand == 'L' else -1
        # The grip hangs as low as the arm allows, so tall people tilt the case more.
        arm = (person.offset[f'{hand} Forearm'].length + person.offset[f'{hand} Hand'].length) * .955
        shoulder = person.head[f'{hand} UpperArm'].z - .02
        self.back, self.out = .19, .30
        level = math.sqrt(arm ** 2 - self.back ** 2 - (self.out - .2) ** 2)
        height = min(shoulder - level - .075, GRIP - .06)
        self.tilt = math.acos((height - WHEEL) / (GRIP - .03))
        # Upright, the case stands far enough back that the arm resting on it is only a little bent.
        spare = arm ** 2 - (shoulder - GRIP - .07) ** 2 - (self.out - .11) ** 2
        self.stand = min(.25, math.sqrt(max(.01, spare)) - .06)

    def at(self, route, t):
        """Position and direction of the case, and the place of its grip."""
        d, u = route.distance(t), route.parked(t)
        Y, path = turn(route.path.yaw(d)), route.path
        grip = path.pos(d) + Y @ Vector((self.side * (self.out + .09 * u), self.back * (1 - u) + self.stand * u, 0))
        tilt = self.tilt * (1 - u)
        r = turn(path.yaw(max(0, d - .35 * (1 - u)))) @ Quaternion((1, 0, 0), tilt)
        grip.z = WHEEL + (GRIP - .03) * math.cos(tilt)
        place = grip - r @ Vector((0, TUBES, GRIP))
        return place, r, u


def grip_of(place, r):
    return place + r @ Vector((0, TUBES, GRIP))


def hold(hand, place, r, yaw, u, w):
    """The arm that goes with a suitcase: hooked under the bar when pulling, resting on it when upright."""
    Y = turn(yaw)
    lean = Quaternion((1, 0, 0), -1.25 * u)                  # from hanging down to lying on the handle
    along, palm = Y @ lean @ Vector((0, .33, -.944)), Y @ lean @ Vector((0, .944, .33))
    side = 1 if hand == 'L' else -1
    wrist = grip_of(place, r) - along * .088 - palm * .026
    elbow = Y @ Vector((side * (.45 + .65 * u), 1 - .75 * u, -.1 - .3 * u))      # out to the side when standing
    return dict(s=hand, wrist=wrist, along=along, palm=palm, elbow=elbow, w=w, curl=(1.0, 1.35, .7))


# ---------- backpack ----------
W, D, H = .152, .175, .47                        # half width, depth and height of the main compartment


def dome(t, low, high):
    """1 along the middle of a bag, rounding off to 0 at t = -1 and 1."""
    p = high if t > 0 else low
    return max(0, 1 - abs(t) ** p) ** (1 / p)


def shell(a, t, size=(W, D, H), power=3.0, crease=1.0):
    """Point on a soft bag: a goes round it (0 = left, pi/2 = away from the back), t from -1 (bottom) to 1 (top)."""
    w, d, h = size
    r = dome(t, 5, 3.0)
    up = (t + 1) / 2
    slack = 1 + .05 * math.sin(math.pi * up) - .10 * up      # fuller low down, narrower at the top
    c, s = math.cos(a), math.sin(a)
    x = w * r * slack * math.copysign(abs(c) ** (2 / power), c)
    y = d * r * (1 - .34 * smooth(up) + .05 * math.sin(3.3 * up)) * math.copysign(abs(s) ** (2 / power), s)
    if s < 0:
        y *= .16                                             # nearly flat against the wearer
    p = Vector((x, y, h * t / 2))
    q = Vector((x * 7, y * 7, t * 3.4 + abs(x) * 9))         # folds hang down and gather towards the corners
    fold = noise.noise(q) * .010 + noise.noise(q * 2.3 + Vector((9, 2, 4))) * .005
    sag = .005 * math.sin(t * 13 + 3 * noise.noise(q * .7)) * max(0, -t + .15)
    out = Vector((c, s, 0))
    return p + out * ((fold + sag) * r * crease if s > -.2 else 0)


def surface(name, m, point, na, nt, closed):
    """A smooth sheet through point(i / na, j / nt)."""
    v = [point(i / na, j / nt) for j in range(nt + 1) for i in range(na if closed else na + 1)]
    n = na if closed else na + 1
    f = [(j * n + i, j * n + (i + 1) % n, (j + 1) * n + (i + 1) % n, (j + 1) * n + i) for j in range(nt) for i in range(na)]
    me = bpy.data.meshes.new(name)
    me.from_pydata(v, [], f)
    for p in me.polygons:
        p.use_smooth = True
    return link(bpy.data.objects.new(name, me), m)


def pack_body(color):
    """The bag itself around the origin: the wearer's back is at y = 0 and the bag sticks out to +y."""
    main, trim = f'pack_{color}', f'trim_{color}'
    around = 2 * math.pi
    parts = [surface('main', main, lambda a, t: shell(a * around, t * 2 - 1), 96, 72, True)]

    # front pocket, sitting on the lower half of the main compartment
    size, drop = (.122, .062, .25), Vector((0, .150, -.085))

    def pocket(a, t):
        return shell(a, t, size, 3.6, .7) + drop
    parts.append(surface('pocket', main, lambda a, t: pocket(a * around, t * 2 - 1), 64, 40, True))
    small = Vector((0, .117, .125))
    parts.append(surface('pouch', main, lambda a, t: shell(a * around, t * 2 - 1, (.098, .035, .11), 3.6, .5) + small, 48, 24, True))

    # side panels in a darker cloth, with stretch pockets low down
    def patch(a0, a1, t0, t1, out):
        def point(i, j):
            a, t = a0 + (a1 - a0) * i, t0 + (t1 - t0) * j
            edge = min(1, 6 * min(i, 1 - i, j, 1 - j))
            return shell(a, t) + Vector((math.cos(a), math.sin(a), 0)) * out * (.25 + .75 * smooth(edge))
        return point
    for a0, a1 in ((.02, .62), (math.pi - .62, math.pi - .02)):
        parts.append(surface('side', trim, patch(a0, a1, -.86, .62, .0025), 16, 40, False))
        parts.append(surface('net', 'strap', patch(a0, a1 + (0 if a0 > 1 else .06), -.88, -.28, .011), 16, 20, False))
    parts.append(surface('base', 'strap', patch(.02, math.pi - .02, -.985, -.8, .003), 64, 8, False))

    # seams and zips follow the same surface
    def arch(a, low, top):
        up = [(a, t) for t in np.linspace(low, top, 26)]
        over = [(x, top) for x in np.linspace(a, math.pi - a, 30)][1:]
        return up + over + [(math.pi - x, t) for x, t in reversed(up)][1:]

    def on(f, line, out=.003):
        return [f(a, t) + Vector((math.cos(a), math.sin(a), 0)) * out for a, t in line]
    parts.append(tube(on(shell, arch(.98, -.9, .90)), .0032, trim))
    parts.append(tube(on(shell, arch(.70, -.30, .955)), .0042, 'zip'))
    parts.append(tube(on(pocket, arch(.95, -.9, .72)), .0028, trim))
    parts.append(tube(on(pocket, arch(.45, -.1, .86)), .0038, 'zip'))
    parts.append(tube([p + small for p in on(lambda a, t: shell(a, t, (.098, .035, .11), 3.6, .5), arch(.6, .35, .7))], .0032, 'zip'))
    for p in (pocket(1.1, .84), shell(1.25, .93)):
        parts.append(tube([p + Vector((0, .006, 0)), p + Vector((.004, .014, -.035))], .003, 'strap'))
    # carrying loop
    parts.append(tube([(math.cos(a) * .045, .03, H / 2 - .012 + math.sin(a) * .045) for a in np.linspace(0, math.pi, 14)], .006, 'strap', .006))
    return parts


def strap(points, normals, width=.056, thick=.011):
    """A padded band along points, lying flat on the body."""
    v, f, n = [], [], len(points)
    for i, (p, up) in enumerate(zip(points, normals)):
        along = (points[min(i + 1, n - 1)] - points[max(i - 1, 0)]).normalized()
        across = along.cross(up).normalized()
        w = width * (.5 if .12 < i / n < .72 else .32)
        v += [p - across * w, p - across * w * .8 + up * thick, p + across * w * .8 + up * thick, p + across * w]
    for i in range(n - 1):
        for j in range(4):
            f.append((i * 4 + j, i * 4 + (j + 1) % 4, i * 4 + 4 + (j + 1) % 4, i * 4 + 4 + j))
    me = bpy.data.meshes.new('strap')
    me.from_pydata(v, [], f)
    for p in me.polygons:
        p.use_smooth = True
    return link(bpy.data.objects.new('strap', me), 'strap')


def backpack(name, color, person):
    """Fitted to a person in their resting pose, then carried by the same bones as their clothes.

    Returns the bag, and the shoulder straps, which are left out of the bag's box in the answer sheet.
    """
    mesh = person.mesh
    body = BVHTree.FromPolygons([mesh.matrix_world @ v.co for v in mesh.data.vertices], [p.vertices for p in mesh.data.polygons])
    chest, shoulder = person.head['Spine2'], person.head['L UpperArm'].z

    def touch(start, aim):
        hit = body.ray_cast(start, (aim - start).normalized())
        assert hit[0], (name, 'the strap misses the body')
        return hit[0], hit[1] if hit[1].dot(start - hit[0]) > 0 else -hit[1]

    middle = shoulder - .165
    backs = [touch(Vector((x, 1, middle + z)), Vector((x, 0, middle + z)))[0].y for x in (-.07, 0, .07) for z in (-.12, 0, .12)]
    at = Vector((0, max(backs) + .004, middle))
    lean = Quaternion((1, 0, 0), -.05)
    bag = one_mesh(pack_body(color), name)
    bag.data.transform(Matrix.Translation(at) @ lean.to_matrix().to_4x4())

    straps = []
    for s in (-1, 1):
        points, normals = [], []

        def lay(x, a, z=None):
            """Over the shoulder in an upright plane, or round the side at a height z."""
            if z is None:
                aim = Vector((x, chest.y, shoulder - .10))
                hit = touch(aim + Vector((0, math.cos(a), math.sin(a))) * .8, aim)
            else:
                aim = Vector((x * .45, chest.y, z))
                hit = touch(aim + Vector((s * math.sin(a), -math.cos(a), 0)) * .8, aim)
            points.append(hit[0] + hit[1] * .004)
            normals.append(hit[1])

        top = at + lean @ Vector((s * .075, .02, H / 2 - .05))
        points.append(top)
        normals.append(Vector((0, .3, 1)).normalized())
        for i in range(15):                                  # from behind the shoulder, over it, down the chest
            k = i / 14
            lay(s * (.082 + .040 * k), .75 + 2.5 * k)
        front = points[-1].z
        for i in range(1, 8):                                # under the arm and back to the bag
            k = i / 7
            lay(s * .12, .75 + 1.35 * k, front - .02 - .13 * smooth(k))
        points.append(at + lean @ Vector((s * .135, .03, -H / 2 + .07)))
        normals.append(Vector((s, 0, 0)))
        for _ in range(3):                                   # relax bumps picked up from the clothes
            points = [points[0]] + [(a + b * 2 + c) / 4 for a, b, c in zip(points, points[1:], points[2:])] + [points[-1]]
            normals = [normals[0]] + [(a + b + c).normalized() for a, b, c in zip(normals, normals[1:], normals[2:])] + [normals[-1]]
        points = [p + n * .003 for p, n in zip(points, normals)]
        straps.append(strap(points, normals))
    harness = one_mesh(straps, f'{name} straps')

    # The bag is rigid on the upper back. Each strap point moves with the nearest bit of clothing.
    groups = [g.name for g in mesh.vertex_groups]
    for o in (bag, harness):
        made = {}
        for v in o.data.vertices:
            if o is bag:
                shares = {person.pre + 'Spine2': 1}
            else:
                face = mesh.data.polygons[body.find_nearest(v.co)[2]]
                near = min(face.vertices, key=lambda i: (mesh.matrix_world @ mesh.data.vertices[i].co - v.co).length)
                shares = {groups[g.group]: g.weight for g in mesh.data.vertices[near].groups}
                shares = {b: w for b, w in shares.items() if 'Arm' not in b} or {person.pre + 'Spine2': 1}
            for bone, weight in shares.items():
                if bone not in made:
                    made[bone] = o.vertex_groups.new(name=bone)
                made[bone].add([v.index], weight, 'REPLACE')
        o.parent, o.matrix_parent_inverse = person.arm, person.rest_world.inverted()
        o.modifiers.new('carry', 'ARMATURE').object = person.arm
    return bag, harness


# ---------- phone ----------
def phone():
    o = box((.075, .15, .009), (0, 0, 0), 'dark', .008)
    o.rotation_mode = 'QUATERNION'
    return o


def carry_phone(o, person, q, P, frame):
    """In the left hand, against the palm."""
    hand, p = q['L Hand'], person.palm['L']
    x, y = hand @ Vector((1, 0, 0)), hand @ Vector((0, p, 0))
    r = Matrix((y.cross(x), x, y.cross(x).cross(x))).transposed().to_quaternion()
    key(o, 'location', frame, P['L Hand'] + x * .115 + y * .03)
    key(o, 'rotation_quaternion', frame, r)


def reach_scanner(shoulder, w):
    """The left hand holds the phone over the reader."""
    target = Vector((.60, .53, 1.13))
    along = target - shoulder
    along.z *= .35
    along.normalize()
    wrist = target - along * .115 + UP * .03
    return dict(s='L', wrist=wrist, along=along, palm=Vector((0, 0, -1)), elbow=Vector((-.3, .5, -1)), w=w, curl=(.35, .5, .3))
