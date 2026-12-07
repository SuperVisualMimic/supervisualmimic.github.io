"""Rebuild the two headline curves and optionally verify them against the paper.

python3 tools/build_featured.py /path/to/results/efficiency --verify /path/to/paper/figures
The optional PDF check uses mutool. The data export needs only Python 3.
"""

import argparse
import csv
import json
import re
import subprocess
from collections import defaultdict
from pathlib import Path
from statistics import mean


SITE = Path(__file__).resolve().parents[1]


def read_csv(directory, name):
    with (directory / name).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def averages(rows, select, *, clock_only=False, offset=0):
    """Follow the plotted checkpoints, using iterations shared by every selected seed."""
    runs = defaultdict(dict)
    for row in rows:
        if select(row["run"]):
            step = int(row["iteration"])
            score = float(row["clock"])
            if not clock_only:
                score = (score + float(row["commander"])) / 2
            sample = float(row["hours"]) + offset, score
            # The variants table repeats the control for two paper panels.
            if step in runs[row["run"]] and runs[row["run"]][step] != sample:
                raise ValueError(f"Conflicting measurements for {row['run']} at {step}")
            runs[row["run"]][step] = sample
    if not runs:
        raise ValueError("No matching checkpoints")
    checkpoints = []
    for step in sorted(set.intersection(*(set(data) for data in runs.values()))):
        times, scores = zip(*(data[step] for data in runs.values()))
        checkpoints.append((step, mean(times), mean(scores), min(scores), max(scores)))
    return len(runs), checkpoints


def series(name, aggregate):
    seeds, checkpoints = aggregate
    return dict(name=name, seeds=seeds, points=[
        [round(value, 6) for value in row[1:(5 if seeds > 1 else 3)]]
        for row in checkpoints
    ])


def figure(key, title, count, limit, xticks, yticks, data, phases, note):
    return {
        "id": key, "title": title, "csv": f"data/{key}.csv",
        "provenance": "data/featured-provenance.md",
        "panels": [{
            "type": "line", "title": title,
            "x": {"label": "Total GPU-hours", "domain": [0, limit], "ticks": xticks},
            "y": {"label": f"Successful trials (of {count})", "domain": [-0.04 * count, round(count * 1.06, 3)],
                  "ticks": yticks},
            "series": [series(name, runs) for name, runs in data],
            "phases": phases, "note": note,
        }],
    }


def export_csv(path, data):
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["method", "seeds", "iteration", "total_gpu_hours", "successful_trials",
                         "min_across_seeds", "max_across_seeds"])
        for name, (seeds, steps) in data:
            for step, hours, score, low, high in steps:
                writer.writerow([name, seeds, step, round(hours, 6), round(score, 6),
                                 round(low, 6) if seeds > 1 else "", round(high, 6) if seeds > 1 else ""])


def build(src):
    php = read_csv(src, "fig3_php.csv")
    methods = read_csv(src, "fig2_methods.csv")
    variants = read_csv(src, "fig8_training_variants.csv")
    wait = sum(float(row["hours"]) for row in php if row["run"].startswith("b-php-s1-teacher-"))
    php_data = [
        ("SuperVisualMimic", averages(php, lambda name: name.startswith("b-ours-php-bundles-tracker-"),
                                     clock_only=True)),
        ("PHP port", averages(php, lambda name: name == "b-php-s1-student", clock_only=True, offset=wait)),
    ]
    php_end = php_data[1][1][1][-1][1]
    php_plot = figure(
        "php-benchmark", "Training efficiency on the PHP benchmark", 40, 43, [0, 10, 20, 30, 40], [0, 10, 20, 30, 40],
        php_data,
        [{"name": "Teacher training", "start": 0, "end": round(wait, 3), "value": 0},
         {"name": "Student training", "start": round(wait, 3), "end": round(php_end, 3)}],
        "Circles mark each seed’s first 40/40. Shading spans three SuperVisualMimic seeds. The PHP port has one run.",
    )
    first_hits = {}
    for row in php:
        if row["run"].startswith("b-ours-php-bundles-tracker-") and float(row["clock"]) == 40:
            seed = int(row["run"].rsplit("-s", 1)[1])
            hours = float(row["hours"])
            first_hits[seed] = min(hours, first_hits.get(seed, hours))
    php_plot["panels"][0]["firstPerfect"] = [
        {"seed": seed, "hours": hours} for seed, hours in sorted(first_hits.items())
    ]
    main_data = [
        ("SuperVisualMimic", averages(variants, lambda name: "ours-probes-rerun-100k" in name)),
        ("DAgger + PPO", averages(methods, lambda name: "student-distill-ppo" in name)),
        ("DAgger", averages(methods, lambda name: "student-distill-teacher-decoder" in name)),
        ("Model-based PPO", averages(methods, lambda name: "ppo-in-model" in name)),
        ("Model-free PPO", averages(methods, lambda name: "ppo-from-depth" in name)),
    ]
    # The paper's teacher marker sits midway between the two students' first
    # plotted checkpoints. Each checkpoint includes teacher time and startup.
    teacher_marker = mean(checkpoints[0][1] for _, (_, checkpoints) in main_data[1:3])
    main_plot = figure(
        "learning-paradigms", "Comparison across learning paradigms", 185, 14,
        list(range(0, 15, 2)), [0, 50, 100, 150], main_data,
        [{"name": "Teacher training", "start": 0, "end": round(teacher_marker, 6), "value": 0}],
        "Lines show checkpoint means and shading spans three seeds. The figure displays the first 14 GPU-hours.",
    )
    return [(php_plot, php_data), (main_plot, main_data)]


def pdf_paths(path):
    """Read straight line/band geometry from the published Matplotlib PDFs."""
    stream = subprocess.check_output(
        ["mutool", "show", str(path), "pages/1/Contents"], text=True
    )
    pattern = r"^([-\d.]+ [-\d.]+ m\n(?:[-\d.]+ [-\d.]+ l\n)+)(?:h\n)?\n?([Sf])$"
    paths = []
    for match in re.finditer(pattern, stream, re.MULTILINE):
        points = [tuple(map(float, line.split()[:2])) for line in match[1].splitlines()]
        paths.append((match[2], points))
    return paths


def verify(pdf_dir, plot, data):
    """Check every visible mean and full min–max polygon against PDF drawing commands."""
    is_php = plot["id"] == "php-benchmark"
    name = "php_efficiency" if is_php else "learning_paradigms"
    panel = plot["panels"][0]
    x0, y0 = (13.72 if is_php else 17.72), 22.62625
    width, height = 207.36, 107.28  # plot area in PDF points
    xmax, (ymin, ymax) = panel["x"]["domain"][1], panel["y"]["domain"]
    paths = [(operator, [((x-x0)*xmax/width, ymin+(y-y0)*(ymax-ymin)/height) for x, y in points])
             for operator, points in pdf_paths(pdf_dir / f"{name}.pdf")]
    def close(a, b):
        # Timing in the CSV rounds individual seed hours to three decimals.
        return abs(a[0]-b[0]) < 0.002 and abs(a[1]-b[1]) < 0.0001
    def shared(points, named):
        return len(points) == len(named) and all(close(a, b) for a, b in zip(points, named))
    for label, (seeds, rows) in data:
        mean_points = [(x, y) for _, x, y, _, _ in rows if x <= xmax]
        if not any(shared([(x, y) for x, y in coords if x <= xmax], mean_points)
                   for op, coords in paths if op == "S"):
            raise ValueError(f"PDF mean curve differs for {label} in {name}")
        if seeds == 1:
            continue
        low = [(x, lo) for _, x, _, lo, _ in rows]
        high = [(x, hi) for _, x, _, _, hi in rows]
        # Matplotlib fill_between starts at the upper point of the first x,
        # follows the lower side, duplicates the far end, and returns along the top.
        expected = [high[0], *low, high[-1], *reversed(high)]
        if not any(shared(coords, expected) for op, coords in paths if op == "f"):
            raise ValueError(f"PDF uncertainty band differs for {label} in {name}")
    teacher = panel["phases"][0]
    if not any(shared(coords, [(teacher["start"], 0), (teacher["end"], 0)])
               for op, coords in paths if op == "S"):
        raise ValueError(f"Teacher phase differs in {name}")
    print(f"Verified all series, uncertainty bands and teacher phase in {name}.pdf")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("efficiency", type=Path)
    parser.add_argument("--verify", metavar="FIGURES_DIR", type=Path)
    parser.add_argument("--output", type=Path, default=SITE / "data")
    args = parser.parse_args()
    charts = build(args.efficiency)
    if args.verify:
        for chart, chart_data in charts:
            verify(args.verify, chart, chart_data)
    args.output.mkdir(parents=True, exist_ok=True)
    for chart, chart_data in charts:
        export_csv(args.output / (chart["id"] + ".csv"), chart_data)
    with (args.output / "featured.json").open("w", encoding="utf-8") as stream:
        json.dump({"figures": [chart for chart, _ in charts]}, stream, ensure_ascii=False, separators=(",", ":"))
        stream.write("\n")
