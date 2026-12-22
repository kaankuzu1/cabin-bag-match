"""Builds the 3D boarding scene from moments.py.

    Blender -b --factory-startup --python scene/build_scene.py -- <what>       (building takes a few seconds)

    truth                       write scene/out/truth.json (nothing is rendered)
    stills gate:12.5,door:20    pictures at those seconds, into scene/frames.nosync/stills
    stills moments              one picture per line of moments.STILLS
    areas                       scanner area, staff area and door line as fractions of each picture
    render gate 0 150 <folder>  pictures 0 to 149 of a view; the ones already in the folder are kept
"""
import importlib
import os
import sys
import time
from pathlib import Path

import bpy
from mathutils import Vector

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True

# SCENE=second builds moments_second.py, into scene/out-second.
SCENE = os.environ.get("SCENE", "")
if SCENE:
    sys.modules["moments"] = importlib.import_module(f"moments_{SCENE}")
import moments  # noqa: E402

OUT = HERE / (f"out-{SCENE}" if SCENE else "out")

FRAMES = int(moments.DURATION * moments.FPS)
T0 = time.time()


def log(*a):
    print('LOG', round(time.time() - T0, 1), *a, flush=True)


def picture_settings():
    sc = bpy.context.scene
    sc.render.engine = 'BLENDER_EEVEE'
    sc.eevee.taa_render_samples = 16
    sc.eevee.use_raytracing = sc.eevee.use_shadows = True
    sc.render.resolution_x, sc.render.resolution_y, sc.render.fps = 1280, 720, moments.FPS
    sc.view_settings.view_transform = 'AgX'
    sc.view_settings.look = 'AgX - Medium High Contrast'
    sc.view_settings.exposure = moments.LIGHT["exposure"]
    sc.render.image_settings.file_format = 'JPEG'
    sc.render.image_settings.quality = 92
    sc.frame_start, sc.frame_end = 0, FRAMES - 1


def build():
    import airport
    import bags
    from people import Person, Route, flush, show_between, smooth

    bpy.ops.wm.read_factory_settings(use_empty=True)
    solid = airport.build()
    bags.make_materials()
    cameras = airport.cameras()
    picture_settings()
    log('set built')

    staff = moments.AGENT
    agent = Person(staff["look"], staff["sex"], idle=staff["clip"])
    for f in range(FRAMES):
        g, off = agent.idle.at(f / moments.FPS * 30)
        agent.pose(f, (*staff["at"], 0), 0, g, off, agent.lift_idle)
    movers, straps, routes, crew = {"agent": (agent.mesh, 0, FRAMES)}, [], {}, {}
    for spec in moments.PEOPLE:
        crew[spec["id"]] = Person(spec["look"], spec["sex"], spec["walk"], spec.get("idle"))
        routes[spec["id"]] = Route(spec)
    log('people loaded')

    # who moves which suitcase, and when it changes hands
    cases = {}
    for b in moments.BAGS:
        if b["kind"] == "suitcase":
            cases[b["id"]] = [(b["owner"], b["hand"], bags.Pull(crew[b["owner"]], b["hand"]))]
    changes = {}
    for h in moments.HANDOVERS:
        cases[h["bag"]].append((h["to"], h["hand"], bags.Pull(crew[h["to"]], h["hand"])))
        changes[h["bag"]] = h["at"]

    def case_at(bag, t):
        (giver, _, pull), *rest = cases[bag]
        change = changes.get(bag)
        if not rest or t < change:
            return pull.at(routes[giver], t)
        taker, _, pull2 = rest[0]
        place, r, u = pull2.at(routes[taker], t)
        k = smooth((t - change) / .8)
        if k < 1:
            old, r0, _ = pull.at(routes[giver], t)
            place, r = old.lerp(place, k), r0.slerp(r, k)
        return place, r, u

    def grips(person, t):
        """(bag, hand, how firmly) for the suitcases a person has hold of."""
        for bag, holders in cases.items():
            for i, (who, hand, _) in enumerate(holders):
                if who == person:
                    w = 1
                    if len(holders) > 1:
                        w = smooth((t - changes[bag] + .7) / .6) if i else 1 - smooth((t - changes[bag] - .5) / .5)
                    if w > 0:
                        yield bag, hand, w

    for n, (name, route) in enumerate(routes.items()):
        person, phone = crew[name], bags.phone()
        put_away = min([h["at"] - 1 for h in moments.HANDOVERS if h["to"] == name and h["hand"] == 'L'], default=route.end)
        for f in route.frames:
            t = f / moments.FPS
            d, k, g, off, lift = person.stride_pose(route, t, n * 47)
            pos, yaw = route.path.pos(d), route.path.yaw(d)
            hands = []
            for bag, hand, w in grips(name, t):
                place, r, u = case_at(bag, t)
                hands.append(bags.hold(hand, place, r, yaw, u, w))
            scan = route.scanning(t)
            if scan:
                shoulder = pos + Vector((0, .19, person.head['L UpperArm'].z))
                hands.append(bags.reach_scanner(shoulder, scan))
            q, P = person.pose(f, pos, yaw, g, off, lift, k, hands, scan, phone=t < put_away)
            bags.carry_phone(phone, person, q, P, f)
        first, last = route.frames[0], route.frames[-1]
        show_between([person.mesh], first, last)
        show_between([phone], first, int(put_away * moments.FPS))
        movers[name] = (person.mesh, first, last)
        log(name, f'{first / moments.FPS:.1f}-{last / moments.FPS:.1f} s, scans {route.scan_time():.1f}, boards {route.door_time():.1f};',
            'stops', [(s["x"], round(s["still"], 1), round(s["go"], 1)) for s in route.stops])

    for b in moments.BAGS:
        first, last = movers[b["owner"]][1:]
        if b["kind"] == "backpack":
            o, harness = bags.backpack(b["id"], b["color"], crew[b["owner"]])
            show_between([harness], first, last)
            straps.append((harness, first, last))
        else:
            o = bags.suitcase(b["id"], b["color"], b["style"], b.get("tag", False))
            last = max(movers[who][2] for who, _, _ in cases[b["id"]])
            for f in range(first, last + 1):
                place, r, _ = case_at(b["id"], f / moments.FPS)
                bags.key(o, 'location', f, place)
                bags.key(o, 'rotation_quaternion', f, r)
        show_between([o], first, last)
        movers[b["id"]] = (o, first, last)
    flush()

    # Pictures of the door view with nobody near it are all the same. The agent is always in the gate view.
    near = set()
    for route in routes.values():
        near |= {f for f in route.frames if route.path.pos(route.distance(f / moments.FPS)).x > 5.2}
    bpy.context.scene["empty door"] = [f for f in range(FRAMES) if f not in near]
    assert max(r.end for r in routes.values()) < moments.DURATION, 'the scene ends before everyone has boarded'
    log('ready:', FRAMES, 'pictures a view,', len(bpy.context.scene["empty door"]), 'empty at the door')
    return cameras, solid, movers, straps, routes


def take(camera, frame, path):
    """Render to a side name first, so a picture that exists is always complete."""
    sc = bpy.context.scene
    sc.camera = camera
    sc.frame_set(frame)
    part = path.with_name(f'part-{path.name}')
    sc.render.filepath = str(part)
    bpy.ops.render.render(write_still=True)
    os.replace(part, path)


def render(view, first, last, folder):
    folder.mkdir(parents=True, exist_ok=True)
    empty, nobody = set(bpy.context.scene.get(f"empty {view}", [])), folder.parent / f'empty-{view}.jpg'
    made = reused = 0
    for frame in range(first, last):
        path = folder / f'{frame:05d}.jpg'
        if path.exists():
            continue
        if frame in empty:
            if not nobody.exists():
                take(bpy.data.objects[view], frame, nobody)
            os.link(nobody, path)
            reused += 1
        else:
            take(bpy.data.objects[view], frame, path)
            made += 1
    log(f'{view} {first}-{last}: {made} rendered, {reused} copies of the empty picture')


def main(what, *args):
    import truth
    cameras, solid, movers, straps, routes = build()
    if what == 'render':
        render(args[0], int(args[1]), int(args[2]), Path(args[3]))
    elif what == 'truth':
        truth.write(OUT / 'truth.json', routes, truth.boxes(cameras, solid, movers, straps))
    elif what == 'areas':
        truth.print_areas(cameras)
    elif what == 'stills':
        stills = moments.STILLS if args[0] == 'moments' else [
            (f'{v}-{s}', v, float(s)) for v, s in (a.split(':') for a in args[0].split(','))]
        folder = HERE / 'frames.nosync' / 'stills'
        folder.mkdir(parents=True, exist_ok=True)
        for name, view, second in stills:
            take(cameras[view], round(second * moments.FPS), folder / f'{name}.jpg')
            log('still', name)
    else:
        sys.exit(__doc__)


if __name__ == '__main__':
    main(*sys.argv[sys.argv.index('--') + 1:])
