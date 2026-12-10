"""Render the probe sequence: the G1 runs at a 1.34 m wall, time stops as it
jumps, the world model's 48 terrain probes appear on its collision geometry and
reach for the nearest surfaces, the camera closes in on one probe to show what
it measures, and the run then goes on with every probe reading live: up the
wall, across its top, off the far side, through the roll and out.

  blender -b G1_SCENE.blend --python render_probes.py -- RECORD.npz OUT_DIR \
      --framing wide --visor DIR_WITH_VISOR_PY [--draft] [--frames 0:256:8]

Every robot pose, probe position, clearance and normal comes from ``RECORD.npz``
(``capture.py``, which reads them from the project's ``TerrainProbe``). The
marks are drawn over the robot, as on an X-ray, and hidden behind the terrain.

Writes ``OUT_DIR/<framing>/f_####.png`` and ``OUT_DIR/<framing>/timeline.json``.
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
from stage import blur, mix, smooth  # noqa: E402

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

record = np.load(args.record, allow_pickle=True)
origin = record["origin"]
transforms = record["transforms"]
root = record["qpos"][:, :3] - origin
points = record["probe_points"] - origin
radius = record["probe_radius"]
distance = record["probe_distance"]
normal = record["probe_normal"]
features = record["probe_features"]
reach = float(record["probe_reach"])
clearance = distance - radius[None]
fps = float(record["fps"])
count = points.shape[1]
boxes = record["boxes"][record["groups"].astype(bool).any(axis=0)]

# ------------------------------------------------------------------ timeline
STRIDE = 2  # control steps per frame while time runs: 25 fps at 50 Hz
FIRST, FREEZE, LAST = 91, 153, 561  # control steps: opening, the stop, the end
SWING = (301, 420)  # steps over which the camera comes round for the roll-off
SELECTED = 5  # the probe the camera closes in on: a sphere of the left knee
PHASES = (  # frames of each part, in order
    ("approach", (FREEZE - FIRST) // STRIDE + 1),
    ("appear", 22),  # the probes come up, feet first
    ("reach", 18),  # each probe within reach draws its clearance
    ("zoom", 30),  # the camera closes in on one probe
    ("build", 52),  # its sphere, its reach, its clearance, the surface normal
    ("back", 28),  # and out again
    ("climb", (LAST - FREEZE) // STRIDE),
)
starts, total = {}, 0
for name, length in PHASES:
    starts[name] = total
    total += length
frame_count = total
lengths = dict(PHASES)
# The chosen probe has to show what the text says: a vertical face, within reach.
assert abs(normal[FREEZE, SELECTED, 2]) < 0.2 and 0.04 < clearance[FREEZE, SELECTED] < reach


def progress(frame, name):
    """How far through a part the frame is: 0 before it, 1 after."""
    return min(1.0, max(0.0, (frame - starts[name]) / lengths[name]))


def step_of(frame):
    if frame < starts["appear"]:
        return FIRST + STRIDE * frame
    if frame < starts["climb"]:
        return FREEZE
    return min(LAST, FREEZE + STRIDE * (frame - starts["climb"] + 1))


# ------------------------------------------------------------------- scene
scene = bpy.context.scene
robot_parts, head = stage.robot(record["mesh_names"], args.visor)
wall, trim = stage.obstacle(boxes, "Wall")

if args.framing == "wide":
    LENS = 55
    follow = dict(az=-114, el=17, dist=6.6, pool=(8.0, 10.0))
    swung = -76
    orbit = dict(az=-102, el=15, dist=5.4)
    close = dict(az=-110, el=7, dist=1.9)
    follow_height = 0.62
else:
    LENS = 50
    follow = dict(az=-128, el=21, dist=7.4, pool=(6.5, 10.0))
    swung = -98
    orbit = dict(az=-116, el=19, dist=6.2)
    close = dict(az=-112, el=7, dist=1.55)
    follow_height = 0.55

studio = stage.Studio(
    args.framing,
    LENS,
    follow["dist"],
    root[FREEZE, :2],
    [*robot_parts, wall, *head.children],
    draft=args.draft,
    samples=args.samples,
)

# The camera rides with the robot's root, low-passed, and rises with it up the wall.
follow_xy = blur(root[:, :2], 0.35 * fps)
follow_z = blur(root[:, 2], 0.7 * fps) - root[0, 2] + follow_height


def follow_shot(step, more=None):
    shot = dict(follow, target=Vector((*follow_xy[step], follow_z[step])))
    # Behind the robot for the climb, then round to its side for the roll and the landing.
    shot["az"] += (swung - follow["az"]) * smooth((step - SWING[0]) / (SWING[1] - SWING[0]))
    if more:
        shot.update(more)
    return shot


# What the close shot looks at: the gap between the chosen sphere and the wall.
centre = Vector(points[FREEZE, SELECTED])
toward_wall = -Vector(normal[FREEZE, SELECTED])
on_sphere = centre + toward_wall * float(radius[SELECTED])
on_wall = centre + toward_wall * float(distance[FREEZE, SELECTED])
close_shot = dict(
    close,
    target=centre - toward_wall * 0.06 + Vector((0, 0, 0.015)),
    pool=follow["pool"],
    rig=follow["dist"],
)


def shot_of(frame):
    """The camera rides with the robot, turns a little while time stands still,
    closes in on the chosen probe and comes back out."""
    step = step_of(frame)
    out = 1 - smooth(progress(frame, "back"))
    turn = smooth(progress(frame, "appear") * 0.6 + progress(frame, "reach") * 0.4) * out
    near = smooth(progress(frame, "zoom")) * out
    shot = mix(follow_shot(step), follow_shot(step, orbit), turn)
    shot = mix(shot, close_shot, near)
    # The lights stay as they are while the camera moves in. The key stands
    # behind the robot, so the face of the wall it climbs is lit.
    shot["rig"] = follow["dist"]
    shot["key"] = (-0.6, 0.45, 0.9)
    return shot, near


# ---------------------------------------------------------------- the marks
# Drawn in a view layer of their own and laid over the picture: the robot does
# not hide them, the terrain does.
def glow(name, strength):
    """Light of the object's colour; the colour's alpha is how much of it shows."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    nodes.clear()
    info = nodes.new("ShaderNodeObjectInfo")
    light = nodes.new("ShaderNodeEmission")
    light.inputs["Strength"].default_value = strength
    clear = nodes.new("ShaderNodeBsdfTransparent")
    blend = nodes.new("ShaderNodeMixShader")
    out = nodes.new("ShaderNodeOutputMaterial")
    links.new(info.outputs["Color"], light.inputs["Color"])
    links.new(info.outputs["Alpha"], blend.inputs["Fac"])
    links.new(clear.outputs[0], blend.inputs[1])
    links.new(light.outputs[0], blend.inputs[2])
    links.new(blend.outputs[0], out.inputs["Surface"])
    return mat


mark_mat = glow("Mark", 1.15)


def mark(name, data):
    ob = bpy.data.objects.new(name, data)
    stage.collection("Marks").objects.link(ob)
    if not data.materials:
        data.materials.append(mark_mat)
    ob.visible_shadow = ob.visible_diffuse = ob.visible_glossy = False
    ob.color = (1, 1, 1, 0)
    return ob


def primitive(make, name, lift=0.0, **options):
    make(**options)
    ob = bpy.context.object
    data = ob.data
    data.name = name
    bpy.data.objects.remove(ob, do_unlink=True)
    data.transform(Matrix.Translation((0, 0, lift)))
    for polygon in getattr(data, "polygons", ()):
        polygon.use_smooth = True
    return data


ball = primitive(bpy.ops.mesh.primitive_ico_sphere_add, "Ball", subdivisions=3, radius=1)
# A rod from the origin one unit up its own z axis, and an arrowhead on it.
rod = primitive(bpy.ops.mesh.primitive_cylinder_add, "Rod", lift=0.5, vertices=10, radius=1, depth=1)
tip = primitive(bpy.ops.mesh.primitive_cone_add, "Tip", lift=0.5, vertices=14, radius1=1, radius2=0, depth=1)
disc = primitive(bpy.ops.mesh.primitive_cylinder_add, "Disc", vertices=24, radius=1, depth=0.004)


def ring_data(name, major, tube, dashes=0):
    """A circle in the object's xy plane, whole or dashed."""
    data = bpy.data.curves.new(name, "CURVE")
    data.dimensions = "3D"
    data.bevel_depth, data.bevel_resolution = tube, 2
    data.use_fill_caps = True
    pieces = dashes or 1
    for k in range(pieces):
        a0 = 2 * math.pi * k / pieces
        a1 = a0 + 2 * math.pi / pieces * (0.58 if dashes else 1.0)
        angles = np.linspace(a0, a1, 9 if dashes else 97)[: None if dashes else -1]
        spline = data.splines.new("POLY")
        spline.points.add(len(angles) - 1)
        for point, a in zip(spline.points, angles):
            point.co = (major * math.cos(a), major * math.sin(a), 0, 1)
        spline.use_cyclic_u = not dashes
    data.materials.append(mark_mat)
    return data


IDLE = (0.5, 0.56, 0.56)  # a probe with nothing in reach
NEAR = (0.5, 0.82, 0.06)  # one that reads a surface: the stage's lime
PICK = (1.0, 0.42, 0.06)  # the chosen probe and its clearance
SURF = (0.25, 0.6, 1.0)  # the surface normal
REACH = (0.55, 0.95, 0.85)  # the reach
dots = [mark(f"Probe {k:02d}", ball) for k in range(count)]
lines = [mark(f"Clearance {k:02d}", rod) for k in range(count)]
touches = [mark(f"Touch {k:02d}", disc) for k in range(count)]
sphere = mark("Collision sphere", ball)
sphere_ring = mark("Collision sphere outline", ring_data("Outline", float(radius[SELECTED]), 0.0016))
reach_ring = mark("Reach", ring_data("Reach", float(radius[SELECTED]) + reach, 0.0013, dashes=44))
reach_line, reach_tip = mark("Reach line", rod), mark("Reach tip", tip)
gap_line = mark("Clearance line", rod)
gap_ends = [mark(f"Clearance end {i}", rod) for i in range(2)]
gap_guides = [mark(f"Clearance guide {i}", rod) for i in range(2)]
arrow_line, arrow_tip = mark("Normal line", rod), mark("Normal tip", tip)
surface_ring = mark("Nearest surface point", ring_data("Surface point", 0.017, 0.0014))
surface_dot = mark("Nearest surface", disc)

order = np.argsort(np.argsort(points[FREEZE, :, 2])) / (count - 1)  # feet first


def span(ob, a, b, width, color, alpha):
    """Lay a rod or a cone from ``a`` to ``b``."""
    a, b = Vector(a), Vector(b)
    along = b - a
    ob.hide_render = alpha <= 0.004 or along.length < 1e-5
    if ob.hide_render:
        return
    ob.location = a
    ob.rotation_euler = along.to_track_quat("Z", "Y").to_euler()
    ob.scale = (width, width, along.length)
    ob.color = (*color, alpha)


def spot(ob, at, size, color, alpha, facing=None):
    ob.hide_render = alpha <= 0.004 or size <= 1e-6
    if ob.hide_render:
        return
    ob.location = Vector(at)
    ob.scale = (size, size, size)
    if facing is not None:
        ob.rotation_euler = Vector(facing).to_track_quat("Z", "Y").to_euler()
    ob.color = (*color, alpha)


# The robot turns to glass in the close shot, so the sphere inside the knee shows.
ghost_values = []
for mat in {slot.material for ob in [*robot_parts, *head.children] for slot in ob.material_slots}:
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    out = next(n for n in nodes if n.type == "OUTPUT_MATERIAL")
    surface = out.inputs["Surface"].links[0].from_socket
    value = nodes.new("ShaderNodeValue")
    blend = nodes.new("ShaderNodeMixShader")
    links.new(value.outputs[0], blend.inputs["Fac"])
    links.new(surface, blend.inputs[1])
    links.new(nodes.new("ShaderNodeBsdfTransparent").outputs[0], blend.inputs[2])
    links.new(blend.outputs[0], out.inputs["Surface"])
    ghost_values.append(value)

# Two view layers, laid one over the other.
main = scene.view_layers[0]
main.layer_collection.children["Marks"].exclude = True
over = scene.view_layers.new("Marks")
over.layer_collection.children["Robot"].exclude = True
over.layer_collection.children["Terrain"].holdout = True
over.samples = 24
scene.use_nodes = True
tree = scene.node_tree
tree.nodes.clear()
picture = tree.nodes.new("CompositorNodeRLayers")
picture.layer = main.name
marks = tree.nodes.new("CompositorNodeRLayers")
marks.layer = over.name
halo = tree.nodes.new("CompositorNodeGlare")
halo.glare_type, halo.quality, halo.size, halo.mix = "FOG_GLOW", "HIGH", 6, -0.72
tree.links.new(marks.outputs["Image"], halo.inputs[0])
lay = tree.nodes.new("CompositorNodeAlphaOver")
tree.links.new(picture.outputs["Image"], lay.inputs[1])
tree.links.new(halo.outputs[0], lay.inputs[2])
tree.links.new(lay.outputs[0], tree.nodes.new("CompositorNodeComposite").inputs[0])


def apply(frame):
    step = step_of(frame)
    shot, near = shot_of(frame)
    stage.pose(robot_parts, transforms[step])
    right, toward, away = studio.aim(shot)
    trim.data.bevel_depth = max(0.003, 0.00055 * shot["dist"])
    bpy.context.view_layer.update()
    camera_up = studio.camera.matrix_world.to_3x3().col[1]
    for value in ghost_values:
        value.outputs[0].default_value = 0.62 * near

    shown = progress(frame, "appear")
    grown = smooth(progress(frame, "reach"))
    dot_size = 0.0023 * shot["dist"] + 0.0035
    line_width = 0.00062 * shot["dist"] + 0.0006
    active = 0
    for k in range(count):
        p, n = Vector(points[step, k]), Vector(normal[step, k])
        c = float(clearance[step, k])
        seen = smooth((shown * 1.5 - order[k]) / 0.5) if frame >= starts["appear"] else 0.0
        within = c < reach
        active += within
        # As in the model's features, a surface counts for more the nearer it is.
        weight = min(1.0, max(0.0, 1 - c / reach)) if within else 0.0
        lit = weight**0.5 * grown
        chosen = k == SELECTED and near > 0
        color = tuple(i + (j - i) * lit for i, j in zip(IDLE, NEAR))
        if chosen:
            color = tuple(i + (j - i) * near for i, j in zip(color, PICK))
        pop = seen * (1 + 0.4 * math.sin(math.pi * seen))
        spot(dots[k], p, dot_size * pop * (1 + 0.3 * lit), color, seen * (0.7 + 0.3 * lit))
        start = p - n * float(radius[k])
        end = p - n * float(distance[step, k])
        fade = 1 - 0.75 * near if not chosen else 1 - near
        span(lines[k], start, start + (end - start) * grown, line_width, NEAR, lit * 0.9 * fade if c > 0.004 else 0.0)
        touch = max(0.0, 1 - max(c, 0.0) / 0.012) * grown
        spot(touches[k], end + n * 0.003, 0.0034 * shot["dist"] + 0.005, (0.85, 1.0, 0.45), 0.9 * touch * (1 - near), n)

    # The close shot's drawing of one probe.
    built = frame - starts["build"]
    gone = 1 - smooth(progress(frame, "back"))
    stage_of = lambda first, length: smooth((built - first) / length) * gone if near > 0 else 0.0  # noqa: E731
    outline, around, gap, arrow = stage_of(0, 10), stage_of(9, 13), stage_of(21, 13), stage_of(33, 11)
    spot(sphere, centre, float(radius[SELECTED]), PICK, 0.16 * outline)
    spot(sphere_ring, centre, outline, PICK, outline, away)
    spot(reach_ring, centre, around, REACH, 0.85 * around, away)
    # The reach is measured from the sphere's surface, up and away from the wall.
    outward = (-toward_wall * math.cos(math.radians(38)) + camera_up * math.sin(math.radians(38))).normalized()
    reach_a = centre + outward * float(radius[SELECTED])
    reach_b = centre + outward * (float(radius[SELECTED]) + reach)
    span(reach_line, reach_a, reach_a + (reach_b - reach_a) * around * 0.93, 0.0014, REACH, around)
    span(reach_tip, reach_a + (reach_b - reach_a) * 0.93, reach_b, 0.007, REACH, around)
    # The clearance is drawn beside the gap it measures, the normal on its other side.
    aside = toward_wall.cross(away).normalized()
    aside = aside if aside.dot(camera_up) < 0 else -aside
    a, b = on_sphere + aside * 0.05, on_wall + aside * 0.05
    span(gap_line, a, a + (b - a) * gap, 0.0019, PICK, gap)
    for end, at, foot in zip(gap_ends, (a, a + (b - a) * gap), (on_sphere, on_wall)):
        span(end, at - aside * 0.014, at + aside * 0.014, 0.0015, PICK, gap)
    for guide, foot, at in zip(gap_guides, (on_sphere, on_wall), (a, b)):
        span(guide, foot + aside * 0.006, at, 0.0007, PICK, 0.55 * gap)
    # The nearest point of the surface, and the normal standing on it.
    spot(surface_ring, on_wall - toward_wall * 0.002, gap, SURF, gap, -toward_wall)
    spot(surface_dot, on_wall - toward_wall * 0.002, 0.006 * gap, SURF, gap, -toward_wall)
    base = on_wall - aside * 0.062 - toward_wall * 0.002
    head_at = base - toward_wall * 0.07 * arrow
    span(arrow_line, base, head_at, 0.0021, SURF, arrow)
    span(arrow_tip, head_at, head_at - toward_wall * 0.028, 0.0085, SURF, arrow)
    bpy.context.view_layer.update()

    project = studio.project
    return {
        "step": int(step),
        "close": round(near, 3),
        "shown": round(smooth(shown), 3),
        "active": int(active),
        "parts": [round(v, 3) for v in (outline, around, gap, arrow)],
        "probe": project(centre),
        "reach": project(reach_a + (reach_b - reach_a) * 0.55 + camera_up * 0.03),
        "gap": project((a + b) / 2 + aside * 0.035),
        "normal": project(head_at - toward_wall * 0.03 - aside * 0.035),
        "head": project((root[step, 0], root[step, 1], root[step, 2] + 0.66)),
    }


first, last, every = 0, frame_count, 1
if args.frames:
    parts = [int(p) for p in args.frames.split(":")]
    first, last = parts[0], parts[1]
    every = parts[2] if len(parts) > 2 else 1
out = args.out / args.framing
out.mkdir(parents=True, exist_ok=True)
timeline = []
for frame in range(frame_count):
    timeline.append(apply(frame))
    if args.anchors_only or frame < first or frame >= last or (frame - first) % every:
        continue
    scene.render.filepath = str(out / f"f_{frame:04d}.png")
    bpy.ops.render.render(write_still=True)
    print(f"[probes] frame {frame} step {timeline[-1]['step']}", flush=True)

k = SELECTED
(out / "timeline.json").write_text(
    json.dumps(
        {
            "width": studio.width,
            "height": studio.height,
            "frameCount": frame_count,
            "fps": fps / STRIDE,
            "stride": STRIDE,
            "steps": {"first": FIRST, "freeze": FREEZE, "last": LAST},
            "phases": [{"name": name, "frame": starts[name], "frames": length} for name, length in PHASES],
            "probes": int(count),
            "reachMeters": reach,
            "selected": {
                "index": int(k),
                "body": str(record["probe_bodies"][k]),
                "radiusMeters": round(float(radius[k]), 4),
                "clearanceMeters": round(float(clearance[FREEZE, k]), 4),
                "normal": [round(float(v), 3) for v in normal[FREEZE, k]],
                "features": [round(float(features[FREEZE, k]), 3)]
                + [round(float(v), 3) for v in features[FREEZE, count + 3 * k : count + 3 * k + 3]],
            },
            "frames": timeline,
        }
    )
)
print("[probes] wrote", out / "timeline.json", "frames", frame_count, flush=True)
