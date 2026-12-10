"""Render the course sequence: three obstacles line up, the generator's route
grows and each obstacle settles on it, then the recorded rollout plays.

  blender -b G1_SCENE.blend --python render.py -- RECORD.npz OUT_DIR \
      --framing wide --visor DIR_WITH_VISOR_PY [--draft] [--frames 0:644:8]

``G1_SCENE.blend`` supplies only the G1's visual meshes (the paper's
``parkour_pipeline/dash_vault.blend``); everything else is built here. Every
robot pose and every final obstacle pose comes from ``RECORD.npz`` (see
``capture.py``). The flight of the obstacles from the line-up to their places is
drawn for the viewer and is not part of the recorded run.

Writes ``OUT_DIR/<framing>/f_####.png`` (transparent outside the lit floor) and
``OUT_DIR/<framing>/timeline.json`` with, for every frame, the recorded control
step and where each label anchor falls in the image.
"""

import argparse
import json
import math
import sys
from pathlib import Path

import bmesh
import bpy
import numpy as np
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Matrix, Vector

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
sys.path.insert(0, str(args.visor))
from visor import visor_parts  # noqa: E402

# ------------------------------------------------------------------ timeline
LINEUP = 10  # frames the line-up holds before anything moves
INTRO = 80  # frames before the rollout: line-up, then the build
STRIDE = 2  # control steps per rollout frame: 25 fps at 50 Hz
FLIGHT = 26  # frames an obstacle takes from the line-up to its place

record = np.load(args.record, allow_pickle=True)
transforms = record["transforms"]
qpos = record["qpos"]
steps_total = len(qpos)
rollout_frames = math.ceil(steps_total / STRIDE)
frame_count = INTRO + rollout_frames
events = json.loads(str(record["events"]))
boxes = record["boxes"]
groups = record["groups"].astype(bool)
reference = record["reference_root"]
command = record["reference_command"].argmax(axis=1)
fps = float(record["fps"])
root = qpos[:, :3] - record["origin"]

SIZES = {"wide": (1440, 810), "tall": (810, 1080)}
width, height = SIZES[args.framing]


def smooth(t):
    t = min(1.0, max(0.0, t))
    return t * t * t * (t * (6 * t - 15) + 10)


def blur(values, sigma):
    """Gaussian low-pass along the first axis, edges held."""
    radius = int(3 * sigma)
    kernel = np.exp(-0.5 * (np.arange(-radius, radius + 1) / sigma) ** 2)
    kernel /= kernel.sum()
    padded = np.concatenate((np.repeat(values[:1], radius, 0), values, np.repeat(values[-1:], radius, 0)))
    if values.ndim == 1:
        return np.convolve(padded, kernel, mode="valid")
    return np.stack([np.convolve(padded[:, k], kernel, mode="valid") for k in range(values.shape[1])], 1)


def arclength(points):
    return np.concatenate(([0.0], np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))))


route_xy = reference[:, :2]
route_s = arclength(route_xy)

# Where the course lies on the ground.
used = boxes[groups.any(axis=0)]
low = np.minimum(route_xy.min(0), used[:, :2].min(0) - 0.8)
high = np.maximum(route_xy.max(0), used[:, :2].max(0) + 0.8)
centre = (low + high) / 2

# ------------------------------------------------------------------- scene
scene = bpy.context.scene
robot_parts = [bpy.data.objects[str(n)] for n in record["mesh_names"]]
keep = set(robot_parts)
for ob in list(scene.objects):
    if ob not in keep:
        bpy.data.objects.remove(ob, do_unlink=True)
for ob in robot_parts:
    ob.animation_data_clear()
    ob.parent = None
    ob.hide_render = False


def material(name, color, metal=0.0, rough=0.45, emission=None, strength=0.0, coat=0.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    node = mat.node_tree.nodes["Principled BSDF"]
    node.inputs["Base Color"].default_value = (*color, 1)
    node.inputs["Metallic"].default_value = metal
    node.inputs["Roughness"].default_value = rough
    node.inputs["Coat Weight"].default_value = coat
    node.inputs["Coat Roughness"].default_value = 0.08
    if emission is not None:
        node.inputs["Emission Color"].default_value = (*emission, 1)
        node.inputs["Emission Strength"].default_value = strength
    return mat


def finish_actuators(mat):
    # The knee motor and elbow motor cap sit inside the thigh and upper-arm
    # meshes as disconnected islands; these vertices belong to them.
    seeds = {
        "left_hip_yaw_link": 2398,
        "right_hip_yaw_link": 2398,
        "left_shoulder_yaw_link": 1514,
        "right_shoulder_yaw_link": 1513,
    }
    for name, seed in seeds.items():
        mesh = bpy.data.objects[name].data
        slot = len(mesh.materials)
        mesh.materials.append(mat)
        bm = bmesh.new()
        bm.from_mesh(mesh)
        bm.verts.ensure_lookup_table()
        queue = [bm.verts[seed]]
        visited = set(queue)
        while queue:
            vertex = queue.pop()
            for face in vertex.link_faces:
                face.material_index = slot
            for edge in vertex.link_edges:
                other = edge.other_vert(vertex)
                if other not in visited:
                    visited.add(other)
                    queue.append(other)
        bm.to_mesh(mesh)
        bm.free()


# The stage follows the motion library's renders: a glossy white G1 on a
# charcoal floor with a fine grid, dark obstacles whose top edges carry a lime
# inlay, and a lime light low on one side.
LIME = "#c6d660"
shell = material("G1 shell", (0.86, 0.87, 0.88), 0.42, 0.17, coat=0.6)
joints = material("G1 joints", (0.009, 0.011, 0.014), 0.18, 0.37)
for ob in robot_parts:
    name = ob.name
    dark = name in ("pelvis", "head_link", "logo_link") or any(
        s in name for s in ("hip_pitch", "ankle_roll", "rubber_hand")
    )
    ob.data.materials.clear()
    ob.data.materials.append(joints if dark else shell)
finish_actuators(material("G1 motor housings", (0.035, 0.038, 0.042), 0.48, 0.29))
glass = material("G1 visor", (0.005, 0.009, 0.018), 0.18, 0.22)
led = material("G1 face light", (0.01, 0.3, 0.6), 0.05, 0.24, (0.02, 0.5, 1.0), 2.6)
head = bpy.data.objects["head_link"]
for detail in visor_parts(head.data, glass, led):
    trim = bpy.data.objects.new(detail.name, detail)
    scene.collection.objects.link(trim)
    trim.parent = head


def matrix(t):
    return Matrix(np.vstack((t, [0, 0, 0, 1])).tolist())


def pose_robot(step):
    for ob, t in zip(robot_parts, transforms[step]):
        ob.matrix_world = matrix(t)


# Obstacles: one mesh per obstacle, in the frame of its first box.
PALETTE = (LIME, LIME, LIME)
NAMES = ("Dash vault", "Speed vault", "Low climb")
stone = material("Obstacle", (0.05, 0.058, 0.05), 0.2, 0.42)
inlay_mat = material("Inlay", (0.02, 0.025, 0.01), 0, 0.5, (0.52, 0.72, 0.1), 3.4)


def top_outline(mesh):
    """The outline of the mesh's top face, counter-clockwise from above."""
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.dissolve_limit(bm, angle_limit=math.radians(1), verts=bm.verts, edges=bm.edges)
    top = max(v.co.z for v in bm.verts)
    faces = [f for f in bm.faces if f.normal.z > 0.99 and abs(f.calc_center_median().z - top) < 1e-4]
    assert len(faces) == 1, len(faces)
    points = [v.co.copy() for v in faces[0].verts]
    bm.free()
    area = sum(a.x * b.y - b.x * a.y for a, b in zip(points, points[1:] + points[:1]))
    return points if area > 0 else points[::-1]


def inlay(parent):
    """A lit line set in from the top edge, and short ticks down each side."""
    points = top_outline(parent.data)
    count = len(points)
    edges = [(points[i], points[(i + 1) % count]) for i in range(count)]
    inward = [Vector((-(b - a).y, (b - a).x, 0)).normalized() for a, b in edges]
    data = bpy.data.curves.new(parent.name + " inlay", "CURVE")
    data.dimensions = "3D"
    data.bevel_depth, data.bevel_resolution = 0.003, 2
    data.use_fill_caps = True

    def line(coords, closed):
        spline = data.splines.new("POLY")
        spline.points.add(len(coords) - 1)
        for point, co in zip(spline.points, coords):
            point.co = (*co, 1)
        spline.use_cyclic_u = closed

    ring = []
    for i, point in enumerate(points):
        before, after = inward[i - 1], inward[i]
        ring.append(point + (before + after) / (1 + before.dot(after)) * 0.02 + Vector((0, 0, 0.0015)))
    line(ring, True)
    for (a, b), normal in zip(edges, inward):
        along = b - a
        if along.length < 0.35:
            continue
        for at in (a + along.normalized() * 0.09, b - along.normalized() * 0.09):
            face = at - normal * 0.0025
            line([face - Vector((0, 0, 0.035)), face - Vector((0, 0, 0.125))], False)
    data.materials.append(inlay_mat)
    ob = bpy.data.objects.new(data.name, data)
    scene.collection.objects.link(ob)
    ob.parent = parent
    ob.visible_shadow = False
    return ob


def cube(box):
    bpy.ops.mesh.primitive_cube_add(size=1, location=box[:3])
    ob = bpy.context.object
    ob.dimensions = box[7:]
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    ob.rotation_mode = "QUATERNION"
    ob.rotation_quaternion = box[3:7]
    return ob


obstacles = []
for k, group in enumerate(groups):
    first, *others = [cube(b) for b in boxes[group]]
    bpy.context.view_layer.update()
    for other in others:
        # The matcher builds the platform from two overlapping boxes.
        mod = first.modifiers.new("Join", "BOOLEAN")
        mod.operation, mod.solver, mod.object = "UNION", "EXACT", other
        bpy.context.view_layer.objects.active = first
        bpy.ops.object.modifier_apply(modifier=mod.name)
        bpy.data.objects.remove(other, do_unlink=True)
    first.name = NAMES[k]
    trim = inlay(first)
    bevel = first.modifiers.new("Edges", "BEVEL")
    bevel.width, bevel.segments = 0.006, 3
    first.modifiers.new("Normals", "WEIGHTED_NORMAL")
    first.data.materials.append(stone)
    bpy.context.view_layer.update()
    corners = [first.matrix_world @ Vector(c) for c in first.bound_box]
    obstacles.append(
        {
            "object": first,
            "inlay": trim,
            "final": first.matrix_world.copy(),
            "top": max(c.z for c in corners),
            "middle": sum((Vector((c.x, c.y, 0)) for c in corners), Vector()) / 8,
        }
    )

# ------------------------------------------------------------------ framing
# A shot is where the camera looks, from which side, how high and how far, and
# the ellipse of floor that is lit (along and across the camera's right axis).
# Azimuth is the bearing of the camera from its target, measured from +x.
if args.framing == "wide":
    LENS = 55
    lineup_at = Vector((centre[0] + 0.2, centre[1], 0))
    lineup_axis = Vector((0, 1, 0))
    lineup_yaw = math.radians(118)
    shots = {
        "lineup": dict(target=lineup_at + Vector((0, 0, 0.3)), az=-12, el=22, dist=11.6, pool=(9.5, 9.0)),
        "overview": dict(target=Vector((centre[0], centre[1], 0)), az=-4, el=41, dist=32.5, pool=(17.5, 13.0)),
    }
    follow = dict(az=6, el=23, dist=6.7, pool=(7.5, 10.0))
    follow_turn, follow_height = 0.35, 0.52
else:
    LENS = 50
    lineup_at = Vector((centre[0], centre[1] - 0.5, 0))
    lineup_axis = Vector((0, 1, 0))
    lineup_yaw = math.radians(14)
    shots = {
        "lineup": dict(target=lineup_at + Vector((0, 0, 0.3)), az=-90, el=37, dist=10.4, pool=(6.5, 9.0)),
        "overview": dict(target=Vector((centre[0], centre[1], 0)), az=-95, el=54, dist=31.0, pool=(11.0, 17.0)),
    }
    follow = dict(az=-44, el=26, dist=6.8, pool=(6.0, 10.0))
    follow_turn, follow_height = 0.5, 0.56

# Line the obstacles up along ``lineup_axis`` with equal gaps between them.
GAP = 0.95
spans = []
for ob in obstacles:
    turn = Matrix.Rotation(lineup_yaw, 4, "Z")
    local = [turn @ Vector(c) for c in ob["object"].bound_box]
    along = [c.dot(lineup_axis) for c in local]
    spans.append((min(along), max(along)))
total = sum(hi - lo for lo, hi in spans) + GAP * (len(spans) - 1)
cursor = -total / 2
for ob, (lo, hi) in zip(obstacles, spans):
    place = lineup_at + lineup_axis * (cursor - lo)
    cursor += hi - lo + GAP
    ob["lineup"] = Matrix.Translation((place.x, place.y, ob["final"].translation.z)) @ Matrix.Rotation(
        lineup_yaw, 4, "Z"
    )

# Follow target: the robot's root, low-passed so the camera glides.
follow_xy = blur(root[:, :2], 0.45 * fps)
follow_z = blur(root[:, 2], 1.1 * fps) - root[0, 2] + follow_height
velocity = np.gradient(blur(root[:, :2], 1.6 * fps), axis=0)
heading = np.unwrap(np.arctan2(velocity[:, 1], velocity[:, 0]))
speed = np.linalg.norm(velocity, axis=1) * fps
# Hold the heading where the robot barely moves, then low-pass it again.
moving = speed > 0.25
last = heading[np.flatnonzero(moving)[0]]
for i in range(steps_total):
    if moving[i]:
        last = heading[i]
    heading[i] = last
heading = blur(heading, 1.8 * fps)
mean_heading = math.atan2(*(route_xy[-1] - route_xy[0])[::-1])


def follow_shot(step):
    turn = follow_turn * math.degrees(heading[step] - mean_heading)
    return dict(
        target=Vector((*follow_xy[step], follow_z[step])),
        az=follow["az"] + turn,
        el=follow["el"],
        dist=follow["dist"],
        pool=follow["pool"],
    )


def mix(a, b, w):
    return {
        "target": a["target"].lerp(b["target"], w),
        "az": a["az"] + (b["az"] - a["az"]) * w,
        "el": a["el"] + (b["el"] - a["el"]) * w,
        # Distances blend in log space so that a pull-back has an even pace.
        "dist": math.exp(math.log(a["dist"]) + (math.log(b["dist"]) - math.log(a["dist"])) * w),
        "pool": tuple(math.exp(math.log(p) + (math.log(q) - math.log(p)) * w) for p, q in zip(a["pool"], b["pool"])),
    }


# The build: the route grows from frame ROUTE0 to ROUTE1, and each obstacle
# lands as the route reaches the point where the reference comes over it.
ROUTE0, ROUTE1 = LINEUP + 16, INTRO - 12
PULL0, PULL1 = LINEUP - 2, INTRO - 32
# Camera moves of the rollout, in control steps.
PUSH0, PUSH1 = 0, 96
BACK0, BACK1 = events[-1]["crossed"] + 24, steps_total - 24


def route_fraction(frame):
    return smooth((frame - ROUTE0) / (ROUTE1 - ROUTE0)) if frame < INTRO else 1.0


landing = []
for event in events:
    fraction = route_s[event["reference_first"]] / route_s[-1]
    frame = next(f for f in range(INTRO) if route_fraction(f) >= fraction)
    landing.append(frame)


def state(frame):
    """Everything that depends on the output frame."""
    if frame < INTRO:
        step = 0
        overview = smooth((frame - PULL0) / (PULL1 - PULL0))
        lineup = 1 - overview
        shot = mix(shots["lineup"], shots["overview"], overview)
    else:
        step = min(steps_total - 1, (frame - INTRO) * STRIDE)
        push = smooth((step - PUSH0) / (PUSH1 - PUSH0))
        back = smooth((step - BACK0) / (BACK1 - BACK0))
        overview, lineup = 1 - push * (1 - back), 0.0
        shot = mix(shots["overview"], follow_shot(step), push)
        shot = mix(shot, shots["overview"], back)
    flights = [smooth((frame - (land - FLIGHT)) / FLIGHT) for land in landing]
    return dict(
        step=step,
        shot=shot,
        overview=overview,
        lineup=lineup,
        route=route_fraction(frame),
        flights=flights,
    )


# ---------------------------------------------------------------- the stage
def curve(name, xy, z, radius, mat):
    data = bpy.data.curves.new(name, "CURVE")
    data.dimensions = "3D"
    data.bevel_depth, data.bevel_resolution = radius, 2
    data.use_fill_caps = True
    data.bevel_factor_mapping_start = data.bevel_factor_mapping_end = "SPLINE"
    spline = data.splines.new("POLY")
    spline.points.add(len(xy) - 1)
    co = np.column_stack((xy, np.full(len(xy), z), np.ones(len(xy))))
    spline.points.foreach_set("co", co.ravel())
    data.materials.append(mat)
    ob = bpy.data.objects.new(name, data)
    scene.collection.objects.link(ob)
    # A drawn line: it casts no shadow and no light of its own on the stage.
    ob.visible_shadow = ob.visible_diffuse = ob.visible_glossy = False
    return ob


def circle(radius, count=120):
    angles = np.linspace(0, 2 * math.pi, count, endpoint=False)
    return np.column_stack((np.cos(angles), np.sin(angles))) * radius


def decimate(points, spacing=0.04):
    s = arclength(points)
    keep = [0]
    for i in range(1, len(points)):
        if s[i] - s[keep[-1]] >= spacing:
            keep.append(i)
    return points[keep]


route_mat = material("Route", (0.02, 0.025, 0.01), 0, 0.6, (0.52, 0.72, 0.1), 1.1)
route = curve("Route", decimate(route_xy), 0.003, 0.01, route_mat)
start_ring = curve("Start", circle(0.3) + route_xy[0], 0.003, 0.01, route_mat)
start_ring.data.splines[0].use_cyclic_u = True
# A clip is complete when the robot ends within 0.5 m of the reference's end.
finish_ring = curve("Finish", circle(0.5) + route_xy[-1], 0.003, 0.01, route_mat)
finish_ring.data.splines[0].use_cyclic_u = True
LINE = 0.00072  # half-width of the drawn lines, per metre from the camera

bpy.ops.mesh.primitive_plane_add(size=600, location=(centre[0], centre[1], 0))
floor = bpy.context.object
floor.name = "Floor"
focus = bpy.data.objects.new("Lit floor", None)
scene.collection.objects.link(focus)

floor_mat = bpy.data.materials.new("Stage floor")
floor_mat.use_nodes = True
tree = floor_mat.node_tree
nodes, links = tree.nodes, tree.links
bsdf = nodes["Principled BSDF"]
bsdf.inputs["Roughness"].default_value = 0.44
bsdf.inputs["Metallic"].default_value = 0.0
bsdf.inputs["Specular IOR Level"].default_value = 0.3
world_xyz = nodes.new("ShaderNodeNewGeometry")
split = nodes.new("ShaderNodeSeparateXYZ")
links.new(world_xyz.outputs["Position"], split.inputs[0])


def math_node(op, a, b=None, clamp=False):
    node = nodes.new("ShaderNodeMath")
    node.operation, node.use_clamp = op, clamp
    for socket, value in zip(node.inputs, (a, b)):
        if value is None:
            continue
        if isinstance(value, (int, float)):
            socket.default_value = value
        else:
            links.new(value, socket)
    return node.outputs[0]


# Both are set for every frame: the grid's line width, which follows the
# camera's distance, and how far the half-metre grid has given way to metres.
line_width = nodes.new("ShaderNodeValue")
grid_coarse = nodes.new("ShaderNodeValue")


def grid_lines(axis, period):
    """1 on a line every ``period`` metres along ``axis``."""
    scaled = math_node("DIVIDE", split.outputs[axis], period)
    fract = math_node("FRACT", scaled)
    centred = math_node("ABSOLUTE", math_node("SUBTRACT", fract, 0.5))
    edge = math_node("SUBTRACT", 0.5, math_node("DIVIDE", line_width.outputs[0], period))
    return math_node("GREATER_THAN", centred, edge)


def grid(period):
    return math_node("MAXIMUM", grid_lines("X", period), grid_lines("Y", period))


fine = math_node("MULTIPLY", grid(0.5), math_node("SUBTRACT", 1.0, grid_coarse.outputs[0]))
lines = math_node("MAXIMUM", fine, grid(1.0), clamp=True)
base = nodes.new("ShaderNodeMixRGB")
base.inputs[1].default_value = (0.058, 0.064, 0.061, 1)
base.inputs[2].default_value = (0.12, 0.132, 0.126, 1)
links.new(lines, base.inputs[0])
links.new(base.outputs[0], bsdf.inputs["Base Color"])
# The floor is lit inside an ellipse that follows the camera and is clear
# outside it, so every frame falls away to the page's black.
pool = nodes.new("ShaderNodeTexCoord")
pool.object = focus
radius = nodes.new("ShaderNodeVectorMath")
radius.operation = "LENGTH"
links.new(pool.outputs["Object"], radius.inputs[0])
fade = nodes.new("ShaderNodeMapRange")
fade.interpolation_type = "SMOOTHERSTEP"
fade.inputs["From Min"].default_value = 0.06
fade.inputs["From Max"].default_value = 1.0
fade.inputs["To Min"].default_value = 1.0
fade.inputs["To Max"].default_value = 0.0
links.new(radius.outputs["Value"], fade.inputs["Value"])
clear = nodes.new("ShaderNodeBsdfTransparent")
blend = nodes.new("ShaderNodeMixShader")
links.new(fade.outputs["Result"], blend.inputs["Fac"])
links.new(clear.outputs[0], blend.inputs[1])
links.new(bsdf.outputs[0], blend.inputs[2])
links.new(blend.outputs[0], nodes["Material Output"].inputs["Surface"])
floor.data.materials.append(floor_mat)

# Soft light from overhead, a key for the shadows, and a cool rim from behind.
world = scene.world or bpy.data.worlds.new("Stage")
scene.world = world
world.use_nodes = True
wn, wl = world.node_tree.nodes, world.node_tree.links
wn.clear()
sky_coord = wn.new("ShaderNodeTexCoord")
sky_split = wn.new("ShaderNodeSeparateXYZ")
wl.new(sky_coord.outputs["Generated"], sky_split.inputs[0])
ramp = wn.new("ShaderNodeValToRGB")
ramp.color_ramp.elements[0].position = 0.08
ramp.color_ramp.elements[0].color = (0.01, 0.012, 0.011, 1)
ramp.color_ramp.elements[1].position = 0.92
ramp.color_ramp.elements[1].color = (0.78, 0.82, 0.8, 1)
wl.new(sky_split.outputs["Z"], ramp.inputs[0])
background = wn.new("ShaderNodeBackground")
background.inputs["Strength"].default_value = 0.8
wl.new(ramp.outputs[0], background.inputs["Color"])
wl.new(background.outputs[0], wn.new("ShaderNodeOutputWorld").inputs["Surface"])


def sun(name, toward, strength, color, angle):
    lamp = bpy.data.lights.new(name, "SUN")
    lamp.energy, lamp.color, lamp.angle = strength, color, math.radians(angle)
    ob = bpy.data.objects.new(name, lamp)
    scene.collection.objects.link(ob)
    ob.rotation_euler = (-Vector(toward)).to_track_quat("-Z", "Y").to_euler()
    return ob


camera_data = bpy.data.cameras.new("Camera")
camera_data.lens = LENS
camera_data.clip_start, camera_data.clip_end = 0.5, 400
camera = bpy.data.objects.new("Camera", camera_data)
scene.collection.objects.link(camera)
scene.camera = camera
# A broad key keeps the shadows soft, as a studio softbox would. The lights
# keep their places relative to the camera, so the look holds as it turns.
key = sun("Key", (0.5, -0.55, 1.0), 1.9, (1.0, 0.99, 0.96), 38)
rim = sun("Rim", (-0.9, 0.5, 0.55), 1.2, (0.85, 0.92, 1.0), 14)
accent_data = bpy.data.lights.new("Lime accent", "AREA")
accent_data.shape, accent_data.color = "DISK", (0.6, 0.86, 0.16)
accent_data.specular_factor = 0.0  # a glow on the surfaces, without its own reflection in them
accent = bpy.data.objects.new("Lime accent", accent_data)
scene.collection.objects.link(accent)
ACCENT = 60.0  # watts in the follow shot; scaled with the square of the shot's size
# The rim outlines the robot and the obstacles; on the floor it would only glare.
lit = bpy.data.collections.new("Rim receivers")
for ob in [*robot_parts, *(o["object"] for o in obstacles)]:
    lit.objects.link(ob)
for ob in head.children:
    lit.objects.link(ob)
rim.light_linking.receiver_collection = lit
# The lime light colours the floor and the obstacles, and leaves the robot white.
tinted = bpy.data.collections.new("Accent receivers")
for ob in [floor, *(o["object"] for o in obstacles)]:
    tinted.objects.link(ob)
accent.light_linking.receiver_collection = tinted

scene.render.engine = "CYCLES"
scene.cycles.use_denoising = True
prefs = bpy.context.preferences.addons["cycles"].preferences
for backend in ("OPTIX", "CUDA"):
    try:
        prefs.compute_device_type = backend
        prefs.refresh_devices()
    except TypeError:
        continue
    if any(d.type == backend for d in prefs.devices):
        for device in prefs.devices:
            device.use = device.type == backend
        scene.cycles.device = "GPU"
        if backend == "OPTIX":
            scene.cycles.denoiser = "OPTIX"
        break
scene.cycles.samples = args.samples or (12 if args.draft else 128)
scene.cycles.max_bounces = 6
scene.render.resolution_x, scene.render.resolution_y = width, height
scene.render.resolution_percentage = 45 if args.draft else 100
scene.render.film_transparent = True
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGBA"
scene.render.image_settings.compression = 20
scene.render.use_persistent_data = True
scene.view_settings.view_transform = "AgX"
scene.view_settings.look = "AgX - Base Contrast"
scene.view_settings.exposure = 0.0


def apply(frame):
    s = state(frame)
    shot = s["shot"]
    pose_robot(s["step"])
    az, el = math.radians(shot["az"]), math.radians(shot["el"])
    away = Vector((math.cos(az) * math.cos(el), math.sin(az) * math.cos(el), math.sin(el)))
    camera.location = shot["target"] + away * shot["dist"]
    camera.rotation_euler = away.to_track_quat("Z", "Y").to_euler()
    # The lit ellipse lies on the floor under the target, turned with the camera.
    focus.location = (shot["target"].x, shot["target"].y, 0)
    focus.rotation_euler = (0, 0, az + math.pi / 2)
    focus.scale = (shot["pool"][0], shot["pool"][1], 1)
    # The light rig turns and grows with the shot.
    right = Vector((-math.sin(az), math.cos(az), 0))
    toward = Vector((math.cos(az), math.sin(az), 0))
    up = Vector((0, 0, 1))
    size = shot["dist"] / follow["dist"]
    ground = Vector(focus.location)
    key.rotation_euler = (-(right * 0.45 + toward * 0.6 + up)).to_track_quat("-Z", "Y").to_euler()
    rim.rotation_euler = (-(-toward * 0.8 - right * 0.35 + up * 0.5)).to_track_quat("-Z", "Y").to_euler()
    accent.location = ground + (-right * 2.9 + toward * 1.2 + up * 1.7) * size
    accent.rotation_euler = (accent.location - (ground - right * 2.4 * size)).to_track_quat("Z", "Y").to_euler()
    accent.data.size = 1.8 * size
    accent.data.energy = ACCENT * size * size
    line_width.outputs[0].default_value = 0.00042 * shot["dist"]
    grid_coarse.outputs[0].default_value = smooth((shot["dist"] - 12) / 10)
    for ob, flight in zip(obstacles, s["flights"]):
        a, b = ob["lineup"], ob["final"]
        location = a.translation.lerp(b.translation, flight)
        location.z += 0.42 * math.sin(math.pi * flight)
        rotation = a.to_quaternion().slerp(b.to_quaternion(), flight)
        ob["object"].matrix_world = Matrix.Translation(location) @ rotation.to_matrix().to_4x4()
    route.data.bevel_factor_end = s["route"]
    route.hide_render = s["route"] <= 0.0
    start_ring.hide_render = s["route"] <= 0.0
    finish_ring.hide_render = s["route"] < 1.0
    for line in (route, start_ring, finish_ring):
        line.data.bevel_depth = LINE * shot["dist"]
    for ob in obstacles:
        ob["inlay"].data.bevel_depth = max(0.003, 0.00055 * shot["dist"])
    bpy.context.view_layer.update()
    return s


def project(point):
    x, y, depth = world_to_camera_view(scene, camera, Vector(point))
    return [round(x, 4), round(1 - y, 4)] if depth > 0 else None


def anchors(s):
    step = s["step"]
    out = {"step": int(step), "route": round(s["route"], 4)}
    # How far the camera is in the full-course view, and in the opening line-up.
    out["overview"] = round(s["overview"], 3)
    out["lineup"] = round(s["lineup"], 3)
    out["boxes"], out["sides"] = [], []
    for ob in obstacles:
        # A label sits over the top of the obstacle's outline, at its middle.
        m = ob["object"].matrix_world
        corners = [project(m @ Vector(c)) for c in ob["object"].bound_box]
        if any(c is None for c in corners):
            out["boxes"].append(None)
            out["sides"].append(None)
            continue
        xs, ys = [c[0] for c in corners], [c[1] for c in corners]
        out["boxes"].append([round(sum(xs) / 8, 4), min(ys)])
        # In the tall picture the obstacles stand behind one another, so the label goes beside.
        out["sides"].append([max(xs), round((min(ys) + max(ys)) / 2, 4)])
    out["robot"] = project((root[step, 0], root[step, 1], root[step, 2] + 0.62))
    out["start"] = project((*route_xy[0], 0))
    out["finish"] = project((*route_xy[-1], 0))
    # A transition is the stretch of route between two neighbouring obstacles.
    out["pairs"] = []
    for a, b in zip(events[:-1], events[1:]):
        halfway = (route_s[a["reference_last"]] + route_s[b["reference_first"]]) / 2
        i = int(np.searchsorted(route_s, halfway))
        out["pairs"].append(project((*route_xy[i], 0)))
    return out


first, last, every = 0, frame_count, 1
if args.frames:
    parts = [int(p) for p in args.frames.split(":")]
    first, last = parts[0], parts[1]
    every = parts[2] if len(parts) > 2 else 1
out = args.out / args.framing
out.mkdir(parents=True, exist_ok=True)
timeline = []
for frame in range(frame_count):
    s = apply(frame)
    timeline.append(anchors(s))
    if args.anchors_only or frame < first or frame >= last or (frame - first) % every:
        continue
    scene.render.filepath = str(out / f"f_{frame:04d}.png")
    bpy.ops.render.render(write_still=True)
    print(f"[course] frame {frame} step {s['step']}", flush=True)

chapters = [{"name": "Line-up", "frame": 0}, {"name": "Recombine", "frame": LINEUP}]
chapters.append({"name": "Start", "frame": INTRO})
for name, event in zip(NAMES, events):
    chapters.append(
        {
            "name": name,
            "frame": INTRO + event["enter"] // STRIDE,
            "over": [event["enter"], event["leave"]],
            "crossed": event["crossed"],
        }
    )
(out / "timeline.json").write_text(
    json.dumps(
        {
            "width": width,
            "height": height,
            "frameCount": frame_count,
            "introFrames": INTRO,
            "lineupFrames": LINEUP,
            "stride": STRIDE,
            "fps": fps / STRIDE,
            "steps": int(steps_total),
            "landing": landing,
            "names": NAMES,
            "colors": PALETTE,
            "chapters": chapters,
            "frames": timeline,
        }
    )
)
print("[course] wrote", out / "timeline.json", "frames", frame_count, "landing", landing, flush=True)
