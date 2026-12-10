"""Render one simulator's frames of the transfer sequence with its own renderer.

  <that simulator's python> render.py SIM LAYOUT WORKSPACE OUT_DIR [--frames 0,60,75] [--force]

``SIM`` is isaac, genesis or mujoco and ``LAYOUT`` is wide or tall. The scene
classes are the ones behind the paper's cross-simulator figure, imported from
``WORKSPACE/ablation/cross_sim/course_figure`` and used in their figure look
(``vault=True``): Isaac Sim's RTX path tracer, Genesis's Nyx path tracer and
MuJoCo's OpenGL renderer. Nothing in the workspace is written: the files the
Genesis scene exports go to ``OUT_DIR/materials``.

Run each simulator with the interpreter and environment the figure's
``rebuild.sh`` uses. Writes ``OUT_DIR/frames/<layout>/<sim>/f_####.png``."""

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("sim", choices=("isaac", "genesis", "mujoco"))
parser.add_argument("layout", choices=("wide", "tall"))
parser.add_argument("workspace", type=Path)
parser.add_argument("out", type=Path)
parser.add_argument("--frames", help="comma-separated frames, or first:last; all by default")
parser.add_argument("--force", action="store_true", help="render frames that already exist")
args = parser.parse_args()
figure = args.workspace / "ablation/cross_sim/course_figure"
sys.path.insert(0, str(figure))
# The Isaac Sim module chooses its path tracer from the mode on its command line.
sys.argv = [sys.argv[0], "vault"]

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

plan = json.loads((args.out / "plan.json").read_text())
view = plan["layouts"][args.layout]
size = tuple(view["size"])
count = plan["frameCount"]
if args.frames and ":" in args.frames:
    first, last = map(int, args.frames.split(":"))
    wanted = list(range(first, last + 1))
elif args.frames:
    wanted = [int(v) for v in args.frames.split(",")]
else:
    wanted = list(range(count))
target_dir = args.out / "frames" / args.layout / args.sim
target_dir.mkdir(parents=True, exist_ok=True)
wanted = [k for k in wanted if args.force or not (target_dir / f"f_{k:04d}.png").exists()]
if not wanted:
    raise SystemExit("Nothing to render")

with np.load(args.out / f"{args.sim}.npz") as trial:
    q, boxes, pos, quat = trial["q"], trial["boxes"], trial["pos"], trial["quat"]
# OpenGL has no pixel filter of its own worth the name: render it larger and reduce.
scale = 2 if args.sim == "mujoco" else 1
close_app = None
if args.sim == "isaac":
    import isaac_rgb as module

    close_app = module.app.close
elif args.sim == "genesis":
    import genesis_rgb as module

    materials = args.out / "materials"
    materials.mkdir(exist_ok=True)
    for name in ("studio_small_08_2k.hdr",):
        if not (materials / name).exists():
            shutil.copy2(module.MATERIALS / name, materials / name)
    module.MATERIALS = materials
else:
    import mujoco_rgb as module

try:
    scene = module.Scene((size[0] * scale, size[1] * scale), view["fov"], boxes[:1], vault=True, robot_count=1)
    if args.sim == "isaac":
        # The scene reads the figure's own trial file. Use the planned trial's poses.
        scene.pos, scene.rot = pos, quat
    try:
        started = time.time()
        for done, k in enumerate(wanted, 1):
            step = plan["firstStep"] + k + plan["offsets"][args.sim]
            frame = view["frames"][k]
            eye, target = np.array(frame["eye"]), np.array(frame["target"])
            pose = q[[step]] if args.sim == "genesis" else q[step]
            rgb = np.ascontiguousarray(scene.frame(step, pose, eye, target)[..., :3], dtype=np.uint8)
            if rgb.shape != (size[1] * scale, size[0] * scale, 3) or rgb.max() == rgb.min():
                raise RuntimeError(f"frame {k}: unexpected picture {rgb.shape}")
            image = Image.fromarray(rgb)
            if scale != 1:
                image = image.resize(size, Image.LANCZOS)
            image.save(target_dir / f"f_{k:04d}.png")
            if done == 1 or done % 10 == 0 or done == len(wanted):
                print(f"{args.sim} {args.layout}: {done}/{len(wanted)} frames, {(time.time() - started) / done:.2f} s each", flush=True)
    finally:
        scene.close()
finally:
    if close_app:
        close_app()
