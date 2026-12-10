"""Pack the rendered course frames into WebP sheets and the page's metadata.

  python pack.py FRAMES_DIR RECORD.npz MEDIA_DIR --train TRAIN_CLIPS_DIR

``FRAMES_DIR`` holds ``wide/`` and ``tall/`` as ``render.py`` wrote them. Each
frame is laid over the studio's dark backdrop, the one behind the motion
library's renders, and four frames go on one sheet (``packing.py``). Needs
NumPy and Pillow with WebP.

Writes into ``MEDIA_DIR``:
  course-<framing>-<n>.webp       sheets of frames
  course-<framing>-lineup.webp    first frame: the three obstacles side by side
  course-<framing>-poster.webp    the assembled course, for readers without script
  course-<framing>-sequence.json  what the page needs to play and label them
  course-rollout.json             the record of the run that the frames show
"""

import argparse
import collections
import json
import re
from pathlib import Path

import numpy as np

from packing import SIZES, points, sheet_spec, write_sheets

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("frames", type=Path)
parser.add_argument("record", type=Path)
parser.add_argument("media", type=Path)
parser.add_argument("--train", type=Path, required=True)
parser.add_argument("--quality", type=int, default=76)
parser.add_argument("--metadata-only", action="store_true", help="rewrite the JSON, keep the sheets")
args = parser.parse_args()

# Screens of scrolling given to the build, to the rollout, and to the finished
# course at rest: the page pins the picture for their sum.
SCROLL = (96, 352, 32)
KINDS = (
    ("Dash vault", "dashvault", "dash_vault"),
    ("Speed vault", "speedvault", "speed_vault"),
    ("Low climb", "lowclimb", "low_climb_76"),
)

record = np.load(args.record, allow_pickle=True)
events = json.loads(str(record["events"]))
scores = json.loads(str(record["scores"]))
boxes = record["boxes"]
groups = record["groups"].astype(bool)
root = record["qpos"][:, :3] - record["origin"]
fps = float(record["fps"])

# What training held: course clips by the obstacles they chain, single clips by skill.
courses = []
singles = collections.Counter()
for path in args.train.glob("*.npz"):
    match = re.match(r"course__\d+_(.+)", path.stem)
    if match:
        courses.append(match.group(1).split("-"))
    else:
        singles[path.stem.split("__")[0]] += 1
pairs = collections.Counter(pair for chain in courses for pair in zip(chain[:-1], chain[1:]))
familiar = [
    {
        "name": name,
        "heightMeters": round(float(boxes[group][:, 9].max()), 3),
        "trainingCourses": sum(kind in chain for chain in courses),
        "trainingClips": singles[skill],
    }
    for (name, kind, skill), group in zip(KINDS, groups)
]
transitions = [
    {"from": a[0], "to": b[0], "trainingCourses": pairs[(a[1], b[1])]}
    for a, b in zip(KINDS[:-1], KINDS[1:])
]


args.media.mkdir(parents=True, exist_ok=True)
summary = {}
for framing, size in SIZES.items():
    source = args.frames / framing
    timeline = json.loads((source / "timeline.json").read_text())
    count, intro, stride = timeline["frameCount"], timeline["introFrames"], timeline["stride"]
    sheets, total = write_sheets(
        source,
        args.media,
        "course",
        framing,
        count,
        args.quality,
        {0: f"course-{framing}-lineup.webp", intro - 1: f"course-{framing}-poster.webp"},
        args.metadata_only,
    )

    def frame_of(step):
        return intro + int(step) // stride

    # Narration: the intro's lines by frame, the rollout's by what the robot does.
    climb = events[-1]
    top = float(boxes[groups[-1]][:, 2].max() + boxes[groups[-1]][:, 9].max() / 2)
    after = np.arange(len(root)) > climb["enter"]
    standing = int(np.flatnonzero(after & (root[:, 2] > top + 0.62))[0])
    captions = [
        [0, "Three obstacles the policy knows from training."],
        [timeline["lineupFrames"] + 4, "The course generator chains them along a new route."],
        [timeline["landing"][-1] + 4, "Neither transition appears in the 406 training courses."],
        [frame_of(0) + 6, "The G1 approaches the first barrier."],
        [frame_of(events[0]["enter"] - 64), "Feet first, it clears the box with a dash vault."],
        [frame_of(events[1]["enter"] - 50), "It turns sideways for the speed vault and lands running."],
        [frame_of(climb["enter"] - 38), "At the low platform, the G1 braces and climbs."],
        [frame_of(standing), "It stands, crosses the platform, and steps down."],
        [frame_of(climb["crossed"]), "With all three obstacles clear, the robot walks to the finish."],
        [frame_of(len(root) - 70), "Three of three cleared. The G1 finishes standing."],
    ]
    assert len(courses) == 406, len(courses)
    chapters = [
        {"name": "Build", "frame": 0},
        {"name": "Dash vault", "frame": frame_of(events[0]["enter"] - 64)},
        {"name": "Speed vault", "frame": frame_of(events[1]["enter"] - 50)},
        {"name": "Low climb", "frame": frame_of(climb["enter"] - 38)},
        {"name": "Finish", "frame": frame_of(climb["crossed"])},
    ]
    frames = timeline["frames"]
    spec = {
        **sheet_spec(framing, count, timeline["fps"], sheets),
        # The frame each stretch of the pinned scroll ends on, and its share of the scroll.
        "scroll": [[intro - 1, SCROLL[0]], [count - 1, SCROLL[1]], [count - 1, SCROLL[2]]],
        "lineup": f"course-{framing}-lineup.webp",
        "poster": f"course-{framing}-poster.webp",
        "posterFrame": intro - 1,
        "introFrames": intro,
        "lineupFrames": timeline["lineupFrames"],
        "landing": timeline["landing"],
        "colors": timeline["colors"],
        "familiar": familiar,
        "transitions": transitions,
        "chapters": chapters,
        "captions": captions,
        "anchors": {
            "boxes": [points(f["boxes"]) for f in frames],
            "sides": [points(f["sides"]) for f in frames],
            "pairs": [points(f["pairs"]) for f in frames],
            "start": points([f["start"] for f in frames]),
            "finish": points([f["finish"] for f in frames]),
            "robot": points([f["robot"] for f in frames]),
        },
        "overview": [round(f["overview"] * 100) for f in frames],
        "lineupShot": [round(f["lineup"] * 100) for f in frames],
        "route": [round(f["route"] * 100) for f in frames],
        "source": "course-rollout.json",
    }
    (args.media / f"course-{framing}-sequence.json").write_text(json.dumps(spec, separators=(",", ":")))
    summary[framing] = {"sheets": len(sheets), "bytes": total, "frames": count}
    print(framing, summary[framing], "captions", [c[0] for c in captions], flush=True)

seconds = lambda step: round(step / fps, 2)  # noqa: E731
rollout = {
    "course": str(record["clip"]),
    "cohort": {
        "set": "pairs",
        "courses": 99,
        "generationSeed": 12,
        "trainingComparison": "Both adjacent obstacle transitions are absent from the training courses.",
        "trainingCourses": len(courses),
        "motionFile": f"data/php_novel_npz/pairs/{record['clip']}.npz",
    },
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
        "method": "Fresh simulator rollout with the evaluated checkpoint and course configuration. "
        "Blender renders every second recorded robot pose with the collision boxes at their simulated positions. "
        "The opening frames, in which the obstacles travel from a line-up to those positions, are an illustration.",
        "controlHz": fps,
        "controlSteps": int(len(root)),
        "durationSeconds": seconds(len(root)),
        "framesPerSecond": fps / stride,
        "introFrames": intro,
        "continuous": True,
        "obstaclesCleared": int(scores["crossed"]),
        "obstacles": int(scores["obstacles"]),
        "finished": bool(scores["finished"]),
        "finalTargetDistanceMeters": round(float(scores["distance"]), 4),
    },
    "crossings": [
        {
            "action": name,
            "obstacleHeightMeters": item["heightMeters"],
            "overObstacleFromSeconds": seconds(event["enter"]),
            "overObstacleThroughSeconds": seconds(event["leave"]),
            "confirmedClearSeconds": seconds(event["crossed"]),
        }
        for (name, _, _), item, event in zip(KINDS, familiar, events)
    ],
    "training": {"familiar": familiar, "transitions": transitions},
}
(args.media / "course-rollout.json").write_text(json.dumps(rollout, indent=2) + "\n")
print(json.dumps({"summary": summary, "familiar": familiar, "transitions": transitions}))
