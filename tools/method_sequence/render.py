"""Render camera moves over the held-out vault used in Figure 2.

blender -b -t 10 --factory-startup --python-exit-code 1 -P tools/method_sequence/render.py -- \
    paper/figures/parkour_pipeline/vault.npz /tmp/loop
Add --proof for a few key poses. Already rendered frames are reused.
"""

import json
import subprocess
import sys
from pathlib import Path

import bpy
import numpy as np
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Matrix, Quaternion, Vector


def transforms(data):
    """Use FK to recover every mesh pose from qpos. Check against all saved poses."""
    keys = ("joints", "sim", "reference", "fit", "imagine")
    result = subprocess.run(
        ["node", Path(__file__).with_name("poses.mjs")],
        input=json.dumps({k: data[k].tolist() for k in keys}),
        text=True,
        capture_output=True,
        check=False,
    )
    if result.returncode:
        raise RuntimeError(result.stderr)

    def homogeneous(m):
        m = np.asarray(m)
        body = np.zeros(m.shape[:-2] + (4, 4))
        body[..., :3, :] = m
        body[..., 3, 3] = 1
        return body

    frames = json.loads(result.stdout)
    sim = homogeneous(frames["sim"])
    check = np.concatenate((sim[int(data["contact"])][None], homogeneous(frames["check"])))
    mesh = homogeneous(data["transforms"])
    offset = np.linalg.inv(check[0]) @ mesh[0]
    np.testing.assert_allclose(check @ offset, mesh, atol=1e-7, rtol=0)
    np.testing.assert_allclose(data["sim"][int(data["start"])], data["imagine"][0])
    return (sim @ offset)[..., :3, :]


archive, folder, *flags = sys.argv[sys.argv.index("--") + 1 :]
out = Path(folder).resolve()
out.mkdir(exist_ok=True, parents=True)
data = np.load(archive)
sim = transforms(data)
start, contact, hand = map(int, (data["start"], data["contact"], data["hand"]))
assert contact == 185 and start == 168 and data["imagined_depth"].shape == (32, 58, 87)
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.engine = "CYCLES"
scene.cycles.samples = 14
scene.cycles.use_denoising = True
scene.cycles.max_bounces = 4
scene.render.threads_mode = "FIXED"
scene.render.threads = 10
scene.render.use_persistent_data = True
scene.world = bpy.data.worlds.new("Studio")
scene.world.use_nodes = True
scene.world.node_tree.nodes["Background"].inputs[0].default_value = (0.19, 0.26, 0.42, 1)
scene.world.node_tree.nodes["Background"].inputs[1].default_value = 0.38
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGBA"
scene.render.resolution_percentage = 100
scene.view_settings.view_transform = "AgX"
scene.view_settings.look = "AgX - Medium High Contrast"


def surface(name, rgb, metal=0, rough=0.4, emission=0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    for key, v in [
        ("Base Color", (*rgb, 1)),
        ("Metallic", metal),
        ("Roughness", rough),
        ("Emission Color", (*rgb, 1)),
        ("Emission Strength", emission),
    ]:
        bsdf.inputs[key].default_value = v
    return mat


silver = surface("Silver", (0.47, 0.57, 0.72), 0.56, 0.25)
graphite = surface("Graphite", (0.021, 0.027, 0.043), 0.36, 0.31)
teal = surface("Imagined alloy", (0.021, 0.36, 0.53), 0.49, 0.27, 0.18)
tealDark = surface("Imagined carbon", (0.016, 0.13, 0.21), 0.5, 0.24, 0.1)
block = surface("Sapphire", (0.013, 0.035, 0.124), 0.2, 0.63)
trim = surface("Edge", (0.18, 0.36, 0.67), 0.64, 0.24, 0.26)
floor = surface("Ground", (0.002, 0.004, 0.009), 0.05, 0.86)
for m, k in ((floor, 0.025), (block, 0.11)):
    m.node_tree.nodes.get("Principled BSDF").inputs["Specular IOR Level"].default_value = k
grid = surface("Grid", (0.022, 0.044, 0.076), 0.1, 0.72)


def cube(name, loc, dims, mat, rot=None, bevel=0):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
    o = bpy.context.object
    o.dimensions = dims
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if rot is not None:
        o.rotation_mode = "QUATERNION"
        o.rotation_quaternion = rot
    if bevel:
        mod = o.modifiers.new("Machined edges", "BEVEL")
        mod.width = bevel
        mod.segments = 4
        o.modifiers.new("Face normals", "WEIGHTED_NORMAL")
    o.data.materials.append(mat)
    return o


def line(name, coords, mat, radius):
    c = bpy.data.curves.new(name, "CURVE")
    c.dimensions = "3D"
    c.bevel_depth = radius
    c.bevel_resolution = 2
    s = c.splines.new("POLY")
    s.points.add(len(coords) - 1)
    for point, v in zip(s.points, coords):
        point.co = (*v, 1)
    o = bpy.data.objects.new(name, c)
    scene.collection.objects.link(o)
    c.materials.append(mat)
    return o


box = data["boxes"][0]
center, size, rot = Vector(box[:3]), box[7:], Quaternion(box[3:7])
stage = [
    cube("Studio floor", (4, 0, -0.04), (60, 60, 0.08), floor),
    cube("Vault", center, size, block, rot, 0.008),
]
for h in (size[2] / 2 - 0.019, -size[2] / 2 + 0.018):
    stage.append(
        line(
            "Trim",
            [
                center + rot @ Vector((i * size[0] / 2, j * size[1] / 2, h))
                for i, j in [(-1, -1), (1, -1), (1, 1), (-1, 1), (-1, -1)]
            ],
            trim,
            0.0027,
        )
    )
for u in range(-11, 19):
    stage.append(line("Floor grid", [(4 + u / 2, -7, 0.0001), (4 + u / 2, 9, 0.0001)], grid, 0.00068))
    stage.append(line("Floor grid", [(-4, u / 2, 0.0001), (13, u / 2, 0.0001)], grid, 0.00068))
parts = []
for i, name in enumerate(data["mesh_names"]):
    mesh = bpy.data.meshes.new(str(name))
    faces, vertices = data[f"faces_{i}"], data[f"vertices_{i}"]
    mesh.vertices.add(len(vertices))
    mesh.vertices.foreach_set("co", vertices.astype("f").ravel())
    mesh.loops.add(faces.size)
    mesh.loops.foreach_set("vertex_index", faces.astype("i").ravel())
    mesh.polygons.add(len(faces))
    mesh.polygons.foreach_set("loop_start", np.arange(0, faces.size, 3, dtype="i"))
    mesh.polygons.foreach_set("use_smooth", np.ones(len(faces), dtype=bool))
    mesh.update(calc_edges=True)
    ob = bpy.data.objects.new(str(name), mesh)
    scene.collection.objects.link(ob)
    dark = name in ("pelvis", "head_link", "logo_link") or any(
        key in name for key in ("hip_pitch", "ankle_roll", "rubber_hand")
    )
    mesh.materials.append(graphite if dark else silver)
    parts.append((ob, dark))


def pose(matrices, cyan=False):
    for (ob, dark), mat in zip(parts, matrices):
        ob.matrix_world = Matrix(np.vstack((mat, [0, 0, 0, 1])).tolist())
        ob.data.materials[0] = (tealDark if dark else teal) if cyan else (graphite if dark else silver)


def light(name, loc, power, col, width):
    lamp = bpy.data.lights.new(name, "AREA")
    lamp.energy, lamp.color, lamp.shape, lamp.size = power, col, "DISK", width
    o = bpy.data.objects.new(name, lamp)
    scene.collection.objects.link(o)
    o.location = loc
    o.rotation_euler = (Vector((4.3, 0, 0.85)) - o.location).to_track_quat("-Z", "Y").to_euler()


light("Softbox", (2.6, -3, 5), 470, (0.95, 0.97, 1), 3)
light("Blue rim", (5.1, 2.7, 2.8), 660, (0.31, 0.62, 1), 2.6)
light("White rim", (1.6, 1, 2.6), 340, (0.89, 0.91, 1), 1.7)
light("Warm bounce", (6.8, -2, 1.7), 220, (1, 0.78, 0.61), 1.45)
cam = bpy.data.cameras.new("Orthographic")
o = bpy.data.objects.new("Camera", cam)
scene.collection.objects.link(o)
scene.camera = o
cam.type = "ORTHO"
light("Approach", (0, -1.3, 3.3), 260, (0.84, 0.92, 1), 2.4)
light("Approach rim", (-0.8, 2, 3), 270, (0.36, 0.68, 1), 2.1)
light("Runout", (7, -0.5, 3), 180, (0.85, 0.94, 1), 2.4)
scene.render.resolution_x = 1440
scene.render.resolution_y = 810


def camera(target, offset, width):
    o.location = Vector(target) + Vector(offset)
    o.rotation_euler = (-Vector(offset)).to_track_quat("-Z", "Y").to_euler()
    cam.ortho_scale = width
    bpy.context.view_layer.update()


def project(p):
    x, y, _ = world_to_camera_view(scene, o, Vector(p))
    return [round(x * 1440, 2), round((1 - y) * 810, 2)]


def render(name, floating=False):
    if "--proof" in flags and name not in {
        "run000",
        "run059",
        "run103",
        "run124",
        "reference",
        "compare",
        "zoom020",
        "zoom040",
        "fit",
        "ghost00",
        "ghost16",
        "roll00",
        "roll16",
        "roll32",
        "exit032",
        "exit064",
        "exit094",
    }:
        return
    path = out / (name + ".png")
    if path.exists():
        return
    for obj in stage:
        obj.hide_render = floating
    scene.render.film_transparent = floating
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)


def ease(u):
    u = min(max(0, u), 1)
    return u * u * (3 - 2 * u)


def between(a, b, t):
    return Vector(a).lerp(Vector(b), t)


# Track the approach. Smooth only the camera, never the body poses.
roots = np.convolve(data["sim"][:, 0], np.ones(17) / 17, mode="same")
wide = (3.91, 0.055, 0.87)
view = (-1.9, -5.5, 1.78)
for i in range(125):
    step = contact - 124 + i
    pose(sim[step])
    x = roots[step] - 0.38
    target = (x, 0.04, 0.625 + 0.19 * ease((i - 80) / 25) + 0.135 * ease((i - 103) / 9))
    camera(
        between(target, wide, ease((i - 112) / 12)),
        between((2.2, -5.5, 1.09), view, ease(i / 118)),
        3.08 - 0.2 * ease((i - 104) / 20),
    )
    render(f"run{i:03d}")

# Widen the shot at hand contact. Render the pose from the reference clip
# through that same camera so its outline can be compared with the rollout.
for i in range(1, 19):
    t = ease(i / 18)
    camera(
        between(wide, (4.14, 0.025, 0.80), t),
        between(view, (-2.75, -5.3, 2.35), t),
        2.88 + 0.60 * t,
    )
    render("compare" if i == 18 else f"widen{i:02d}")
pose(data["transforms"][1])
render("reference", True)
pose(sim[contact])

# The frozen contact pose and the world model's eight-step endpoint share a camera.
palm = Vector(data["points"][hand])
notes = {"hand": hand, "probes": []}
close = palm + Vector((0.086, 0.02, 0.06))
for i in range(41):
    t = ease(i / 40)
    camera(between(wide, close, t), between(view, (-1.9, -3.8, 2.65), t), 2.88 - 1.70 * t)
    notes["probes"].append([project(v) for v in data["points"]])
    if i:
        render(f"zoom{i:03d}")
notes["normal"] = project(palm + Vector(data["normals"][hand]) * 0.22)
pose(data["transforms"][2], True)
render("fit", True)

# The visual policy acts on the 32 depth observations recorded in the model.
# A single frozen camera also lines up all the afterimages and the palm trace.
stage_center, stage_view = (4.06, 0.045, 0.80), (0.26, -5.6, 1.14)
camera(stage_center, stage_view, 3.94)
notes["palm"] = [project(v) for v in data["palm_path"]]
for k, matrices in enumerate(data["transforms"][3:]):
    pose(matrices, True)
    render(f"roll{k:02d}")
    if k in (0, 16):
        render(f"ghost{k:02d}", True)

# Resume the simulator at the very same replay state used for imagination.
for i in range(95):
    pose(sim[start + i])
    t = ease(i / 72)
    target = (roots[start + i] + 0.27, 0.05, 0.62)
    camera(
        between(stage_center, target, ease((i - 8) / 42)),
        between(stage_view, (3.85, -4.3, 1.03), t),
        3.94 - 1.04 * t,
    )
    render(f"exit{i:03d}")

(out / "anchors.json").write_text(json.dumps(notes, separators=(",", ":")))
# Preserve the delayed inputs, including perturbations. Clip only for display.
np.rint(np.clip(data["imagined_depth"] + 0.5, 0, 1) * 255).astype("u1").tofile(out / "depth.u8")
np.rint(np.clip(data["depth"] + 0.5, 0, 1) * 255).astype("u1").tofile(out / "contact-depth.u8")
