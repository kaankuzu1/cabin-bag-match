"""Fetch the people and animations the scene uses from Microsoft Rocketbox (MIT) and shrink them.

    .venv/bin/python scene/fetch_assets.py          # people, then animations (needs Blender)
    Blender -b --factory-startup --python scene/fetch_assets.py   # the animation half, started for you

Anything already in scene/assets is left alone. Raw downloads are removed as soon as they are shrunk.
"""
import json
import subprocess
import sys
import urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
PEOPLE, MOTION, RAW = HERE / "assets/people", HERE / "assets/motion", HERE / "assets/raw"
BLENDER = "/Applications/Blender.app/Contents/MacOS/Blender"
REPO = "microsoft/Microsoft-Rocketbox"
AVATARS = {
    "Adults": ["Male_Adult_14", "Male_Adult_08", "Female_Adult_03", "Male_Adult_17", "Female_Adult_05", "Female_Adult_01"],
    "Professions": ["Business_Male_02", "Business_Male_05", "Business_Female_01"],
}
CLIPS = {
    "xy": ["m_walk_neutral", "m_walk_neutral_02", "m_walk_neutral_03",
           "f_walk_neutral", "f_walk_neutral_01", "f_walk_neutral_02"],
    "static": ["m_idle_neutral_01", "f_idle_neutral_01", "m_idle_neutral_03", "f_idle_neutral_03"],
}


def curl(*downloads):
    """Fetch (url, target) pairs side by side. GitHub's API is much faster here than its raw file host."""
    pairs = []
    for url, target in downloads:
        target.parent.mkdir(parents=True, exist_ok=True)
        pairs += ["-o", str(target), url]
    subprocess.run(["curl", "-sfLZ", "--compressed", "--retry", "3", "-H", "Accept: application/vnd.github.raw", *pairs], check=True)


def raw_url(path):
    return f"https://api.github.com/repos/{REPO}/contents/{urllib.parse.quote(path)}"


def fetch_people():
    from PIL import Image

    for group, names in AVATARS.items():
        for name in names:
            folder = PEOPLE / name
            if folder.exists():
                continue
            print("fetching", name, flush=True)
            listing = RAW / "list.json"
            curl((raw_url(f"Assets/Avatars/{group}/{name}/Textures"), listing))
            textures = [f["name"] for f in json.loads(listing.read_text())
                        if f["name"].endswith(("_color.tga", "_normal.tga"))]       # no specular or wrinkle maps
            part = PEOPLE / f"{name}.part"                       # renamed when complete, so a half person is never used
            curl((raw_url(f"Assets/Avatars/{group}/{name}/Export/{name}.fbx"), part / f"{name}.fbx"),
                 *[(raw_url(f"Assets/Avatars/{group}/{name}/Textures/{t}"), RAW / t) for t in textures])
            for texture in textures:
                raw = RAW / texture
                image, stem = Image.open(raw), part / raw.stem
                if "opacity" in texture:
                    image.save(stem.with_suffix(".png"))
                else:
                    image.convert("RGB").save(stem.with_suffix(".jpg"), quality=92)
                raw.unlink()
            part.rename(folder)


def fetch_clips():
    missing = [(raw_url(f"Assets/Animations/all_animations_max_motextr_{kind}/{name}.max.fbx"), RAW / f"{name}.fbx")
               for kind, names in CLIPS.items() for name in names if not (MOTION / f"{name}.npz").exists()]
    if missing:
        curl(*missing)
        subprocess.run([BLENDER, "-b", "--factory-startup", "--python", __file__], check=True)


def convert_clips():
    """Inside Blender: save each clip as plain arrays (world rotation of every bone, body and ground travel)."""
    import bpy
    import numpy as np

    MOTION.mkdir(parents=True, exist_ok=True)
    for fbx in sorted(RAW.glob("*.fbx")):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.wm.fbx_import(filepath=str(fbx))
        rig, scene = bpy.data.objects["Bip01"], bpy.context.scene
        ground = bpy.data.objects.get("MotionExtractionHelper")
        first, last = map(int, rig.animation_data.action.frame_range)
        frames = range(first, min(last, first + 300) + 1)
        names = [bone.name for bone in rig.pose.bones if "Nub" not in bone.name]
        R, T, M = np.zeros((len(frames), len(names), 3, 3)), np.zeros((len(frames), 3)), np.zeros((len(frames), 3))
        for i, frame in enumerate(frames):
            scene.frame_set(frame)
            T[i] = rig.matrix_world.translation
            if ground:
                M[i] = ground.matrix_world.translation
            for j, name in enumerate(names):
                R[i, j] = np.array((rig.matrix_world @ rig.pose.bones[name].matrix).to_3x3().normalized())
        np.savez_compressed(MOTION / f"{fbx.stem}.npz", names=names, R=R, T=T, M=M)
        print("CLIP", fbx.stem, len(frames), "frames, travel", np.round(M[-1] - M[0], 3), flush=True)
        fbx.unlink()


if "bpy" in sys.modules:
    convert_clips()
elif __name__ == "__main__":
    fetch_people()
    fetch_clips()
    (RAW / "list.json").unlink(missing_ok=True)
