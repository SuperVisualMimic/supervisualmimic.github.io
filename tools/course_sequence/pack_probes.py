"""Pack the rendered probe frames into WebP sheets and the page's metadata.

  python pack_probes.py FRAMES_DIR RECORD.npz MEDIA_DIR

``FRAMES_DIR`` holds ``wide/`` and ``tall/`` as ``render_probes.py`` wrote them.
Needs NumPy and Pillow with WebP.

Writes into ``MEDIA_DIR``:
  probes-<framing>-<n>.webp       sheets of frames
  probes-<framing>-first.webp     first frame: the run-up
  probes-<framing>-poster.webp    the close view of one probe, fully drawn
  probes-<framing>-sequence.json  what the page needs to play and label them
  probes-rollout.json             the record of the run and of the probe shown
"""

import argparse
import json
from pathlib import Path

import numpy as np

from packing import SIZES, points, sheet_spec, write_sheets

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("frames", type=Path)
parser.add_argument("record", type=Path)
parser.add_argument("media", type=Path)
parser.add_argument("--quality", type=int, default=76)
parser.add_argument("--metadata-only", action="store_true", help="rewrite the JSON, keep the sheets")
args = parser.parse_args()

# Screens of scrolling given to each part, in the order ``render_probes.py`` renders them.
SCROLL = {"approach": 40, "appear": 36, "reach": 32, "zoom": 36, "build": 100, "back": 36, "climb": 250}
REST = 26  # and to the last frame at rest

record = np.load(args.record, allow_pickle=True)
scores = json.loads(str(record["scores"]))
events = json.loads(str(record["events"]))
fps = float(record["fps"])
boxes = record["boxes"][record["groups"].astype(bool).any(axis=0)]
wall_height = round(float((boxes[:, 2] + boxes[:, 9] / 2).max()), 2)
clearance = record["probe_distance"] - record["probe_radius"][None]
reach = float(record["probe_reach"])
root = record["qpos"][:, :3] - record["origin"]
# Where each probe's nearest surface lies, to tell the floor, the wall's top and its faces apart.
nearest = record["probe_points"] - record["origin"] - record["probe_normal"] * record["probe_distance"][..., None]
within = clearance < reach
level = record["probe_normal"][..., 2] > 0.9
on_floor = within & level & (nearest[..., 2] < 0.02)
on_top = within & level & (np.abs(nearest[..., 2] - wall_height) < 0.02)
on_face = within & ~on_floor & ~on_top

args.media.mkdir(parents=True, exist_ok=True)
summary = {}
for framing in SIZES:
    source = args.frames / framing
    timeline = json.loads((source / "timeline.json").read_text())
    count = timeline["frameCount"]
    phase = {p["name"]: p for p in timeline["phases"]}
    poster = phase["back"]["frame"] - 1
    sheets, total = write_sheets(
        source,
        args.media,
        "probes",
        framing,
        count,
        args.quality,
        {0: f"probes-{framing}-first.webp", poster: f"probes-{framing}-poster.webp"},
        args.metadata_only,
    )
    chosen = timeline["selected"]
    frames = timeline["frames"]
    build = phase["build"]["frame"]
    centimetres = lambda metres: f"{metres * 100:.1f}".rstrip("0").rstrip(".")  # noqa: E731
    freeze = timeline["steps"]["freeze"]
    at_stop = int(within[freeze].sum())

    def frame_of(step):
        return phase["climb"]["frame"] + (int(step) - freeze) // timeline["stride"] - 1

    # The moments of the run after the stop, found in the record.
    steps = np.arange(len(root))
    up = int(np.flatnonzero((steps > freeze) & (root[:, 2] > wall_height + 0.62))[0])
    off = int(np.flatnonzero((steps > up) & (on_face.sum(1) >= 6))[0])
    down = int(np.flatnonzero((steps > off) & (on_floor & (clearance < 0.01)).any(1))[0])
    risen = int(np.flatnonzero((steps > down + 20) & (root[:, 2] > 0.66))[0])
    captions = [
        [0, f"The G1 runs at a {wall_height} m wall."],
        [phase["appear"]["frame"], f"{timeline['probes']} probes ride on its collision geometry."],
        [phase["reach"]["frame"], f"Each one looks for the nearest surface within {centimetres(reach)} cm."],
        [phase["zoom"]["frame"] + 6, "Take one sphere of the left knee."],
        [build + 2, "The probe sits at the centre of a collision sphere."],
        [build + 10, f"Its reach, ρ, is {centimetres(reach)} cm from the sphere’s surface."],
        [build + 22, f"The clearance d runs to the nearest surface: {centimetres(chosen['clearanceMeters'])} cm here."],
        [build + 34, "The normal n says which way that surface faces: straight out of the wall."],
        [phase["back"]["frame"] + 8, f"Every probe reports a clearance and a normal. Here {at_stop} of {timeline['probes']} have a surface in reach."],
        [phase["climb"]["frame"] + 4, "Through the climb they follow the wall’s face, its edge and its top."],
        [frame_of(up), "On top, the feet read the platform."],
        [frame_of(off), "Stepping off, the legs read the wall’s far face."],
        [frame_of(down) - 2, "It lands and rolls. Knees, arms and pelvis read the ground in turn."],
        [frame_of(risen), "Back on its feet, the G1 runs on."],
    ]
    chapters = [
        {"name": "Run-up", "frame": 0},
        {"name": "Probes", "frame": phase["appear"]["frame"]},
        {"name": "One probe", "frame": phase["zoom"]["frame"]},
        {"name": "Climb", "frame": phase["climb"]["frame"]},
        {"name": "Roll", "frame": frame_of(off)},
    ]
    moments = {"onTopStep": up, "steppingOffStep": off, "landingStep": down, "standingStep": risen}
    scroll, last = [], -1
    for part in timeline["phases"]:
        last = part["frame"] + part["frames"] - 1
        scroll.append([last, SCROLL[part["name"]]])
    scroll.append([last, REST])
    spec = {
        **sheet_spec(framing, count, timeline["fps"], sheets),
        "scroll": scroll,
        "first": f"probes-{framing}-first.webp",
        "poster": f"probes-{framing}-poster.webp",
        "posterFrame": poster,
        "probes": timeline["probes"],
        "reachMeters": reach,
        "selected": chosen,
        "chapters": chapters,
        "captions": captions,
        "anchors": {
            "reach": points([f["reach"] for f in frames]),
            "gap": points([f["gap"] for f in frames]),
            "normal": points([f["normal"] for f in frames]),
            "head": points([f["head"] for f in frames]),
        },
        # Per frame: how far the camera is in the close view, how many probes
        # have come up, how many read a surface, and how far each part of the
        # close view's drawing has grown (sphere, reach, clearance, normal).
        "close": [round(f["close"] * 100) for f in frames],
        "shown": [round(f["shown"] * 100) for f in frames],
        "active": [f["active"] for f in frames],
        "parts": [[round(v * 100) for v in f["parts"]] for f in frames],
        "source": "probes-rollout.json",
    }
    (args.media / f"probes-{framing}-sequence.json").write_text(json.dumps(spec, separators=(",", ":")))
    summary[framing] = {"sheets": len(sheets), "bytes": total, "frames": count}
    print(framing, summary[framing], "captions", [c[0] for c in captions], flush=True)

steps = timeline["steps"]
seconds = lambda step: round(step / fps, 2)  # noqa: E731
rollout = {
    "clip": str(record["clip"]),
    "split": "held-out test clips",
    "policy": {
        "checkpoint": "ours_seed2",
        "iteration": 100000,
        "trainingSeed": 2,
        "interface": "vision",
        "commandMode": "clock",
        "rolloutSeed": int(record["seed"]),
        "terrainVariant": int(record["variant"]),
    },
    "recording": {
        "method": "Fresh simulator rollout with the evaluated checkpoint. Blender renders every second recorded "
        "robot pose from the run-up, up the wall, across its top and through the roll off its far side. "
        "While the picture stands still at one control step, "
        "the camera moves and the drawing of the probes builds up. Probe positions, clearances and normals are "
        "read at every recorded step from the project's TerrainProbe, the module the world model is trained with.",
        "controlHz": fps,
        "shownFromSeconds": seconds(steps["first"]),
        "stoppedAtSeconds": seconds(steps["freeze"]),
        "shownThroughSeconds": seconds(steps["last"]),
        "wallHeightMeters": wall_height,
        "obstaclesCleared": int(scores["crossed"]),
        "obstacles": int(scores["obstacles"]),
        "finished": bool(scores["finished"]),
        "overWallFromSeconds": seconds(events[0]["enter"]),
        "onTopFromSeconds": seconds(moments["onTopStep"]),
        "steppingOffFromSeconds": seconds(moments["steppingOffStep"]),
        "landingSeconds": seconds(moments["landingStep"]),
        "standingAgainSeconds": seconds(moments["standingStep"]),
    },
    "probes": {
        "count": int(timeline["probes"]),
        "placement": "centres of the collision spheres and both end centres of the collision capsules",
        "reachMeters": reach,
        "featuresPerProbe": 4,
        "withinReachAtStop": at_stop,
        "shownInCloseView": timeline["selected"],
    },
}
(args.media / "probes-rollout.json").write_text(json.dumps(rollout, indent=2) + "\n")
print(json.dumps({"summary": summary, "selected": timeline["selected"], "withinReachAtStop": at_stop}))
