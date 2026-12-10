"""Render the course sequence: three obstacles line up, the generator's route
grows and each obstacle settles on it, then the recorded rollout plays.

  blender -b G1_SCENE.blend --python render.py -- RECORD.npz OUT_DIR \
      --framing wide --visor DIR_WITH_VISOR_PY [--draft] [--frames 0:644:8]

``G1_SCENE.blend`` supplies only the G1's visual meshes (the paper's
``parkour_pipeline/dash_vault.blend``); everything else is built here. Every
robot pose and every final obstacle pose comes from ``RECORD.npz`` (see
``capture.py``). The flight of the obstacles from the line-up to their places is
drawn for the viewer and is not part of the recorded run.

Writes ``OUT_DIR/<framing>/f_####.png`` (transparent outside the lit floor) and
``OUT_DIR/<framing>/timeline.json`` with, for every frame, the recorded control
step and where each label anchor falls in the image.
"""

import argparse
import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import stage  # noqa: E402
from stage import LIME, arclength, blur, mix, smooth  # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1 :]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("record", type=Path)
parser.add_argument("out", type=Path)
parser.add_argument("--framing", choices=("wide", "tall"), default="wide")
parser.add_argument("--visor", type=Path, required=True)
parser.add_argument("--draft", action="store_true")
parser.add_argument("--frames", default=None, help="first:last:step of output frames")
parser.add_argument("--anchors-only", action="store_true")
parser.add_argument("--samples", type=int, default=None)
args = parser.parse_args(argv)

# ------------------------------------------------------------------ timeline
LINEUP = 10  # frames the line-up holds before anything moves
INTRO = 80  # frames before the rollout: line-up, then the build
STRIDE = 2  # control steps per rollout frame: 25 fps at 50 Hz
FLIGHT = 26  # frames an obstacle takes from the line-up to its place

record = np.load(args.record, allow_pickle=True)
transforms = record["transforms"]
qpos = record["qpos"]
steps_total = len(qpos)
rollout_frames = math.ceil(steps_total / STRIDE)
frame_count = INTRO + rollout_frames
events = json.loads(str(record["events"]))
boxes = record["boxes"]
groups = record["groups"].astype(bool)
reference = record["reference_root"]
fps = float(record["fps"])
root = qpos[:, :3] - record["origin"]

width, height = stage.SIZES[args.framing]


route_xy = reference[:, :2]
route_s = arclength(route_xy)

# Where the course lies on the ground.
used = boxes[groups.any(axis=0)]
low = np.minimum(route_xy.min(0), used[:, :2].min(0) - 0.8)
high = np.maximum(route_xy.max(0), used[:, :2].max(0) + 0.8)
centre = (low + high) / 2

# ------------------------------------------------------------------- scene
scene = bpy.context.scene
robot_parts, head = stage.robot(record["mesh_names"], args.visor)
PALETTE = (LIME, LIME, LIME)
NAMES = ("Dash vault", "Speed vault", "Low climb")
obstacles = []
for k, group in enumerate(groups):
    first, trim = stage.obstacle(boxes[group], NAMES[k])
    corners = [first.matrix_world @ Vector(c) for c in first.bound_box]
    obstacles.append(
        {
            "object": first,
            "inlay": trim,
            "final": first.matrix_world.copy(),
            "top": max(c.z for c in corners),
            "middle": sum((Vector((c.x, c.y, 0)) for c in corners), Vector()) / 8,
        }
    )

# ------------------------------------------------------------------ framing
# A shot is where the camera looks, from which side, how high and how far, and
# the ellipse of floor that is lit (along and across the camera's right axis).
# Azimuth is the bearing of the camera from its target, measured from +x.
if args.framing == "wide":
    LENS = 55
    lineup_at = Vector((centre[0] + 0.2, centre[1], 0))
    lineup_axis = Vector((0, 1, 0))
    lineup_yaw = math.radians(118)
    shots = {
        "lineup": dict(target=lineup_at + Vector((0, 0, 0.3)), az=-12, el=22, dist=11.6, pool=(9.5, 9.0)),
        "overview": dict(target=Vector((centre[0], centre[1], 0)), az=-4, el=41, dist=32.5, pool=(17.5, 13.0)),
    }
    follow = dict(az=6, el=23, dist=6.7, pool=(7.5, 10.0))
    follow_turn, follow_height = 0.35, 0.52
else:
    LENS = 50
    lineup_at = Vector((centre[0], centre[1] - 0.5, 0))
    lineup_axis = Vector((0, 1, 0))
    lineup_yaw = math.radians(14)
    shots = {
        "lineup": dict(target=lineup_at + Vector((0, 0, 0.3)), az=-90, el=37, dist=10.4, pool=(6.5, 9.0)),
        "overview": dict(target=Vector((centre[0], centre[1], 0)), az=-95, el=54, dist=31.0, pool=(11.0, 17.0)),
    }
    follow = dict(az=-44, el=26, dist=6.8, pool=(6.0, 10.0))
    follow_turn, follow_height = 0.5, 0.56

# Line the obstacles up along ``lineup_axis`` with equal gaps between them.
GAP = 0.95
spans = []
for ob in obstacles:
    turn = Matrix.Rotation(lineup_yaw, 4, "Z")
    local = [turn @ Vector(c) for c in ob["object"].bound_box]
    along = [c.dot(lineup_axis) for c in local]
    spans.append((min(along), max(along)))
total = sum(hi - lo for lo, hi in spans) + GAP * (len(spans) - 1)
cursor = -total / 2
for ob, (lo, hi) in zip(obstacles, spans):
    place = lineup_at + lineup_axis * (cursor - lo)
    cursor += hi - lo + GAP
    ob["lineup"] = Matrix.Translation((place.x, place.y, ob["final"].translation.z)) @ Matrix.Rotation(
        lineup_yaw, 4, "Z"
    )

# Follow target: the robot's root, low-passed so the camera glides.
follow_xy = blur(root[:, :2], 0.45 * fps)
follow_z = blur(root[:, 2], 1.1 * fps) - root[0, 2] + follow_height
velocity = np.gradient(blur(root[:, :2], 1.6 * fps), axis=0)
heading = np.unwrap(np.arctan2(velocity[:, 1], velocity[:, 0]))
speed = np.linalg.norm(velocity, axis=1) * fps
# Hold the heading where the robot barely moves, then low-pass it again.
moving = speed > 0.25
last = heading[np.flatnonzero(moving)[0]]
for i in range(steps_total):
    if moving[i]:
        last = heading[i]
    heading[i] = last
heading = blur(heading, 1.8 * fps)
mean_heading = math.atan2(*(route_xy[-1] - route_xy[0])[::-1])


def follow_shot(step):
    turn = follow_turn * math.degrees(heading[step] - mean_heading)
    return dict(
        target=Vector((*follow_xy[step], follow_z[step])),
        az=follow["az"] + turn,
        el=follow["el"],
        dist=follow["dist"],
        pool=follow["pool"],
    )


# The build: the route grows from frame ROUTE0 to ROUTE1, and each obstacle
# lands as the route reaches the point where the reference comes over it.
ROUTE0, ROUTE1 = LINEUP + 16, INTRO - 12
PULL0, PULL1 = LINEUP - 2, INTRO - 32
# Camera moves of the rollout, in control steps.
PUSH0, PUSH1 = 0, 96
BACK0, BACK1 = events[-1]["crossed"] + 24, steps_total - 24


def route_fraction(frame):
    return smooth((frame - ROUTE0) / (ROUTE1 - ROUTE0)) if frame < INTRO else 1.0


landing = []
for event in events:
    fraction = route_s[event["reference_first"]] / route_s[-1]
    frame = next(f for f in range(INTRO) if route_fraction(f) >= fraction)
    landing.append(frame)


def state(frame):
    """Everything that depends on the output frame."""
    if frame < INTRO:
        step = 0
        overview = smooth((frame - PULL0) / (PULL1 - PULL0))
        lineup = 1 - overview
        shot = mix(shots["lineup"], shots["overview"], overview)
    else:
        step = min(steps_total - 1, (frame - INTRO) * STRIDE)
        push = smooth((step - PUSH0) / (PUSH1 - PUSH0))
        back = smooth((step - BACK0) / (BACK1 - BACK0))
        overview, lineup = 1 - push * (1 - back), 0.0
        shot = mix(shots["overview"], follow_shot(step), push)
        shot = mix(shot, shots["overview"], back)
    flights = [smooth((frame - (land - FLIGHT)) / FLIGHT) for land in landing]
    return dict(
        step=step,
        shot=shot,
        overview=overview,
        lineup=lineup,
        route=route_fraction(frame),
        flights=flights,
    )


# ---------------------------------------------------------------- the stage
studio = stage.Studio(
    args.framing,
    LENS,
    follow["dist"],
    centre,
    [*robot_parts, *(o["object"] for o in obstacles), *head.children],
    draft=args.draft,
    samples=args.samples,
)
route = stage.curve("Route", stage.decimate(route_xy), 0.003, 0.01, studio.line_mat)
start_ring = stage.curve("Start", stage.circle(0.3) + route_xy[0], 0.003, 0.01, studio.line_mat)
start_ring.data.splines[0].use_cyclic_u = True
# A clip is complete when the robot ends within 0.5 m of the reference's end.
finish_ring = stage.curve("Finish", stage.circle(0.5) + route_xy[-1], 0.003, 0.01, studio.line_mat)
finish_ring.data.splines[0].use_cyclic_u = True


def apply(frame):
    s = state(frame)
    shot = s["shot"]
    stage.pose(robot_parts, transforms[s["step"]])
    studio.aim(shot)
    for ob, flight in zip(obstacles, s["flights"]):
        a, b = ob["lineup"], ob["final"]
        location = a.translation.lerp(b.translation, flight)
        location.z += 0.42 * math.sin(math.pi * flight)
        rotation = a.to_quaternion().slerp(b.to_quaternion(), flight)
        ob["object"].matrix_world = Matrix.Translation(location) @ rotation.to_matrix().to_4x4()
    route.data.bevel_factor_end = s["route"]
    route.hide_render = s["route"] <= 0.0
    start_ring.hide_render = s["route"] <= 0.0
    finish_ring.hide_render = s["route"] < 1.0
    for line in (route, start_ring, finish_ring):
        line.data.bevel_depth = studio.LINE * shot["dist"]
    for ob in obstacles:
        ob["inlay"].data.bevel_depth = max(0.003, 0.00055 * shot["dist"])
    bpy.context.view_layer.update()
    return s


project = studio.project


def anchors(s):
    step = s["step"]
    out = {"step": int(step), "route": round(s["route"], 4)}
    # How far the camera is in the full-course view, and in the opening line-up.
    out["overview"] = round(s["overview"], 3)
    out["lineup"] = round(s["lineup"], 3)
    out["boxes"], out["sides"] = [], []
    for ob in obstacles:
        # A label sits over the top of the obstacle's outline, at its middle.
        m = ob["object"].matrix_world
        corners = [project(m @ Vector(c)) for c in ob["object"].bound_box]
        if any(c is None for c in corners):
            out["boxes"].append(None)
            out["sides"].append(None)
            continue
        xs, ys = [c[0] for c in corners], [c[1] for c in corners]
        out["boxes"].append([round(sum(xs) / 8, 4), min(ys)])
        # In the tall picture the obstacles stand behind one another, so the label goes beside.
        out["sides"].append([max(xs), round((min(ys) + max(ys)) / 2, 4)])
    out["robot"] = project((root[step, 0], root[step, 1], root[step, 2] + 0.62))
    out["start"] = project((*route_xy[0], 0))
    out["finish"] = project((*route_xy[-1], 0))
    # A transition is the stretch of route between two neighbouring obstacles.
    out["pairs"] = []
    for a, b in zip(events[:-1], events[1:]):
        halfway = (route_s[a["reference_last"]] + route_s[b["reference_first"]]) / 2
        i = int(np.searchsorted(route_s, halfway))
        out["pairs"].append(project((*route_xy[i], 0)))
    return out


first, last, every = 0, frame_count, 1
if args.frames:
    parts = [int(p) for p in args.frames.split(":")]
    first, last = parts[0], parts[1]
    every = parts[2] if len(parts) > 2 else 1
out = args.out / args.framing
out.mkdir(parents=True, exist_ok=True)
timeline = []
for frame in range(frame_count):
    s = apply(frame)
    timeline.append(anchors(s))
    if args.anchors_only or frame < first or frame >= last or (frame - first) % every:
        continue
    scene.render.filepath = str(out / f"f_{frame:04d}.png")
    bpy.ops.render.render(write_still=True)
    print(f"[course] frame {frame} step {s['step']}", flush=True)

chapters = [{"name": "Line-up", "frame": 0}, {"name": "Recombine", "frame": LINEUP}]
chapters.append({"name": "Start", "frame": INTRO})
for name, event in zip(NAMES, events):
    chapters.append(
        {
            "name": name,
            "frame": INTRO + event["enter"] // STRIDE,
            "over": [event["enter"], event["leave"]],
            "crossed": event["crossed"],
        }
    )
(out / "timeline.json").write_text(
    json.dumps(
        {
            "width": width,
            "height": height,
            "frameCount": frame_count,
            "introFrames": INTRO,
            "lineupFrames": LINEUP,
            "stride": STRIDE,
            "fps": fps / STRIDE,
            "steps": int(steps_total),
            "landing": landing,
            "names": NAMES,
            "colors": PALETTE,
            "chapters": chapters,
            "frames": timeline,
        }
    )
)
print("[course] wrote", out / "timeline.json", "frames", frame_count, "landing", landing, flush=True)
