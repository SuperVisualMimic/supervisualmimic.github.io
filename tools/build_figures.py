"""Convert the paper's efficiency measurements to the project site's chart format.

Run with NumPy installed:
    python tools/build_figures.py /path/to/workspace/results/efficiency

The CSVs contain checkpoint and evaluation measurements. The three small
with-tracker-s*_seeing.npz files supply the seed ranges for the gradient study.
"""

import argparse
import csv
import json
import math
import shutil
from collections import defaultdict
from pathlib import Path
from statistics import mean

import numpy as np


FILES = {
    1: "fig1_ablation",
    2: "fig2_methods",
    3: "fig3_php",
    "5090": "fig3_php_5090_batches",
    4: "fig4_iteration_time",
    5: "fig5_samples",
    6: "fig6_state_tracker",
    7: "fig7_displaced_obstacles",
    8: "fig8_training_variants",
    9: "fig9_gradient",
    10: "fig10_command_following",
    11: "fig11_novel_courses",
    12: "fig12_cross_sim",
}

METHOD = "SuperVisualMimic"
TRACKER = "State-based tracker"
NO_TRACKER = "Without tracker"
OURS = "joint-tracker-100k"
STUDENTS = [
    ("distill-scratch", "DAgger from scratch"),
    ("distill-teacher-decoder", "DAgger from teacher decoder"),
    ("distill-ppo", "Imitation + PPO"),
    ("ppo-in-model", "World-model PPO"),
    ("ppo-from-depth", "Simulator PPO"),
]


def axis(label, domain, ticks, **options):
    return dict(label=label, domain=list(domain), ticks=list(ticks), **options)


def categories(label, labels):
    return axis(label, [-0.5, len(labels) - 0.5], range(len(labels)), labels=list(labels))


def hours(end, step=2, label="Training time on one GPU (h)"):
    return axis(label, [0, end], range(0, math.floor(end) + 1, step))


def clips(top=185):
    step = {185: 50, 40: 10, 19: 5}[top]
    return axis(f"Clips crossed (of {top})", [-top * 0.035, top * 1.025], range(0, top + 1, step))


def series(name, points, dashed=False):
    cleaned = [[round(float(v), 6) for v in point] for point in points]
    assert cleaned and all(math.isfinite(v) for point in cleaned for v in point), name
    return {"name": name, "points": cleaned, **({"dashed": True} if dashed else {})}


def panel(title, x, y, traces, note, kind="line"):
    return dict(title=title, type=kind, x=x, y=y, series=traces, note=note)


def figure(num, title, category, description, *panels):
    return dict(id=FILES[num], title=title, category=category, description=description,
                source=f"data/{FILES[num]}.csv", panels=panels)


def runs(rows, tag):
    """One checkpoint per run and iteration. The variants CSV repeats its controls."""
    selected = defaultdict(dict)
    for row in rows:
        if tag in row["run"] and row["iteration"]:
            selected[row["run"]][int(row["iteration"])] = row
    assert selected, tag
    return selected


def checkpoint(name, selected, *, clock=False, offset=0.0, dashed=False):
    shared = sorted(set.intersection(*(set(run) for run in selected.values())))
    points = []
    for i in shared:
        rows = [run[i] for run in selected.values()]
        x = mean(float(r["hours"]) for r in rows) + offset
        scores = [float(r["clock"]) if clock else (float(r["clock"]) + float(r["commander"])) / 2
                  for r in rows]
        points.append([x, mean(scores), min(scores), max(scores)] if len(rows) > 1 else [x, scores[0]])
    return series(name, points, dashed)


def ablation(rows):
    groups = [(OURS, METHOD), ("full-batch", NO_TRACKER), ("half-batch", "Without tracker · half batch")]
    all_clips = [r for r in rows if "185" in r["panel"]]
    high_roll = [r for r in rows if "high roll" in r["panel"]]
    traces = [checkpoint(label, runs(all_clips, tag), dashed=tag == "half-batch") for tag, label in groups]
    individual = []
    for tag, label in groups:
        for run, entries in runs(high_roll, tag).items():
            seed = run.split("-s")[-1].split("-")[0]
            individual.append(checkpoint(f"{label} · seed {seed}", {run: entries}, dashed=tag == "half-batch"))
    return figure(1, "Learning to cross obstacles", "Training",
                  "Every obstacle in a clip must be crossed, and the robot must finish on its feet. "
                  "Each checkpoint averages commands replayed by time and commands issued by progress along the route.",
                  panel("All obstacle clips", hours(11), clips(), traces,
                        "Shading spans three training seeds. The half-batch comparison has one seed."),
                  panel("High wall and roll", hours(11), clips(19), individual,
                        "Each trace follows one seed on the 19 clips with a 1.34 m wall and roll."))


def methods(rows):
    groups = [(OURS, METHOD), *STUDENTS]
    traces = [checkpoint(label, runs(rows, tag), dashed=tag == "ppo-from-depth") for tag, label in groups]
    return figure(2, "One stage and two-stage distillation", "Training",
                  "The depth policy starts learning in the first stage. The student baselines begin after their "
                  "state-based teachers finish training.",
                  panel("Training time by method", hours(15, 3, "Training time including teacher (h)"), clips(), traces,
                        "Each line averages three seeds. Shading shows their range. Teacher training takes about 4.1 h. "
                        "The simulator PPO runs extend to 21 h."))


def php_comparison(rows, gpu_rows=None):
    teachers = [float(r["hours"]) for r in rows if "-teacher-" in r["run"]]
    student_runs = {name: run for name, run in runs(rows, "-student").items()
                    if name.startswith("b-php-")}
    most = max(map(len, student_runs.values()))
    complete = {name: run for name, run in student_runs.items() if len(run) == most}
    released = next(int(r["clock"]) for r in rows if r["run"] == "php-released-student")
    tracker_runs = runs(rows, "-php-bundles-tracker-")
    if gpu_rows is None:
        primary = checkpoint(METHOD, tracker_runs, clock=True)
        zoom_series = [primary, checkpoint(NO_TRACKER, runs(rows, "-php-bundles-50k-"), clock=True),
                       checkpoint("Without tracker · disturbances", runs(rows, "-php-bundles-robust-"),
                                  clock=True, dashed=True)]
        zoom = panel("Early training", hours(5.4, 1), clips(40), zoom_series,
                     "Shading spans three seeds. The disturbance run has one seed.")
        num, title = 3, "Comparison on PHP’s training sets"
        desc = ("Scores count crossings on 20 obstacle clips in each of two unseen terrain variants. "
                "The PHP baseline uses a public implementation at its default batch size.")
    else:
        def batch_trace(batch):
            return series(f"RTX 5090 · {batch:,} rollouts", [
                [r["training_hours"], r["crossed"]] for r in gpu_rows if int(r["batch"]) == batch])
        primary = batch_trace(2048)
        reference = {key: run for key, run in tracker_runs.items() if key.endswith("-s1")}
        zoom = panel("Rollout batch size", hours(4.1, 1), clips(40),
                     [primary, batch_trace(1024), checkpoint("RTX PRO 6000 · 4,096 rollouts", reference, clock=True)],
                     "Each configuration uses one training seed. All three are evaluated on the same 40 clip variants.")
        num, title = "5090", "Training on an RTX 5090"
        desc = ("The smaller GPU trains the same visual policy on PHP’s five training sets. "
                "The comparison changes the number of imagined rollouts in each policy update.")
    panels = []
    for name, wait, step, xlabel in [
        ("Total compute", sum(teachers), 10, "Total GPU-hours including teachers"),
        ("Parallel teacher training", max(teachers), 5, "Elapsed training time (h)"),
    ]:
        student = checkpoint("PHP port", complete, clock=True, offset=wait)
        right = max(float(r["hours"]) for run in complete.values() for r in run.values())
        detail = (f"PHP’s five teachers use {wait:.1f} GPU-hours in total." if name == "Total compute" else
                  f"With five GPUs, the slowest teacher finishes after {wait:.1f} h.")
        panels.append(panel(name, hours((wait + right) * 1.13, step, xlabel), clips(40), [primary, student],
                            f"{detail} The released full-scale PHP policy crosses {released}/40. "
                            "Its training cost is unpublished."))
    return figure(num, title, "Training", desc, *panels, zoom)


def iteration_time(rows):
    labels = ["Tracker", "Joint training", "Vision only"]
    configs = [k for k in rows[0] if k != "part"]
    components = ["Simulator steps", "World-model update", "Policy update without vision", "Depth encoder",
                  "Terrain rays", "Body rays", "Depth noise", "Simulator camera and encoder"]
    traces = [series(name, [[i, r[c]] for i, c in enumerate(configs)])
              for name, r in zip(components, [r for r in rows if r["part"] != "total"], strict=True)]
    return figure(4, "Cost of a training iteration", "Efficiency",
                  "Training pairs 4,096 simulated robots with 4,096 imagined rollouts of 32 steps. "
                  "Timing each configuration with individual vision components disabled estimates their cost.",
                  panel("Iteration breakdown", categories("Configuration", labels),
                        axis("Time per iteration (ms)", [0, 400], range(0, 401, 100)), traces,
                        "One iteration takes 140 ms for the tracker, 267 ms for joint training and 368 ms for vision alone.",
                        kind="stack"))


def sample_efficiency(rows):
    labels = [METHOD, "DAgger from scratch", "DAgger from teacher decoder", "Imitation + PPO",
              "World-model PPO", "Simulator PPO"]
    groups = list(dict.fromkeys(r["method"] for r in rows))
    expected = ["Ours", "Tracker teacher, then DAgger student from scratch", "Tracker teacher, then student from its decoder",
                "Tracker teacher, then student with imitation and PPO", "PPO in the world model", "PPO from depth in the simulator"]
    assert set(groups) == set(expected)
    traces = []
    for name, label in zip(expected, labels, strict=True):
        by_seed = defaultdict(list)
        for r in rows:
            if r["method"] == name:
                by_seed[r["seed"]].append(r)
        points = []
        for ckpt in zip(*by_seed.values()):
            steps = mean(int(r["simulator_steps"]) for r in ckpt)
            if steps:
                scores = [float(r["score"]) for r in ckpt]
                points.append([steps, mean(scores), min(scores), max(scores)])
        traces.append(series(label, points, dashed=label == "Simulator PPO"))
    return figure(5, "Simulator sample efficiency", "Efficiency",
                  "Each simulated robot step counts once. For the student methods, the total includes the "
                  "teacher’s 410 million steps.",
                  panel("Learning by simulator steps",
                        axis("Individual simulator steps", [1.7e7, 3.2e9], [2e7, 1e8, 5e8, 2e9],
                             labels=["20M", "100M", "500M", "2B"], scale="log"),
                        clips(), traces, "Three-seed means and ranges at matched checkpoints. The horizontal scale is logarithmic."))


def tracker_cost(rows):
    return figure(6, "Tracking from vision or state", "Training",
                  "The state-based tracker receives the reference motion. The visual policy sees a depth image, "
                  "robot observations and directional commands.",
                  panel("Clock-command evaluation", hours(8.2), clips(), [
                      checkpoint(METHOD, runs(rows, OURS), clock=True),
                      checkpoint(TRACKER, runs(rows, "c-state-tracker"), clock=True)],
                        "The depth policy shows the mean and range of three seeds. The tracker shows one seed."))


def displacements(rows):
    panels = []
    for group, title, xlabel in [("Obstacles moved along the path", "Shift along the route", "Obstacle displacement (m)"),
                                 ("Obstacle height", "Change in height", "Height relative to reference (×)")]:
        subset = [r for r in rows if r["sweep"] == group]
        xs = [float(r["value"]) for r in subset]
        traces = []
        for key, name in [("clock", "Depth policy · clock"), ("commander", "Depth policy · commander")]:
            points = []
            for x, r in zip(xs, subset):
                scores = [float(r[f"{key}_s{i}"]) for i in (1, 2, 3)]
                points.append([x, mean(scores), min(scores), max(scores)] if key == "clock" else [x, mean(scores)])
            traces.append(series(name, points, dashed=key == "commander"))
        traces.append(series(TRACKER, [[x, r["tracker"]] for x, r in zip(xs, subset)]))
        pad = (max(xs) - min(xs)) * 0.05
        panels.append(panel(title, axis(xlabel, [min(xs)-pad, max(xs)+pad], xs), clips(), traces,
                            "Clock commands follow recorded time. The commander follows the robot’s progress. "
                            "The shaded clock series spans three seeds."))
    return figure(7, "Moving the terrain", "Generalization",
                  "The same final checkpoints face shifted or resized obstacles on the 185 held-out clips.", *panels)


def training_variants(rows):
    baseline = checkpoint(METHOD, runs(rows, "probes-rerun"))
    return figure(8, "Terrain input and disturbances", "Ablations",
                  "Each variant changes one part of joint training and is compared with a control trained on the same code.",
                  panel("Terrain representation", hours(8), clips(),
                        [baseline, checkpoint("Height map in world model", runs(rows, "height-map-in-model")),
                         checkpoint("Height map in critic", runs(rows, "height-map-in-critic"), dashed=True),
                         checkpoint("World model without terrain", runs(rows, "no-terrain"))],
                        "The control gives the world model and critic signed distances and surface normals from body-mounted probes."),
                  panel("Training disturbances", hours(8), clips(),
                        [baseline, checkpoint("Pushes and randomized gains", runs(rows, "tracker-robust"))],
                        "Each line averages three seeds. Shading shows the range across seeds."))


def gradients(rows, root):
    quantity = [r for r in rows if r["quantity"] == "summed tracking reward"]
    steps = [1, 2, 4, 8, 16, 32]
    x = axis("Control steps ahead", [0.85, 38], steps, scale="log")
    cosine = axis("Cosine similarity", [0, 1.03], [0, 0.25, 0.5, 0.75, 1])
    # The source CSV stores seed means. Recover the published min–max bands
    # from the same per-state gradient comparisons as gradient_report.py.
    models = []
    for seed in (1, 2, 3):
        with np.load(root / f"evals/jacobian/with-tracker-s{seed}_seeing.npz") as data:
            models.append({key: data[key] for key in ["on_reference", "feet_on_box", "body_on_box",
                                                      "cos/return/model/sim0.001", "cos/return/model/sim0.1"]})

    def trace(label, key, kind="a box in contact", band=None, dashed=False):
        subset = [r for r in quantity if r["line"] == key and r["contact during the window"] == kind]
        assert [int(r["steps ahead"]) for r in subset] == steps
        if band:
            per_model = []
            for model in models:
                feet, body = model["feet_on_box"], model["body_on_box"]
                contact = {
                    "no contact with a box": ~feet & ~body,
                    "feet on a box": feet & ~body,
                    "hand, knee or body on a box": body,
                    "a box in contact": feet | body,
                }[kind] & model["on_reference"][:, None]
                values = model[f"cos/return/model/sim{band}"]
                per_model.append([np.median(values[contact[:, i], i]) for i in range(len(steps))])
            vals = np.asarray(per_model)
            assert np.allclose(vals.mean(0), [float(r["value"]) for r in subset], atol=0.00006)
            return series(label, zip(steps, vals.mean(0), vals.min(0), vals.max(0)), dashed)
        return series(label, [[r["steps ahead"], r["value"]] for r in subset], dashed)

    contacts = [("No box contact", "no contact with a box"), ("Foot contact", "feet on a box"),
                ("Hand, knee or body contact", "hand, knee or body on a box")]
    traces = [trace(label, "cosine: model ~ simulator at 0.001", kind, "0.001") for label, kind in contacts]
    traces.append(trace("Model without terrain · any contact", "cosine: model trained without features ~ simulator at 0.001",
                        dashed=True))
    return figure(9, "Gradients through contact", "Ablations",
                  "The gradient measures how the current action changes the summed tracking reward over future "
                  "control steps. The comparisons use central differences in MuJoCo.",
                  panel("Agreement by contact", x, cosine, traces,
                        "Action perturbation of 0.001. Each value is a median over states, then averaged across three models. "
                        "Bands span those models. The terrain-blind model uses one seed."),
                  panel("Larger action change", x, cosine, [
                      trace("World-model gradient", "cosine: model ~ simulator at 0.1", band="0.1"),
                      trace("Simulator gradient", "cosine: simulator at 0.001 ~ simulator at 0.1", dashed=True)],
                        "With box contact, both gradients are compared to the simulator’s response at a perturbation of 0.1."),
                  panel("Gradient magnitude", x,
                        axis("Mean gradient norm", [0.003, 1], [0.003, 0.01, 0.03, 0.1, 0.3, 1], scale="log"),
                        [trace("World model", "size, mean: model"),
                         *[trace(f"Simulator · Δ {step}", f"size, mean: simulator at {step}")
                           for step in ("0.001", "0.01", "0.1")]],
                        "Mean norm on windows with box contact. The simulator curves use three action perturbation sizes."))


def commands(rows):
    panels = []
    x = axis("Time since command change (s)", [-1, 3.4], [-1, 0, 1, 2, 3])
    for letter, title in zip("abc", ["Walk to run", "Run to stand", "Straight to left turn"]):
        subset = [r for r in rows if r["panel"] == letter]
        y = (axis("Forward speed (m/s)", [0, 2.6], [0, 0.5, 1, 1.5, 2, 2.5]) if letter != "c"
             else axis("Turn rate (°/s)", [-10, 110], [0, 25, 50, 75, 100]))
        before, after = float(subset[0]["nominal"]), float(subset[-1]["nominal"])
        traces = [
            series(METHOD, [[r[k] for k in ("seconds", "ours mean", "ours low", "ours high")] for r in subset]),
            series("Released PHP policy", [[r["seconds"], r["PHP released"]] for r in subset]),
            series("Reference command", [[-1, before], [0, before], [0, after], [3.4, after]], dashed=True),
        ]
        panels.append(panel(title, x, y, traces,
                            "The command switches at 0 s. The shaded region shows the range across three SuperVisualMimic seeds."))
    return figure(10, "Following direction and gait commands", "Control",
                  "Switching commands on open ground reveals how quickly the policy changes its speed or turn rate.",
                  *panels)


def novel_courses(rows):
    panels = []
    for letter, title, xlabel, labels in [
        ("a", "New course layouts", "Course condition", ["Control", "New pairs", "Spacing", "Longer", "All three"]),
        ("b", "Obstacle order", "Position on the course", ["1st", "2nd", "3rd", "4th", "5th"]),
        ("c", "Approach length", "Straight approach (s)", ["0.4", "1.0", "1.6", "2.2", "3.0"]),
    ]:
        subset = [r for r in rows if r["panel"] == letter]
        x = categories(xlabel, labels)
        y = axis("Obstacles crossed (%)", [0, 105], [0, 25, 50, 75, 100])
        kind = "bar" if letter == "a" else "line"
        note = ("Each obstacle kind has equal weight. The three changes are unseen obstacle pairs, new spacing, "
                "and courses of four or five obstacles." if letter == "a" else
                "Rates count obstacles the robot reaches on course. Each obstacle kind has equal weight.")
        traces = [series(METHOD, [[i, r["ours mean %"], r["ours low"], r["ours high"]] for i, r in enumerate(subset)]),
                  series(TRACKER, [[i, r["tracker %"]] for i, r in enumerate(subset)])]
        panels.append(panel(title, x, y, traces, note, kind=kind))
    return figure(11, "Generalizing to new courses", "Generalization",
                  "Five sets of generated courses test obstacle combinations, approach spacing and length. "
                  "The policy estimates span three training seeds.", *panels)


def cross_simulation(rows):
    simulators = ["MuJoCo Warp (training)", "MuJoCo", "Genesis", "Isaac Sim"]
    x = categories("Physics simulator", ["MuJoCo Warp", "MuJoCo", "Genesis", "Isaac Sim"])
    def transfer_series(group):
        traces = []
        for depth, name in [("ours", "Analytic depth"), ("camera", "Simulator camera")]:
            points = [[simulators.index(r["simulator"]), r["mean"], r["lowest_repeat"], r["highest_repeat"]]
                      for r in rows if r["clips"] == group and r["depth"] == depth]
            traces.append(series(name, points))
        return traces
    pct = axis("Clips crossed (%)", [0, 105], [0, 25, 50, 75, 100])
    note = ("The training simulator has one evaluation. Each transfer condition has three paired repeats. "
            "Ranges show the lowest and highest repeat.")
    return figure(12, "Zero-shot simulator transfer", "Generalization",
                  "One frozen policy from seed 2 runs across four simulators. Genesis and Isaac Sim each test "
                  "two sources of depth, the analytic renderer and their own camera.",
                  panel("All obstacle clips", x, axis("Clips crossed (of 185)", [0, 185], [0, 50, 100, 150, 185]),
                        transfer_series("all"), note, kind="bar"),
                  panel("Single-obstacle clips", x, pct, transfer_series("single"),
                        "83 held-out clips each contain one obstacle. Ranges span evaluation repeats.", kind="bar"),
                  panel("Multi-obstacle courses", x, pct, transfer_series("course"),
                        "102 held-out courses each contain multiple obstacles. Ranges span evaluation repeats.", kind="bar"))


def build(src, out):
    tables = {}
    paths = {}
    for num, name in FILES.items():
        parent = src / "php_5090" if num == "5090" else src
        paths[num] = parent / f"{name}.csv"
        with paths[num].open(newline="", encoding="utf-8") as stream:
            tables[num] = list(csv.DictReader(stream))
    groups = [
        ablation(tables[1]), methods(tables[2]), php_comparison(tables[3]),
        php_comparison(tables[3], tables["5090"]), iteration_time(tables[4]),
        sample_efficiency(tables[5]), tracker_cost(tables[6]), displacements(tables[7]),
        training_variants(tables[8]), gradients(tables[9], src),
        commands(tables[10]), novel_courses(tables[11]), cross_simulation(tables[12]),
    ]
    out.mkdir(exist_ok=True, parents=True)
    for path in paths.values():
        shutil.copyfile(path, out / path.name)
    (out / "figures.json").write_text(
        json.dumps({"figures": groups}, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("efficiency", type=Path)
    parser.add_argument("--output", type=Path, default=Path(__file__).resolve().parents[1] / "data")
    args = parser.parse_args()
    build(args.efficiency, args.output)
