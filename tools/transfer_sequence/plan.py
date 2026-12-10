"""Plan the simulator-transfer sequence: one vault, three simulators' own trials.

  python plan.py WORKSPACE OUT_DIR [--depth analytic|native]

``WORKSPACE`` is the research workspace that holds the cross-simulator
benchmark (``results/cross_sim``, ``ablation/cross_sim/course_figure``,
``deploy``, ``data``). Nothing in it is written.

The robot runs up in one simulator's trial, crosses the box in the second and
lands in the third. Each stretch shows that simulator's own recorded trial, at
its recorded rate. A hand-off sits at a line across the path, where the two
trials on either side of it place the robot alike, and the trial after the
line is shifted by whole control steps so that both cross it together.

Writes into ``OUT_DIR``:
  <sim>.npz    recorded joint positions, and the pose of every visual mesh
  plan.json    frames, hand-off lines, per-frame cameras and label anchors
Needs NumPy, SciPy and MuJoCo."""

import argparse
import json
from pathlib import Path

import mujoco
import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.spatial.transform import Rotation

CLIP = "course__597_dashvault-catvault-highclimb94"
ORDER = ("isaac", "mujoco", "genesis")  # along the run: run-up, the box, landing
NAMES = {"isaac": "Isaac Sim", "mujoco": "MuJoCo", "genesis": "Genesis"}
SIZES = {"wide": (1440, 810), "tall": (720, 960)}
UP = np.array([0.0, 0.0, 1.0])
# The course runs this way past the first box (as the paper's figure frames it).
ALONG = np.array([0.65, np.sqrt(1 - 0.65**2), 0.0])
SIDE = np.array([ALONG[1], -ALONG[0], 0.0])
# Hand-offs, in metres along the run from the box's centre: in the air before
# the box, and in the first stride after the landing. Both are lines where the
# neighbouring trials agree well and need next to no rounding to whole steps.
SEAMS = (-0.6, 1.75)
# Metres of the path in view at the robot's distance, how far the camera follows
# the robot, and how far it stands off.
VIEW = {
    "wide": {"height": 2.6, "centre": 0.9, "follow": 0.6, "lead": 0.15, "distance": 7.4, "rise": 0.75},
    "tall": {"height": 3.0, "centre": 0.95, "follow": 0.9, "lead": 0.1, "distance": 7.4, "rise": 0.75},
}
SPAN = (-3.05, 3.75)  # the robot's root, along the run, at the first and last frame


def camera_matrix(eye, target):
    back = (eye - target) / np.linalg.norm(eye - target)
    right = np.cross(UP, back)
    right /= np.linalg.norm(right)
    return np.stack([right, np.cross(back, right), back], axis=1)


def project(points, eye, target, fov, size):
    """Image positions as fractions of the frame, x right and y down."""
    local = (np.atleast_2d(points) - eye) @ camera_matrix(eye, target)
    focal = 0.5 / np.tan(np.deg2rad(fov) / 2)  # in frame heights
    x = 0.5 + focal * local[:, 0] / -local[:, 2] * size[1] / size[0]
    y = 0.5 - focal * local[:, 1] / -local[:, 2]
    return np.stack([x, y], axis=1)


def crossing(along, position, lo, hi):
    """The control step, with its fraction, at which the root passes a position."""
    part = along[lo:hi]
    k = np.flatnonzero((part[:-1] < position) & (part[1:] >= position))[0]
    return lo + k + (position - part[k]) / (part[k + 1] - part[k])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--depth", choices=("analytic", "native"), default="analytic",
                        help="which depth camera the Isaac Sim and Genesis trials used")
    args = parser.parse_args()
    bench = args.workspace / "results/cross_sim/with-tracker-s2"
    sources = {"isaac": f"isaac_{args.depth}", "genesis": f"genesis_{args.depth}", "mujoco": "mujoco"}
    args.out.mkdir(parents=True, exist_ok=True)

    model = mujoco.MjModel.from_binary_path(str(args.workspace / "deploy/with-tracker-s2/model.mjb"))
    data = mujoco.MjData(model)
    with np.load(args.workspace / "data/php_stage6_split/test" / (CLIP + ".npz")) as clip:
        boxes = clip["terrain_boxes"][:, 8].copy()
        steps = len(clip["root_pos_w"])
    meshes = np.flatnonzero(model.geom_type == mujoco.mjtGeom.mjGEOM_MESH)
    box = boxes[0]
    centre = np.r_[box[:2], 0.0]

    trials, scores = {}, {}
    for sim, condition in sources.items():
        source = bench / "inspection" / CLIP / (condition + ".0")
        with np.load(str(source) + ".npz") as z:
            q = np.vstack([z["qpos"], z["final_qpos"]])
        score = json.loads(Path(str(source) + ".json").read_text())
        if not (score["crossed"] == score["obstacles"] == 3 and not score["lost"] and len(q) == steps):
            raise SystemExit(f"{condition}: not a completed trial of this course: {score}")
        pos, quat = [], []
        for pose in q:
            data.qpos[:] = pose
            mujoco.mj_kinematics(model, data)
            pos.append(data.geom_xpos[meshes].copy())
            quat.append(Rotation.from_matrix(data.geom_xmat[meshes].reshape(-1, 3, 3)).as_quat(scalar_first=True))
        trials[sim] = {"q": q, "pos": np.asarray(pos, dtype="f"), "quat": np.asarray(quat, dtype="f")}
        np.savez_compressed(args.out / f"{sim}.npz", boxes=boxes, **trials[sim])
        scores[sim] = {"condition": condition, **{k: score[k] for k in ("crossed", "obstacles", "lost", "scored_trial_success")}}

    along = {sim: (trial["q"][:, :3] - centre) @ ALONG for sim, trial in trials.items()}
    # The middle trial keeps time. Each neighbour is shifted by whole steps so
    # that its root passes the shared line at the same output frame.
    clock = ORDER[1]
    offsets, joins = {clock: 0}, []
    for seam, (before, after) in zip(SEAMS, zip(ORDER, ORDER[1:])):
        at = {sim: crossing(along[sim], seam, 100, 340) for sim in (before, after)}
        other = after if before == clock else before
        offsets[other] = int(round(at[other] - at[clock]))
        # How alike the two trials place the body where it meets the line: the
        # mesh centres within a quarter metre of it, in the side view, over the
        # steps the body takes to pass.
        gaps = []
        for k in range(-8, 9):
            a = trials[before]["pos"][int(round(at[clock])) + offsets[before] + k] - centre
            b = trials[after]["pos"][int(round(at[clock])) + offsets[after] + k] - centre
            a, b = np.stack([a @ ALONG, a @ UP], -1), np.stack([b @ ALONG, b @ UP], -1)
            close = (np.abs(a[:, 0] - seam) < 0.25) | (np.abs(b[:, 0] - seam) < 0.25)
            if close.any():
                gaps.append(np.linalg.norm(a - b, axis=-1)[close])
        gaps = np.concatenate(gaps)
        joins.append({"metres": seam, "from": before, "to": after, "clockStep": round(float(at[clock]), 2),
                      "meanGapCm": round(float(gaps.mean()) * 100, 1), "largestGapCm": round(float(gaps.max()) * 100, 1)})

    first = int(np.floor(crossing(along[clock], SPAN[0], 100, 340)))
    last = int(np.ceil(crossing(along[clock], SPAN[1], 100, 340)))
    count = last - first + 1
    # One camera path for all three renders, following the timekeeper's root.
    path = gaussian_filter1d(along[clock], sigma=6, mode="nearest")[first : last + 1]
    plan = {
        "clip": CLIP, "variant": 8, "repeat": 0, "trainingSeed": 2, "controlHz": 50,
        "policy": "deploy/with-tracker-s2/policy.onnx", "depth": args.depth,
        "order": list(ORDER), "names": NAMES, "sources": sources, "scores": scores,
        "firstStep": first, "frameCount": count, "offsets": offsets, "joins": joins,
        "boxMetres": {"height": round(float(box[9]), 2), "length": round(float(box[8]), 2), "width": round(float(box[7]), 2)},
        "layouts": {},
    }
    for layout, view in VIEW.items():
        size = SIZES[layout]
        fov = float(np.rad2deg(2 * np.arctan(view["height"] / (2 * np.hypot(view["distance"], view["rise"])))))
        frames = []
        for k in range(count):
            target = centre + (view["follow"] * path[k] + view["lead"]) * ALONG + view["centre"] * UP
            eye = target + view["distance"] * SIDE + view["rise"] * UP
            # A hand-off is drawn as the image of its line across the floor at
            # the path, carried straight up the picture.
            lines = []
            for seam in SEAMS:
                floor = centre + seam * ALONG
                foot, head = project(np.stack([floor, floor + 1.6 * UP]), eye, target, fov, size)
                lines.append([[round(float(v), 5) for v in foot], [round(float(v), 5) for v in head]])
            frames.append({"eye": [round(float(v), 5) for v in eye], "target": [round(float(v), 5) for v in target], "lines": lines})
        plan["layouts"][layout] = {"size": list(size), "fov": round(fov, 4), "frames": frames}
    (args.out / "plan.json").write_text(json.dumps(plan, separators=(",", ":")))
    print(json.dumps({k: plan[k] for k in ("depth", "sources", "scores", "firstStep", "frameCount", "offsets", "joins", "boxMetres")}, indent=1))


if __name__ == "__main__":
    main()
