"""What the two packers share: frames laid over the studio's backdrop, four to
a WebP sheet, and the part of a sequence's metadata that describes the sheets.
Needs Pillow with WebP."""

from PIL import Image

SIZES = {"wide": (1440, 810), "tall": (720, 960)}
COLUMNS = ROWS = 2
BACKDROP = (15, 18, 17)  # behind the floor, as in the motion library's renders


def finished(path, size):
    """A frame over the backdrop, at the size it is served at."""
    image = Image.open(path).convert("RGBA")
    out = Image.new("RGBA", image.size, (*BACKDROP, 255))
    out.alpha_composite(image)
    out = out.convert("RGB")
    return out if out.size == size else out.resize(size, Image.LANCZOS)


def points(values):
    """Image positions in thousandths of the frame, or None when behind the camera."""
    return [None if v is None else [round(v[0] * 1000), round(v[1] * 1000)] for v in values]


def write_sheets(source, media, prefix, framing, count, quality, stills, metadata_only=False):
    """Write ``<prefix>-<framing>-<n>.webp`` from ``source/f_####.png`` and the
    single frames named in ``stills`` ({frame: file name}). Returns the sheets'
    names and their total size."""
    size = SIZES[framing]
    files = [source / f"f_{i:04d}.png" for i in range(count)]
    missing = [f.name for f in files if not f.exists()]
    if missing:
        raise SystemExit(f"{framing}: {len(missing)} frames missing, first {missing[0]}")
    per_sheet = COLUMNS * ROWS
    sheets, total = [], 0
    for first in range(0, count, per_sheet):
        name = f"{prefix}-{framing}-{first // per_sheet}.webp"
        if not metadata_only:
            sheet = Image.new("RGB", (size[0] * COLUMNS, size[1] * ROWS), BACKDROP)
            for local, path in enumerate(files[first : first + per_sheet]):
                frame = finished(path, size)
                sheet.paste(frame, ((local % COLUMNS) * size[0], (local // COLUMNS) * size[1]))
                if first + local in stills:
                    frame.save(media / stills[first + local], quality=84, method=6)
            sheet.save(media / name, quality=quality, method=6)
        total += (media / name).stat().st_size
        sheets.append(name)
    return sheets, total


def sheet_spec(framing, count, fps, sheets):
    """The fields every sequence's metadata starts with."""
    size = SIZES[framing]
    return {
        "width": size[0],
        "height": size[1],
        "frameCount": count,
        "fps": fps,
        "columns": COLUMNS,
        "rows": ROWS,
        "framesPerSheet": COLUMNS * ROWS,
        "order": "row-major",
        "background": "#%02x%02x%02x" % BACKDROP,
        "sheets": sheets,
    }
