"""The set: gate hall, jet bridge, aircraft door, light and cameras. Also the small shape helpers bags use."""
import math

import bmesh
import bpy
import numpy as np
from mathutils import Vector

import moments

MATERIALS = {}


def material(name, color, rough=.6, metal=0, bump=0, scale=200, noise=0, emit=0, coat=0):
    m = MATERIALS[name] = bpy.data.materials.new(name)
    m.use_nodes = True
    n, l = m.node_tree.nodes, m.node_tree.links
    p = next(x for x in n if x.type == 'BSDF_PRINCIPLED')
    c = (*color, 1)
    p.inputs['Base Color'].default_value = c
    p.inputs['Roughness'].default_value = rough
    p.inputs['Metallic'].default_value = metal
    p.inputs['Coat Weight'].default_value = coat
    if emit:
        p.inputs['Emission Color'].default_value = c
        p.inputs['Emission Strength'].default_value = emit
    if bump or noise:
        tc = n.new('ShaderNodeTexCoord')
        t = n.new('ShaderNodeTexNoise')
        t.inputs['Scale'].default_value = scale
        t.inputs['Detail'].default_value = 5
        l.new(tc.outputs['Object'], t.inputs['Vector'])
        if bump:
            b = n.new('ShaderNodeBump')
            b.inputs['Strength'].default_value = bump
            b.inputs['Distance'].default_value = .004
            l.new(t.outputs[0], b.inputs['Height'])
            l.new(b.outputs[0], p.inputs['Normal'])
        if noise:
            r = n.new('ShaderNodeMapRange')
            r.inputs['To Min'].default_value, r.inputs['To Max'].default_value = 1 - noise, 1 + noise
            h = n.new('ShaderNodeHueSaturation')
            h.inputs['Color'].default_value = c
            l.new(t.outputs[0], r.inputs['Value'])
            l.new(r.outputs[0], h.inputs['Value'])
            l.new(h.outputs[0], p.inputs['Base Color'])
    return m


def make_materials():
    material('floor', (.33, .34, .35), .22, bump=.05, scale=60, noise=.25)
    material('carpet', (.045, .06, .09), .95, bump=.8, scale=700, noise=.35)
    material('wall', (.62, .64, .65), .7, bump=.08, scale=300)
    material('panel', (.42, .45, .48), .5, noise=.05, scale=3)
    material('white', (.8, .81, .82), .35)
    material('ceil', (.7, .7, .7), .9)
    material('dark', (.03, .035, .04), .45)
    material('rubber', (.015, .015, .017), .8, bump=.3, scale=80)
    material('steel', (.55, .56, .58), .3, 1)
    material('blue', (.02, .09, .25), .4)
    material('wood', (.28, .17, .09), .45, noise=.3, scale=8)
    material('lamp', (1, .97, .92), emit=5)
    material('warm', (1, .88, .72), emit=4)
    material('screen', (.25, .5, .9), emit=1.2)
    material('board', (.01, .018, .04), .25)
    material('amber', (1, .62, .12), emit=2.2)
    material('green_light', (.1, .9, .3), emit=2)
    material('tarmac', (.2, .21, .22), .9, noise=.2, scale=2)
    material('seat', (.05, .055, .065), .5, bump=.2, scale=150)


def link(o, m=None, parent=None):
    if o.name not in bpy.context.scene.collection.objects:
        bpy.context.scene.collection.objects.link(o)
    if m:
        o.data.materials.clear()
        o.data.materials.append(MATERIALS[m])
    if parent:
        o.parent = parent
    return o


def box(size, loc, m, bevel=.01, parent=None, seg=3, rot=None):
    x, y, z = [s / 2 for s in size]
    me = bpy.data.meshes.new('b')
    v = [(i * x, j * y, k * z) for i in (-1, 1) for j in (-1, 1) for k in (-1, 1)]
    me.from_pydata(v, [], [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)])
    o = link(bpy.data.objects.new('b', me), m, parent)
    o.location = loc
    if rot:
        o.rotation_euler = rot
    if bevel:
        b = o.modifiers.new('b', 'BEVEL')
        b.width, b.segments = min(bevel, min(size) * .49), seg
        for p in me.polygons:
            p.use_smooth = True
        o.modifiers.new('w', 'WEIGHTED_NORMAL').keep_sharp = False
    return o


def cyl(r, h, loc, m, parent=None, rot=None, n=24):
    me = bpy.data.meshes.new('c')
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=n, radius1=r, radius2=r, depth=h)
    bm.to_mesh(me)
    bm.free()
    o = link(bpy.data.objects.new('c', me), m, parent)
    o.location = loc
    if rot:
        o.rotation_euler = rot
    for p in me.polygons:
        p.use_smooth = len(p.vertices) == 4
    return o


def text(s, size, loc, rot, m, align='CENTER'):
    c = bpy.data.curves.new('t', 'FONT')
    c.body, c.size, c.extrude = s, size, .004
    c.align_x, c.align_y = align, 'CENTER'
    o = link(bpy.data.objects.new('t', c), m)
    o.location, o.rotation_euler = loc, rot
    return o


def area(loc, rot, size, power, color=(1, .96, .9)):
    d = bpy.data.lights.new('a', 'AREA')
    d.shape, d.energy, d.color = 'RECTANGLE', power, color
    d.size, d.size_y = size
    o = link(bpy.data.objects.new('a', d))
    o.location, o.rotation_euler = loc, rot


def ring(outer, inner, r, depth, loc, m):
    """A flat frame with rounded corners: outer and inner are (width, height, corner radius, centre height)."""
    c = bpy.data.curves.new('r', 'CURVE')
    c.dimensions, c.fill_mode, c.extrude = '2D', 'BOTH', depth
    for w, h, rad, cy in (outer, inner):
        pts = []
        for qx, qy, a0 in ((1, 1, 0), (-1, 1, 90), (-1, -1, 180), (1, -1, 270)):
            for k in range(9):
                a = math.radians(a0 + k * 90 / 8)
                pts.append((qx * (w / 2 - rad) + rad * math.cos(a), cy + qy * (h / 2 - rad) + rad * math.sin(a)))
        sp = c.splines.new('POLY')
        sp.points.add(len(pts) - 1)
        sp.use_cyclic_u = True
        for p, q in zip(sp.points, pts):
            p.co = (*q, 0, 1)
    o = link(bpy.data.objects.new('r', c), m)
    o.location, o.rotation_euler = loc, (math.pi / 2, 0, -math.pi / 2)


def gate_hall():
    box((11, 11, .1), (-2, 0, -.05), 'floor', 0)
    for i in range(-7, 4):                                   # floor joints
        box((.008, 11, .002), (i, 0, .001), 'panel', 0)
    box((11, 11, .1), (-2, 0, 3.65), 'ceil', 0)
    for x in (-5.5, -3, -.5, 2):
        for y in (-3, 0, 3):
            box((1.6, .28, .03), (x, y, 3.59), 'lamp', 0)
            area((x, y, 3.55), (0, 0, 0), (1.6, .3), moments.LIGHT["hall_lamps"])
    # window wall behind the counter, with the terminal across the apron
    for x in np.arange(-7.4, 3.6, 1.8):
        box((.09, .16, 3.6), (x, 5, 1.8), 'steel', .01)
    for z in (.35, 2.0, 3.45):
        box((11, .12, .08), (-2, 5, z), 'steel', .01)
    box((11, .2, .35), (-2, 5, .17), 'wall', .01)
    box((90, 60, .1), (-2, 36, -3.6), 'tarmac', 0)
    box((40, 6, 7), (-6, 52, 0), 'wall', 0)
    box((40, .2, 1.2), (-6, 48.9, 1.2), 'dark', 0)
    parked_jet(-17, 30, -.55)
    # end wall with the jet bridge entrance
    for s in (-1, 1):
        box((.2, 4.05, 3.6), (3.4, s * 3.05, 1.8), 'wall', .01)
        box((.3, .09, 2.4), (3.4, s * 1.05, 1.2), 'steel', .01)
    box((.2, 2.1, 1.25), (3.4, 0, 2.98), 'wall', .01)
    box((.3, 2.2, .09), (3.4, 0, 2.4), 'steel', .01)
    side = (math.pi / 2, 0, -math.pi / 2)
    box((.08, 1.5, .44), (3.26, 2.15, 2.05), 'blue', .02)
    text(f'Gate {moments.GATE}', .25, (3.21, 2.15, 2.05), side, 'lamp')
    # waiting seats by the window
    for gx in (-6.1, -3.7):
        box((2.1, .06, .05), (gx + .8, 3.9, .38), 'steel', .01)
        for i in range(4):
            x = gx + i * .54
            box((.48, .46, .07), (x, 3.85, .45), 'seat', .03)
            box((.48, .07, .5), (x, 4.1, .72), 'seat', .03, rot=(-.18, 0, 0))
    # counter, monitor, scanner
    front = (math.pi / 2, 0, 0)
    box((1.5, .55, 1.02), (.1, 1.15, .51), 'white', .03)
    box((1.62, .66, .05), (.1, 1.15, 1.05), 'wood', .015)
    box((1.3, .02, .55), (.1, .868, .55), 'blue', .01)
    text(moments.GATE, .3, (.1, .85, .55), front, 'lamp')
    box((.44, .03, .28), (-.42, 1.25, 1.31), 'dark', .01, rot=(0, 0, .3))
    cyl(.02, .14, (-.42, 1.27, 1.14), 'steel')
    box((.2, .24, .95), (.62, .66, .475), 'steel', .02)
    box((.2, .22, .1), (.62, .64, 1.0), 'dark', .03, rot=(.35, 0, 0))
    box((.12, .1, .01), (.62, .62, 1.058), 'green_light', 0, rot=(.35, 0, 0))
    # flight board on a stand by the window
    box((1.25, .07, .72), (1.75, 3.3, 1.72), 'board', .02)
    for x in (1.45, 2.05):
        cyl(.022, 1.4, (x, 3.33, .7), 'steel')
    box((.9, .4, .03), (1.75, 3.33, .015), 'dark', .01)
    text(moments.FLIGHT, .23, (1.75, 3.26, 1.88), front, 'lamp')
    text('Now boarding', .13, (1.75, 3.26, 1.56), front, 'amber')
    # belt posts on the far side of the queue
    for i, x in enumerate((-6.3, -4.8, -3.3, -1.8)):
        cyl(.17, .025, (x, .95, .012), 'dark')
        cyl(.028, .95, (x, .95, .48), 'steel')
        if i:
            box((1.5, .006, .05), (x - .75, .95, .9), 'blue', 0)


def parked_jet(nose, y, z):
    """A plain white airliner on the apron, pointing to -x. Body shapes are circles of (x, radius, height)."""
    def body(profile, m, at):
        v, f, n = [], [], 28
        for x, r, dz in profile:
            v += [(x, r * math.cos(a), dz + r * math.sin(a)) for a in np.linspace(0, 2 * math.pi, n, endpoint=False)]
        for i in range(len(profile) - 1):
            f += [(i * n + j, i * n + (j + 1) % n, (i + 1) * n + (j + 1) % n, (i + 1) * n + j) for j in range(n)]
        me = bpy.data.meshes.new('jet')
        me.from_pydata(v, [], f)
        for p in me.polygons:
            p.use_smooth = True
        o = link(bpy.data.objects.new('jet', me), m)
        o.location = at

    def plate(corners, thick, m):
        me = bpy.data.meshes.new('plate')
        me.from_pydata(corners, [], [range(len(corners))])
        o = link(bpy.data.objects.new('plate', me), m)
        o.location = (nose, y, z)
        o.modifiers.new('t', 'SOLIDIFY').thickness = thick
    body([(0, .02, -.45), (.25, .5, -.4), (.8, .95, -.3), (1.8, 1.45, -.15), (3.4, 1.85, 0), (5, 1.95, 0), (24, 1.95, 0),
          (28, 1.6, .3), (33, .7, .95), (35, .15, 1.2)], 'white', (nose, y, z))
    for i in range(38):
        if i not in (12, 13, 24):
            box((.24, .05, .34), (nose + 5.6 + i * .52, y - 1.92, z + .42), 'dark', .02)
    for x in (4.2, 26):                                      # doors
        box((.05, .04, 1.8), (nose + x, y - 1.94, z + .15), 'panel', 0)
        box((.05, .04, 1.8), (nose + x + .85, y - 1.94, z + .15), 'panel', 0)
    box((.9, 1.5, .42), (nose + 1.75, y - .75, z + .72), 'dark', .12, rot=(.25, -.55, .35))
    plate([(12, -1.5, -.9), (17.5, -1.5, -.9), (22, -15, .3), (20.4, -15, .3)], .3, 'white')
    plate([(28.5, 0, 1.6), (33.5, 0, 1.6), (36.2, 0, 7.2), (34, 0, 7.2)], .25, 'blue')
    plate([(30.5, -.5, 1.1), (33.4, -.5, 1.1), (35.4, -5.2, 1.5), (34.2, -5.2, 1.5)], .15, 'white')
    body([(0, .85, 0), (.3, 1.0, 0), (2.4, .95, 0), (3.6, .55, 0)], 'steel', (nose + 11.8, y - 5.6, z - 1.75))
    for x, dy in ((3.6, 0), (16, -2.6)):                     # wheels
        cyl(.48, .5, (nose + x, y + dy, -3.07), 'rubber', rot=(math.pi / 2, 0, 0))
        cyl(.1, 1.8, (nose + x, y + dy, -2.4), 'steel')


def corridor(x0, x1, hw, h):
    length, cx = x1 - x0, (x0 + x1) / 2
    box((length, 2 * hw, .08), (cx, 0, -.04), 'carpet', 0)
    box((length, 2 * hw, .08), (cx, 0, h + .04), 'ceil', 0)
    for s in (-1, 1):
        box((length, .08, h), (cx, s * (hw + .04), h / 2), 'panel', 0)
        for x in np.arange(x0 + .1, x1, .3):
            box((.05, .05, h), (x, s * hw, h / 2), 'wall', .015)
        box((length, .05, .16), (cx, s * (hw - .02), .1), 'dark', .01)
        box((length, .05, .06), (cx, s * (hw - .06), .95), 'steel', .02)
    for x in np.arange(x0 + .7, x1, 1.5):
        box((.9, .14, .03), (x, 0, h - .01), 'lamp', 0)
        area((x, 0, h - .05), (0, 0, 0), (.9, .15), moments.LIGHT["bridge_lamps"])


def aircraft_door():
    ring((4.4, 3.2, .02, 1.2), (1.0, 2.02, .2, 1.02), .2, .05, (moments.DOOR_X, 0, 0), 'white')
    ring((1.16, 2.18, .27, 1.02), (.98, 2.0, .2, 1.02), .2, .03, (9.79, 0, 0), 'steel')
    ring((3.95, 2.62, .3, 1.24), (2.5, 2.42, .35, 1.2), .3, .09, (9.68, 0, 0), 'rubber')
    box((.12, .98, 1.95), (9.62, 1.16, 1.03), 'white', .18, seg=6)
    cyl(.12, .02, (9.55, 1.16, 1.5), 'dark', rot=(0, math.pi / 2, 0))
    box((.05, .22, .04), (9.55, 1.16, 1.0), 'steel', .015)
    box((.35, 1.0, .02), (9.75, 0, -.006), 'steel', 0)
    box((2.4, 7, .06), (11.1, 0, -.03), 'carpet', 0)
    box((2.4, 7, .06), (11.1, 0, 2.2), 'white', 0)
    box((.1, 7, 2.2), (11.7, 0, 1.1), 'white', .01)
    for y in (-.75, -.25, .25, .75):
        for z, h in ((.5, .8), (1.3, .6), (1.85, .35)):
            box((.03, .46, h), (11.63, y, z), 'panel', .02)
            box((.03, .1, .02), (11.6, y, z + h / 2 - .06), 'steel', .005)
    box((.1, 2.5, .03), (10.6, 0, 2.15), 'warm', 0)
    area((10.7, 0, 2.1), (0, 0, 0), (1.2, 2), 45, (1, .87, .72))


def cameras():
    made = {}
    for name, c in moments.CAMERAS.items():
        data = bpy.data.cameras.new(name)
        data.lens = c["lens"]
        o = made[name] = link(bpy.data.objects.new(name, data))
        o.location = c["at"]
        o.rotation_euler = (Vector(c["look_at"]) - Vector(c["at"])).to_track_quat('-Z', 'Y').to_euler()
    return made


def daylight():
    sun = bpy.data.lights.new('sun', 'SUN')
    sun.energy, sun.angle, sun.color = moments.LIGHT["sun"], .02, (1, .95, .88)
    link(bpy.data.objects.new('sun', sun)).rotation_euler = (math.radians(-52), 0, math.radians(18))
    w = bpy.context.scene.world = bpy.data.worlds.new('w')
    w.use_nodes = True
    bg = next(n for n in w.node_tree.nodes if n.type == 'BACKGROUND')
    bg.inputs[0].default_value = (.55, .7, .9, 1)
    bg.inputs[1].default_value = moments.LIGHT["sky"]


def build():
    """Everything that never moves. Returns the solid objects, which can block a camera's view."""
    make_materials()
    gate_hall()
    corridor(3.5, 6.2, 1.1, 2.45)
    corridor(6.2, 9.7, 1.95, 2.5)
    for s in (-1, 1):
        box((.1, .9, 2.5), (6.2, s * 1.55, 1.25), 'panel', .01)
    aircraft_door()
    solid = [o for o in bpy.context.scene.objects if o.type in ('MESH', 'CURVE', 'FONT')]
    daylight()
    return solid
