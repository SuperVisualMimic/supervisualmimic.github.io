"""Pack the opening's rendered frames into WebP sheets and the page's metadata.

  python pack.py FRAMES_DIR MEDIA_DIR [--quality 78] [--metadata-only]

``FRAMES_DIR`` holds ``wide/`` and ``tall/`` and ``timeline.json`` as
``render_opening.py`` wrote them. Frames are laid over black, the page's own
ground, so that the card at the end stands on the page with no edge around it.
Needs Pillow with WebP.

Writes into ``MEDIA_DIR``:
  opening-<framing>-<n>.webp       sheets of frames
  opening-<framing>-first.webp     first frame: the run-up to the vault
  opening-<framing>-final.webp     last frame: the card, its fans to the camera
  opening-<framing>-sequence.json  what the page needs to play them
  opening-rollout.json             the record of what the shot is made of
"""

import argparse
import json
from pathlib import Path

from PIL import Image

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("frames", type=Path)
parser.add_argument("media", type=Path)
parser.add_argument("--quality", type=int, default=78)
parser.add_argument("--metadata-only", action="store_true")
args = parser.parse_args()

# Frames to a sheet, as columns by rows, kept under the size a browser decodes at once.
LAYOUT = {"wide": (2, 2), "tall": (4, 2)}
# Screens of scrolling, in hundredths, given to each part of the shot.
SCROLL = {"vault": 80, "reveal": 56, "field": 50, "card": 40, "clear": 28, "turn": 84, "rest": 8}

timeline = json.loads((args.frames / "timeline.json").read_text())
count, starts, parts = timeline["frameCount"], timeline["starts"], timeline["parts"]
args.media.mkdir(parents=True, exist_ok=True)


def finished(path):
    image = Image.open(path).convert("RGBA")
    ground = Image.new("RGBA", image.size, (0, 0, 0, 255))
    ground.alpha_composite(image)
    return ground.convert("RGB")


summary = {}
for framing, (columns, rows) in LAYOUT.items():
    source = args.frames / framing
    files = [source / f"f_{k:04d}.png" for k in range(count)]
    missing = [f.name for f in files if not f.exists()]
    if missing:
        raise SystemExit(f"{framing}: {len(missing)} frames missing, first {missing[0]}")
    width, height = Image.open(files[0]).size
    per_sheet = columns * rows
    sheets, total = [], 0
    for first in range(0, count, per_sheet):
        name = f"opening-{framing}-{first // per_sheet}.webp"
        if not args.metadata_only:
            sheet = Image.new("RGB", (width * columns, height * rows), (0, 0, 0))
            for local, path in enumerate(files[first : first + per_sheet]):
                sheet.paste(finished(path), ((local % columns) * width, (local // columns) * height))
            sheet.save(args.media / name, quality=args.quality, method=6)
        total += (args.media / name).stat().st_size
        sheets.append(name)
    if not args.metadata_only:
        finished(files[0]).save(args.media / f"opening-{framing}-first.webp", quality=86, method=6)
        finished(files[-1]).save(args.media / f"opening-{framing}-final.webp", quality=86, method=6)
    scroll, last = [], -1
    for part, share in SCROLL.items():
        last = starts[part] + parts[part] - 1
        scroll.append([last, share])
    spec = {
        "width": width, "height": height, "frameCount": count, "fps": timeline["fps"],
        "columns": columns, "rows": rows, "framesPerSheet": per_sheet, "order": "row-major",
        "background": "#000000", "sheets": sheets,
        "scroll": scroll,
        "poster": f"opening-{framing}-first.webp", "posterFrame": 0,
        "final": f"opening-{framing}-final.webp",
        "vaultFrames": parts["vault"],
        "starts": starts,
        "source": "opening-rollout.json",
    }
    (args.media / f"opening-{framing}-sequence.json").write_text(json.dumps(spec, separators=(",", ":")))
    summary[framing] = {"sheets": len(sheets), "bytes": total, "frames": count, "size": [width, height]}

rollout = {
    "policy": {"checkpoint": "ours_seed2", "iteration": 100000, "trainingSeed": 2, "interface": "vision"},
    "recording": {
        "method": "One rollout of the evaluated checkpoint for each of the benchmark's sixteen obstacle types, "
        "recorded with the project's evaluator and rendered in Blender as one shot. Every robot pose is a "
        "recorded pose, at every second control step. The rollouts were recorded separately; setting them side "
        "by side on one floor, and timing them to cross their obstacles one after another, is the picture's "
        "arrangement. The floor is the back of a graphics card drawn for the page, in the manner of a two-fan "
        "flagship card and with no maker's marks; the card is an illustration.",
        "controlHz": 50,
        "framesPerSecond": timeline["fps"],
        "parts": starts,
    },
    "stations": timeline["stations"],
    "heldOut": "Thirteen of the sixteen types have held-out clips, which are the ones used. Jump 35, low roll 78 "
    "and low roll 90 exist only as training clips.",
}
(args.media / "opening-rollout.json").write_text(json.dumps(rollout, indent=2) + "\n")
print(json.dumps(summary))
