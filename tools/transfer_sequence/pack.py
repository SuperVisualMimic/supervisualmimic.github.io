"""Join the three simulators' frames along the run and pack them for the page.

  python pack.py OUT_DIR MEDIA_DIR [--quality 80] [--metadata-only]

``OUT_DIR`` is what ``plan.py`` and ``render.py`` wrote. Each frame is one
picture made of three: left of the first hand-off line the first simulator's
render, between the lines the second's, right of the second line the third's.
The lines stand still in the world, so they move across the picture as the
camera follows the robot. Needs NumPy and Pillow with WebP.

Writes into ``MEDIA_DIR``:
  transfer-<framing>-<n>.webp       sheets of frames
  transfer-<framing>-first.webp     first frame: the run-up
  transfer-<framing>-poster.webp    over the box, all three simulators in view
  transfer-<framing>-sequence.json  what the page needs to play and label them
  transfer-rollout.json             the record of the three trials
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "course_sequence"))
from packing import SIZES, sheet_spec, write_sheets  # noqa: E402

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("out", type=Path)
parser.add_argument("media", type=Path)
parser.add_argument("--quality", type=int, default=80)
parser.add_argument("--metadata-only", action="store_true", help="rewrite the JSON, keep the frames and sheets")
args = parser.parse_args()

LEAN = 7.0  # degrees a hand-off line leans into the run
SOFT = {"wide": 0.03, "tall": 0.05}  # width of the blend across a line, in frame widths
LABEL = {"wide": (0.085, 0.13), "tall": (0.075, 0.36)}  # a name's height, and the least width that carries one
PLAYBACK = 25  # frames a second when played: half the recorded rate
SCROLL, REST = 246, 24  # screens of scrolling, in hundredths, for the run and for its last frame
UP = np.array([0.0, 0.0, 1.0])
ALONG = np.array([0.65, np.sqrt(1 - 0.65**2), 0.0])

plan = json.loads((args.out / "plan.json").read_text())
order, names, count = plan["order"], plan["names"], plan["frameCount"]
seams = [join["metres"] for join in plan["joins"]]
with np.load(args.out / f"{order[1]}.npz") as trial:
    box = trial["boxes"][0]
    first = plan["firstStep"]
    along = (trial["q"][first : first + count, :3] - np.r_[box[:2], 0.0]) @ ALONG
# The simulator whose trial carries the robot at each frame.
band = [int(np.searchsorted(seams, value, side="right")) for value in along]
entered = [band.index(k) for k in range(len(order))]
poster = int(np.argmin(np.abs(along - 0.3)))  # legs through, over the box, with all three renders in the wide view


def line_of(points, size):
    """A hand-off line in pixels: the point at root height, and its direction up the picture."""
    foot, head = np.array(points) * size
    up = (head - foot) / np.linalg.norm(head - foot)
    lean = np.deg2rad(LEAN)
    direction = np.cos(lean) * up + np.sin(lean) * np.array([-up[1], up[0]])
    return (foot + head) / 2, direction


def crossing_x(points, size, height):
    """Where a line passes a given height of the picture, as a fraction of its width."""
    origin, direction = line_of(points, size)
    return float(origin[0] + (height * size[1] - origin[1]) / direction[1] * direction[0]) / size[0]


args.media.mkdir(parents=True, exist_ok=True)
summary = {}
for framing in SIZES:
    view = plan["layouts"][framing]
    size = np.array(view["size"], dtype=float)
    width, height = view["size"]
    composed = args.out / "composed" / framing
    composed.mkdir(parents=True, exist_ok=True)
    grid = np.stack(np.meshgrid(np.arange(width) + 0.5, np.arange(height) + 0.5), axis=-1)
    anchors = []
    for k, frame in enumerate(view["frames"]):
        edges = [crossing_x(line, size, LABEL[framing][0]) for line in frame["lines"]]
        bounds = np.clip([0.0, *edges, 1.0], 0.0, 1.0)
        anchors.append([
            [round(float(lo + hi) / 2 * 1000), round(LABEL[framing][0] * 1000)] if hi - lo >= LABEL[framing][1] else None
            for lo, hi in zip(bounds, bounds[1:])
        ])
        if args.metadata_only:
            continue
        layers = [np.asarray(Image.open(args.out / "frames" / framing / sim / f"f_{k:04d}.png").convert("RGB"), dtype=np.float32)
                  for sim in order]
        picture = layers[0]
        for layer, line in zip(layers[1:], frame["lines"]):
            origin, direction = line_of(line, size)
            across = (grid - origin) @ np.array([-direction[1], direction[0]])
            blend = np.clip(across / (SOFT[framing] * width) + 0.5, 0.0, 1.0)
            blend = (blend * blend * (3 - 2 * blend))[..., None]
            picture = picture * (1 - blend) + layer * blend
        Image.fromarray(np.uint8(np.rint(picture))).save(composed / f"f_{k:04d}.png")
    sheets, total = write_sheets(
        composed, args.media, "transfer", framing, count, args.quality,
        {0: f"transfer-{framing}-first.webp", poster: f"transfer-{framing}-poster.webp"},
        args.metadata_only,
    )
    centimetres = round(plan["boxMetres"]["height"] * 100)
    spec = {
        **sheet_spec(framing, count, PLAYBACK, sheets),
        "scroll": [[count - 1, SCROLL], [count - 1, REST]],
        "first": f"transfer-{framing}-first.webp",
        "poster": f"transfer-{framing}-poster.webp",
        "posterFrame": poster,
        "simulators": [names[sim] for sim in order],
        "chapters": [{"name": names[sim], "frame": frame} for sim, frame in zip(order, entered)],
        "captions": [
            [entered[0], f"The run-up, simulated and rendered in {names[order[0]]}."],
            [entered[1], f"Over the {centimetres} cm box in {names[order[1]]}."],
            [entered[2], f"It runs on in {names[order[2]]}. One policy, no fine-tuning."],
        ],
        # Per frame: where each simulator's name stands, or null when too
        # little of its part is in view, and whose trial carries the robot.
        "anchors": {"bands": anchors},
        "band": band,
        "source": "transfer-rollout.json",
    }
    (args.media / f"transfer-{framing}-sequence.json").write_text(json.dumps(spec, separators=(",", ":")))
    summary[framing] = {"sheets": len(sheets), "bytes": total, "frames": count}

seconds = lambda step: round(step / plan["controlHz"], 2)  # noqa: E731
rollout = {
    "clip": plan["clip"],
    "split": "held-out test clips",
    "terrainVariant": plan["variant"],
    "repeat": plan["repeat"],
    "policy": {"export": plan["policy"], "trainingSeed": plan["trainingSeed"], "interface": "vision", "fineTuning": "none"},
    "recording": {
        "method": "Three recorded trials of the same exported policy on the same course, one in each simulator, "
        "from the cross-simulator benchmark. Each simulator's own renderer draws its own trial's recorded poses "
        "from one shared camera. The picture shows the first trial left of the first hand-off line, the second "
        "between the lines and the third right of the second line. A line stands where the two trials beside it "
        "place the robot alike, and a trial is shifted by whole control steps so that both cross the line together. "
        "No pose is interpolated or retimed.",
        "controlHz": plan["controlHz"],
        "playedAt": "half the recorded rate when Play is pressed",
        "shownFromSeconds": seconds(plan["firstStep"]),
        "shownThroughSeconds": seconds(plan["firstStep"] + count - 1),
        "obstacle": f"first of three: a dash vault over a {plan['boxMetres']['height']} m box",
        "depthCamera": "each simulator's own, as in the paper's figure" if plan["depth"] == "native" else "the shared analytic renderer",
    },
    "simulators": [
        {
            "name": names[sim],
            "part": part,
            "condition": plan["scores"][sim]["condition"],
            "obstaclesCleared": plan["scores"][sim]["crossed"],
            "obstacles": plan["scores"][sim]["obstacles"],
            "trialSucceeded": plan["scores"][sim]["scored_trial_success"],
            "shiftSteps": plan["offsets"][sim],
            "renderer": renderer,
        }
        for sim, part, renderer in zip(
            order,
            ("run-up and jump", "over the box and landing", "running on"),
            [{"isaac": "Isaac Sim RTX path tracing", "genesis": "Genesis Nyx path tracing", "mujoco": "MuJoCo OpenGL"}[sim] for sim in order],
        )
    ],
    "handOffs": [
        {
            "metresPastBoxCentre": join["metres"],
            "from": names[join["from"]],
            "to": names[join["to"]],
            "atSeconds": seconds(join["clockStep"]),
            "meanGapCm": join["meanGapCm"],
            "largestGapCm": join["largestGapCm"],
        }
        for join in plan["joins"]
    ],
    "looks": "Floors, backdrops and box materials are the observer looks of the paper's figure and differ by "
    "simulator on purpose. Photographic materials are from Poly Haven (CC0). Physics, poses and policy inputs "
    "are those of the recorded trials.",
}
(args.media / "transfer-rollout.json").write_text(json.dumps(rollout, indent=2) + "\n")
print(json.dumps({"summary": summary, "entered": entered, "poster": poster}))
