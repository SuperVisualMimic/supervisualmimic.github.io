"""Render short, illustrative approaches to the four measured obstacle layouts.

Run in Blender 5.1 with --background --factory-startup --python-exit-code 1
--python tools/hardware/render.py -- work/parkour_pipeline/vault.npz /tmp/shots
Use --proof after the output path to inspect the start, move and end framing.
Use --flight for camera moves. The optional --panorama and --hover passes
render the original simulation overview separately from the hardware previews.
"""
import json
import math
import subprocess
import sys
from pathlib import Path

import bpy
import numpy as np
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Matrix, Vector

archive, output, *flags = sys.argv[sys.argv.index("--") + 1:]
out = Path(output)
out.mkdir(exist_ok=True, parents=True)
data = np.load(archive)
CLIMB_FRAMES = 80  # Walk at 60 fps, followed by the reference pose at the cut.


def selected(shot):
    return "--only" not in flags or shot in flags[flags.index("--only")+1:]


def climb_approach():
    """Sample the walk up to and including the first frame of Take 3."""
    log = Path(__file__).resolve().parents[2] / "media/real/box_climb/3_depth/telemetry.npz"
    with np.load(log) as capture:
        stamp = capture["stamp"] - capture["stamp"][0]
        first = np.abs(stamp - 91.11).argmin()
        time = stamp[first] + np.arange(-CLIMB_FRAMES, 1) / 60
        angles = capture["imu_rpy"].astype(float)
        yaw = np.unwrap(angles[:, 2])
        angles[:, 2] = yaw - yaw[first] - .04346  # Heading fitted to the lab camera.
        channels = np.column_stack((angles, capture["q"]))
        values = np.column_stack([np.interp(time, stamp, series) for series in channels.T])
    # MuJoCo expects WXYZ quaternions. Keep the pelvis at the origin for FK.
    half = values[:, :3].T / 2
    sx, sy, sz = np.sin(half)
    cx, cy, cz = np.cos(half)
    rotation = np.column_stack((cx*cy*cz + sx*sy*sz, sx*cy*cz - cx*sy*sz,
                                cx*sy*cz + sx*cy*sz, cx*cy*sz - sx*sy*cz))
    return np.column_stack((np.zeros((len(time), 3)), rotation, values[:, 3:]))


def ground_walk(matrices):
    """Estimate pelvis travel from foot contacts, anchored at the camera cut."""
    # The log has no global translation. Vertices within a few millimetres of
    # the floor contribute most to the planted foot's horizontal displacement.
    feet = []
    for side in ("left", "right"):
        k = data["mesh_names"].tolist().index(f"{side}_ankle_roll_link")
        m = matrices[:, k]
        feet.append(data[f"vertices_{k}"] @ m[:, :3, :3].transpose(0, 2, 1) + m[:, None, :3, 3])
    points = np.concatenate(feet, axis=1)
    floor = points[:, :, 2].min(axis=1)
    weight = np.exp((floor[:, None] - points[:, :, 2]) / .003)
    w = weight[:-1] + weight[1:]
    delta = (np.diff(points[:, :, :2], axis=0) * w[:, :, None]).sum(axis=1) / w.sum(axis=1)[:, None]
    # Integrate backwards from the fitted pelvis position at 91.11 seconds.
    root = np.column_stack((np.full(len(floor), -1.37470), np.full(len(floor), .02616), -floor))
    root[:-1, :2] += np.cumsum(delta[::-1], axis=0)[::-1]
    matrices[:, :, :3, 3] += root[:, None, :]


# Each row is a MuJoCo pose (root XYZ, quaternion WXYZ, then 29 joints).
step_pose = [
    -1.97348, -0.09797, 0.75915, 0.99290, 0.02768, -0.06388, -0.09646,
    -0.40102, 0.04982, 0.07847, 0.69767, 0.01719, 0.12608,
    -0.26075, 0.12245, -0.05987, 1.04001, -0.25754, -0.09780,
    0.08958, -0.00251, 0.16648,
    -0.07549, 0.60187, -0.33905, 0.04434, 0.22261, 0.11437, -0.00772,
    -0.37595, -0.32550, 0.05770, 0.04402, -0.48478, -0.18508, 0.08333,
]

# Ease the last part of the step run-in into the camera pose before doing
# forward kinematics, so every bone stays rigid throughout the move.
run = data["sim"][99:159].copy()
run[:, :3] += np.array(step_pose[:3]) - run[-1, :3]
for i, weight in enumerate(np.linspace(0, 1, 15)):
    k = weight * weight * (3 - 2 * weight)
    run[-15+i, 3:] += k * (np.array(step_pose[3:]) - data["sim"][158, 3:])
    run[-15+i, 3:7] /= np.linalg.norm(run[-15+i, 3:7])

render_walk = selected("climb") and not {"--flight", "--panorama", "--hover"}.intersection(flags)
motions = [data["sim"], run]
walk_start = len(data["sim"]) + len(run)
if render_walk:
    motions.append(climb_approach())
fk = Path(__file__).resolve().parents[1] / "method_sequence" / "poses.mjs"
frames = json.loads(subprocess.check_output(
    ["node", fk], text=True, input=json.dumps({
        **{k: data[k].tolist() for k in ("joints", "reference", "fit", "imagine")},
        "sim": np.vstack(motions).tolist(),
    })
))

def homogeneous(a):
    a = np.asarray(a)
    return np.concatenate([a, np.broadcast_to([0, 0, 0, 1], a.shape[:-2] + (1, 4))], -2)

sim = homogeneous(frames["sim"])
contact = int(data["contact"])
mesh_offsets = np.linalg.inv(sim[contact]) @ homogeneous(data["transforms"][0])
pose = sim @ mesh_offsets
if render_walk:
    ground_walk(pose[walk_start:])
# Reuse the same G1 finish, obstacle inlays, gridded floor and light rig as
# the site's unseen-course renderer. The archive supplies the G1's CAD.
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "course_sequence"))
import stage

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
for i, label in enumerate(data["mesh_names"]):
    name = str(label)
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(data[f"vertices_{i}"].tolist(), [], data[f"faces_{i}"].tolist())
    mesh.polygons.foreach_set("use_smooth", np.ones(len(mesh.polygons), dtype=bool))
    mesh.update()
    scene.collection.objects.link(bpy.data.objects.new(name, mesh))

parts, head = stage.robot(data["mesh_names"], Path(archive).parent / "figure2/recording")
mat = stage.material("Rubber", (.014, .017, .016), .04, .64)
trim = stage.material("Rubber edging", (.034, .039, .036), .12, .44)
grip = stage.material("Inset", (.009, .011, .010), .13, .39)
metal = stage.material("Grip surround", (.11, .123, .12), .65, .25)


def detail(parent, pos, span, material, bevel):
    bpy.ops.mesh.primitive_cube_add(size=1, location=pos)
    ob = stage.place(bpy.context.object, "Terrain")
    ob.dimensions = span
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    ob.parent = parent
    ob.data.materials.append(material)
    rounding = ob.modifiers.new("Rounded edges", "BEVEL")
    rounding.width, rounding.segments = bevel, 4
    ob.modifiers.new("Normals", "WEIGHTED_NORMAL")
    return ob


def platform(shot, base, angle, size, second=False):
    w, d, h = size
    rotation = Matrix.Rotation(angle, 3, "Z").to_quaternion()
    box, _ = stage.obstacle([[base.x, base.y, h / 2, *rotation, w, d, h]], shot)
    # Pick up the distinctive landmarks on the lab cases without cluttering
    # the clean top face carrying the dimension lines.
    if shot in ("dash", "climb"):
        detail(box, (-w*.36, -d/2, .02), (.047, .005, .131), metal, .002)
        detail(box, (-w*.36, -d/2-.0025, .02), (.038, .005, .123), grip, .002)
    elif not second:
        detail(box, (0, -d/2, .036), (.156, .009, .076), grip, .004)
        detail(box, (0, -d/2-.006, .036), (.120, .012, .016), metal, .005)
    else:
        for side in (-1, 1):
            for top in (-1, 1):
                detail(box, (.10*side, -d/2-.002, top*.147), (.041, .012, .044), metal, .005)
                detail(box, (.10*side, -d/2-.02, top*.147), (.026, .045, .052), grip, .012)
    if shot in ("gap", "step"):
        # A rectangular anti-slip pad is visible under each case.
        dx = -.044 if shot == "step" else (.010 if second else -.018)
        detail(box, (dx, 0, -h/2-.002), (.635, .951, .008), mat, .003)
        for side in (-1, 1):
            detail(box, (dx, side*.444, -h/2+.002), (.590, .007, .001), trim, .0004)
    return [box, *box.children]


# Local axes: X follows the approach, Y crosses the path and Z is vertical.
# Measurements in metres. The jump uses two identical platforms.
GAP_CLEARANCE = .40  # Edge to edge, excluding the two platform lengths.
VAULT_CLIMB_BOX = (.610, .762, .508)
layouts = {
    "dash": VAULT_CLIMB_BOX,
    "gap": (.40, .703, .40),
    "step": (.476, .762, .381),
    "climb": VAULT_CLIMB_BOX,
}
# Camera fit at 960 x 540. The final column is the location of the first
# platform, with the second placed from the measured clearance below.
#            f(px)  distance  height   pitch     roll     yaw     x(m)
fits = {
    "dash": (767.273, 2.68157, .67454, -.07174, .06656, .08655, -.29620),
    "gap": (809.224, 2.8620, .73646, -.03560, -.01256, -.09562, -.48227),
    "step": (684.879, 2.4173, .63967, -.02339, -.00982, -.07008, -.07900),
    "climb": (890.533, 3.05937, .75518, .00891, .01181, .02025, -.02398),
}

sets = {}
for shot, dims in layouts.items():
    yaw, x = fits[shot][-2:]
    origin = Vector((x, 0, 0))
    blocks = platform(shot, origin, yaw, dims)
    if shot == "gap":
        shift = Matrix.Rotation(yaw, 3, "Z") @ Vector((dims[0] + GAP_CLEARANCE, 0, 0))
        blocks += platform(shot, origin + shift, yaw, dims, True)
    for obj in blocks:
        obj.hide_render = True
    sets[shot] = blocks

lit = [*parts, *head.children, *(ob for items in sets.values() for ob in items if not ob.parent)]
studio = stage.Studio("wide", 36, 6.8, (0, 0), lit, samples=8)
studio.ACCENT = 115.0
camera = studio.camera
scene.render.resolution_x, scene.render.resolution_y = 1280, 720
scene.cycles.max_bounces = 3
scene.render.image_settings.color_mode = "RGB"
scene.render.film_transparent = False
# Keep the studio sky for soft reflections and replace its visible horizon
# with the charcoal backdrop that sits behind the motion library.
nodes, links = scene.world.node_tree.nodes, scene.world.node_tree.links
sky = next(node for node in nodes if node.type == "BACKGROUND")
color = sky.inputs["Color"]
mix = nodes.new("ShaderNodeMixRGB")
mix.inputs[2].default_value = (.005, .0065, .006, 1)
links.new(nodes.new("ShaderNodeLightPath").outputs["Is Camera Ray"], mix.inputs[0])
links.new(color.links[0].from_socket, mix.inputs[1])
links.new(mix.outputs[0], color)


def ease(k):
    return k * k * (3 - 2 * k)


def mark(boxes, size, right=False):
    """Project the two top edges and a vertical for the annotation pass."""
    a, b, h = size
    first, last = boxes[0], boxes[-1]

    def point(box, u, v, z):
        xyz = box.matrix_world @ Vector((u * a / 2, v * b / 2, z - h / 2))
        x, y, _ = world_to_camera_view(scene, camera, xyz)
        return [round(x * 1440, 1), round((1 - y) * 810, 1)]

    labels = {
        "cm": [round(t * 100, 1) for t in size],
        "along": [point(last, -1, 1, h), point(last, 1, 1, h)],
        "across": [point(first, -1, -1, h), point(first, -1, 1, h)],
        "height": [point(first, -1, -1, h), point(first, -1, -1, 0)],
    }
    if right:
        # Keep the climb dimensions on the far side of the G1.
        labels["across"] = [point(first, 1, 1, h), point(first, 1, -1, h)]
        labels["height"] = [point(first, 1, -1, 0), point(first, 1, -1, h)]
    if len(boxes) == 2:
        labels["gap"] = [point(first, 1, 1, h), point(last, -1, 1, h)]
        labels["gap_cm"] = round(GAP_CLEARANCE * 100, 1)
    return labels


# Recording, frame at 50 Hz, heading correction, pelvis offset relative
# to the box (Z is a lift from the original run), and set rotation.
stations = {
    "dash": ("vault", 187, 0, (.185, -.045, -.173), -6),
    "gap": ("jump_35", 438, 136, (0, .045, .055), -24),
    "step": ("high_step", 168, -9, (-.175, -.02, .043), -37),
    "climb": ("low_climb_58", 314, 9, (-.06, 0, -.075), 207),
}

# Heading around each box and horizontal camera distance at the dimension hold.
closeups = {"dash": (.55, 2.53), "gap": (.52, 2.78), "step": (.67, 2.04), "climb": (-.57, 2.40)}


def close_offset(shot):
    return Vector((0, 0, layouts[shot][2] * .55 + .07))


def flight(shot, wide):
    """Track a station from the shared set into its measured camera frame.

    Both passes use the same relative camera path. Overlapping them lets the
    other robots and their shadows dissolve while the chosen box stays put.
    """
    _, _, _, _, rotation = stations[shot]
    yaw = fits[shot][-2]
    azimuth, reach = closeups[shot]
    # The climb pose in the panorama faces the opposite direction to take 3.
    bearing = math.radians(rotation - 180 if shot == "climb" else rotation)
    boxes = [ob for ob in sets[shot] if not ob.parent]
    center = (boxes[0].location + boxes[-1].location) / 2
    center.z = 0
    offset = close_offset(shot)
    if wide:
        offset = Matrix.Rotation(bearing - yaw, 3, "Z") @ offset
    else:
        for ob in sets[shot]:
            ob.hide_render = False
        for ob in [*parts, *head.children]:
            ob.hide_render = True

    first = 11 if "--panorama" in flags else 21
    for i in (range(20) if wide else range(first, 35)):
        name = shot + ("-wide" if wide else "")
        dest = out / f"{name}-{i:03d}.png"
        if dest.exists() or ("--proof" in flags and i not in (0, 9, 15, 19, 26, 34)):
            continue
        t = ease(i / 35)
        # Travel on an arc. Ease the apparent size exponentially so the last
        # centimetres of the dolly don't rush through the frame.
        arc = math.sin(math.pi*t)
        angle = (bearing + azimuth) * t - .20 * arc + (0 if wide else yaw - bearing)
        elevation = math.radians(12) * (1-t) + math.atan(.46)*t + .065 * arc
        distance = 14 * (math.hypot(reach, reach*.46) / 14) ** t
        lens = (14/9) * (1-t) + (1035/960) * t
        right = Vector((math.cos(angle), math.sin(angle), 0))
        target = center + Vector((0, 0, 1.01)).lerp(offset, t)
        target -= right * station_x(shot) * (1-t) * distance / (9 * lens)
        studio.aim(dict(target=target, az=math.degrees(angle)-90, el=math.degrees(elevation),
                        dist=distance, rig=distance*.72, grid=7 if wide else distance,
                        pool=(9, 6) if wide else (1.8*distance, 2.5*distance)))
        if wide:
            # Keep the four pools of light fixed to the panorama floor.
            studio.accent.location = (-3.725, .65, 1.25)
            studio.accent.rotation_euler = (0, 0, 0)
            studio.accent.data.size, studio.accent.data.energy = 1.1, 22
        camera.data.lens = camera.data.sensor_width * lens
        scene.render.filepath = str(dest)
        bpy.ops.render.render(write_still=True)
    if not wide:
        for ob in sets[shot]:
            ob.hide_render = True
        for ob in [*parts, *head.children]:
            ob.hide_render = False


def station_x(shot):
    index = list(stations).index(shot)
    return (index - 1.5) * 2.25 + (-.19, 0, .05, 0)[index]


def hover(actors, meshes_at):
    """Render just the selected quarter, with the same camera and contact shadows."""
    scene.render.resolution_x, scene.render.resolution_y = 2048, 768
    scene.render.use_border = scene.render.use_crop_to_border = True
    scene.cycles.samples = 6
    emission = bpy.data.materials["Inlay"].node_tree.nodes["Principled BSDF"].inputs
    emission["Emission Color"].default_value = (.57, 1, .045, 1)
    emission["Emission Strength"].default_value = 12
    for i, (shot, (actor, transform)) in enumerate(actors.items()):
        if not selected(shot):
            continue
        scene.render.border_min_x, scene.render.border_max_x = i/4, (i+1)/4
        clip, frame = stations[shot][:2]
        count = {"dash": 12, "gap": 9, "step": 13, "climb": 15}[shot]
        for j in range(count):
            dest = out / f"{shot}-hover-{j:03d}.png"
            if dest.exists() or ("--proof" in flags and j not in (0, count-1)):
                continue
            for ob, matrix in zip(actor, meshes_at(clip, frame+j)):
                ob.matrix_world = transform @ Matrix(matrix)
            scene.render.filepath = str(dest)
            bpy.ops.render.render(write_still=True)
        for ob, matrix in zip(actor, meshes_at(clip, frame)):
            ob.matrix_world = transform @ Matrix(matrix)


def panorama():
    """Stage four recorded G1 poses together, keeping the lab obstacle sizes."""
    root = Path(__file__).resolve().parents[2]
    records = root / "work/ad/recordings"
    meta = json.loads((root / "web_demo/assets/meta.json").read_text())
    bodies = [mesh["body"] for mesh in meta["robot_mesh"]]

    def duplicate(ob):
        copy = ob.copy()
        stage.collection("Robot").objects.link(copy)
        studio.rim.light_linking.receiver_collection.objects.link(copy)
        return copy

    def meshes_at(clip, frame):
        # Each simulation frame stores 32 body origins followed by 32 rotations.
        raw = np.fromfile(records / f"{clip}.bin", "<f4", count=384, offset=frame*384*4)
        transforms = np.tile(np.eye(4), (32, 1, 1))
        transforms[:, :3, 3] = raw[:96].reshape(32, 3)
        transforms[:, :3, :3] = raw[96:].reshape(32, 3, 3)
        return transforms[bodies] @ mesh_offsets

    actors = {}
    for i, (shot, (clip, frame, heading, offset, angle)) in enumerate(stations.items()):
        meshes = meshes_at(clip, frame)
        x, y = meshes[0, :2, 3]
        station = (Matrix.Translation((station_x(shot), 0, 0))
                   @ Matrix.Rotation(math.radians(angle), 4, "Z"))
        robot = (station @ Matrix.Translation(offset)
                 @ Matrix.Rotation(math.radians(heading), 4, "Z")
                 @ Matrix.Translation((-x, -y, 0)))
        actor = []
        actors[shot] = (actor, robot)
        for part, transform in zip(parts, meshes):
            ob = duplicate(part) if i else part
            actor.append(ob)
            ob.matrix_world = robot @ Matrix(transform)
            if i and part == head:
                for child in head.children:
                    duplicate(child).parent = ob
        boxes = [ob for ob in sets[shot] if not ob.parent]
        for ob in sets[shot]:
            ob.hide_render = False
        for j, box in enumerate(boxes):
            length, _, height = layouts[shot]
            along = (j - (len(boxes) - 1) / 2) * (length + GAP_CLEARANCE)
            box.matrix_world = station @ Matrix.Translation((along, 0, height / 2))

    studio.aim(dict(target=Vector((0, 0, 1.01)), az=-90, el=12, dist=14,
                    rig=8.6, pool=(9, 6), grid=7))
    # A soft wash across each station without tinting the white shells.
    for i in range(4):
        glow = studio.accent if not i else studio.accent.copy()
        if i:
            stage.collection("Rig").objects.link(glow)
        glow.location = ((i - 1.5) * 2.25 - .35, .65, 1.25)
        glow.rotation_euler = (0, 0, 0)
        glow.data.size = 1.1
        glow.data.energy = 22
    studio.rim.data.energy = 2.4
    camera.data.lens = camera.data.sensor_width * 14 / 9
    if "--hover" in flags:
        hover(actors, meshes_at)
        return
    if "--flight" in flags:
        for shot in stations:
            if selected(shot):
                flight(shot, True)
        return
    scale = 1 if "--proof" in flags else 2
    scene.render.resolution_x, scene.render.resolution_y = 1536*scale, 576*scale
    scene.cycles.samples = 6 if "--proof" in flags else 24
    scene.render.filepath = str(out / "overview.png")
    bpy.ops.render.render(write_still=True)


def render_shot(shot, dims):
    f, dist, height, pitch, roll, yaw, _ = fits[shot]
    obstacles = sets[shot]
    boxes = [ob for ob in obstacles if not ob.parent]
    center = (boxes[0].location + boxes[-1].location) / 2
    center.z = 0
    for obj in obstacles:
        obj.hide_render = False

    # The packer holds frame 35 while the measurements draw on. The camera
    # then pulls back into the photographed viewpoint for the scan.
    climb = shot == "climb"
    close_angle, reach = closeups[shot]
    close_angle += yaw
    steps = CLIMB_FRAMES if climb else 24
    for i in range(35, 36 + steps):
        dest = out / f"{shot}-{i:03d}.png"
        j = i - 35
        if "--proof" in flags and j not in (0, 14, 24, 32, 40, 54, 66, 72, 76, steps):
            continue
        if dest.exists() and i != 35:
            continue
        v = ease(j / steps)
        if climb:
            body = walk_start + j
            placement = Matrix.Identity(4)
        elif shot == "step":
            body = len(data["sim"]) + i
            placement = Matrix.Identity(4)
        else:
            body = 99 + i
            placement = Matrix.Translation((-data["sim"][99, 0] - 4.81, -.08, 0))
        for ob, matrix in zip(parts, pose[body]):
            ob.matrix_world = placement @ Matrix(matrix)

        close = center + close_offset(shot)
        finish = Vector((0, 0, height - dist * math.tan(pitch)))
        aim = close.lerp(finish, v)
        angle = close_angle * (1 - v)
        radius = reach * (1 - v) + dist * v
        if climb:
            # Back out to reveal the approach on the left, then ease into
            # the lab framing without interrupting the G1's stride.
            arc = math.sin(math.pi * j / steps) ** 2
            aim -= Vector((math.cos(angle), math.sin(angle), 0)) * (.39 * arc)
            radius += 1.14 * arc
        level = (close.z + reach * .46) * (1 - v) + height * v
        elevation = math.atan2(level - aim.z, radius)
        distance = math.hypot(radius, level - aim.z)
        studio.aim(dict(target=aim, az=math.degrees(angle)-90, el=math.degrees(elevation),
                        dist=distance, rig=distance*.72, pool=(1.8*distance, 2.5*distance)))
        camera.rotation_euler.rotate_axis("Z", roll * v)
        camera.data.lens = camera.data.sensor_width * (1035 * (1 - v) + f * v) / 960
        # Match the lab frame's vertical field of view only during the
        # final camera move. The measurement view uses square pixels.
        scene.render.pixel_aspect_y = 1 + .11 * v if shot == "gap" else 1
        if i == 35:
            bpy.context.view_layer.update()
            dims_file = out / f"{shot}.json"
            dims_file.write_text(json.dumps(mark(boxes, dims, right=climb)) + "\n")
        if not dest.exists():
            scene.render.filepath = str(dest)
            bpy.ops.render.render(write_still=True)
    for obj in obstacles:
        obj.hide_render = True


if "--flight" in flags:
    for shot in stations:
        if selected(shot):
            flight(shot, False)
    if "--panorama" in flags:
        panorama()
elif "--panorama" in flags or "--hover" in flags:
    panorama()
else:
    for shot, dims in layouts.items():
        if selected(shot):
            render_shot(shot, dims)
