"""Draw measured edges onto the held Blender frame using Chrome's SVG renderer."""
import base64
import json
import math
from pathlib import Path
import sys

from playwright.sync_api import sync_playwright


def ease(t):
    t = min(1, max(0, t))
    return t * t * (3 - 2 * t)


def dimension(edge, value, vertical, time):
    (x, y), (x2, y2) = edge
    dx, dy = x2 - x, y2 - y
    length = math.hypot(dx, dy)
    # Normals point outside the silhouette, including on the tilted vertical.
    sign = -1 if vertical else 1
    nx, ny = sign * dy / length, -sign * dx / length
    px, py = x + 38 * nx, y + 38 * ny
    qx, qy = x2 + 38 * nx, y2 + 38 * ny
    label_dx = math.copysign(22, nx) if vertical else 60 * nx
    tx = (px + qx) / 2 + label_dx
    ty = (py + qy) / 2 + (0 if vertical else 60 * ny)
    anchor = ("start" if nx > 0 else "end") if vertical else "middle"
    number = "40" if value == 40 else f"{value:.1f}"
    progress = ease(time / 8)
    label = ease((time - 3) / 7)
    ticks = "".join(
        f'<path d="M{a+9*nx} {b+9*ny} l{39*nx} {39*ny}"/>'
        for a, b in edge
    )
    return f"""
    <g opacity="{ease(time/4)}">
      <g stroke="#ebefda" stroke-width="2" opacity=".78">{ticks}</g>
      <path d="M{px} {py} L{qx} {qy}" stroke="#eff7c8" stroke-width="3"
            pathLength="1" stroke-dasharray="{progress} 2"/>
      <circle fill="#dced85" cx="{px}" cy="{py}" r="6"/>
      <circle fill="#dced85" cx="{qx}" cy="{qy}" r="{6 * progress}"/>
      <text x="{tx}" y="{ty+14}" opacity="{label}" text-anchor="{anchor}"
            font-size="46" font-weight="650" letter-spacing="-1">{number}<tspan
            font-size="31" font-weight="550" dx="7">cm</tspan></text>
    </g>"""


def gap_dimension(edge, value, time):
    """Lift a double arrow above the facing top corners of the platforms."""
    (x, y), (x2, y2) = edge
    rise = 133
    length = math.hypot(x2 - x, y2 - y)
    angle = math.degrees(math.atan2(y2 - y, x2 - x))
    span = length / 2 * ease(time / 8)
    mid_x, mid_y = (x + x2) / 2, (y + y2) / 2 - rise
    return f"""
    <g fill="#e1f68c" opacity="{ease(time / 4)}">
      <path d="M{x} {y-5} v{-rise-6} M{x2} {y2-5} v{-rise-6}"
            stroke="#e1f68c" stroke-width="2.6" stroke-dasharray="7 6"/>
      <g transform="translate({mid_x} {mid_y}) rotate({angle})">
        <path d="M{-span} 0 H{span}" stroke="#e1f68c" stroke-width="4"/>
        <path d="M{-span} 0 l16 -9 v18 Z M{span} 0 l-16 -9 v18 Z"
              opacity="{ease((time - 2) / 3)}"/>
      </g>
      <text x="{mid_x}" y="{mid_y-43}" text-anchor="middle" font-size="49"
            font-weight="700" letter-spacing="-1" opacity="{ease((time-4)/7)}">{value:g} cm gap</text>
    </g>"""


def draw(page, folder, name):
    data = json.loads((folder / f"{name}.json").read_text())
    image = base64.b64encode((folder / f"{name}-035.png").read_bytes()).decode()
    page.set_content(f"""<!doctype html><style>
        body {{ margin:0; font-family:-apple-system,BlinkMacSystemFont,sans-serif }}
        img, svg {{ position:absolute; width:100%; height:100%; inset:0 }}
        svg {{ filter:drop-shadow(0 2px 4px #000000aa) }}
        text {{ paint-order:stroke; stroke:#0d10085c; stroke-width:2 }}
        </style><img src="data:image/png;base64,{image}">
        <svg viewBox="0 0 1440 810" fill="white"></svg>""")
    page.evaluate("document.images[0].decode()")
    # 45 frames at 30 fps. Reuse the static centre of the hold during packing.
    for i in [*range(14), *range(39, 45)]:
        drawing = "".join(
            dimension(data[key], value, key == "height", i + 1 - 2 * j)
            for j, (key, value) in enumerate(zip(("along", "across", "height"), data["cm"]))
        )
        if "gap" in data:
            drawing += gap_dimension(data["gap"], data["gap_cm"], i + 1)
        page.evaluate("""([svg,alpha]) => {
            const layer = document.querySelector('svg');
            layer.innerHTML = svg;
            layer.style.opacity = alpha;
        }""", [drawing, ease((45 - i)/7)])
        page.screenshot(path=folder / f"{name}-label-{i:02d}.png")


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(viewport={"width": 1280, "height": 720})
        for name in sys.argv[2:] or ("dash", "gap", "step", "climb"):
            draw(page, folder, name)
        browser.close()
