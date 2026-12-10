"""Render the site's opening as one shot: the vault, the pull back to every
skill, the floor that turns out to be a graphics card, and the card's turn.

  blender -b G1_SCENE.blend --python render_opening.py -- SKILLS_DIR OUT_DIR \
      --visor VISOR_DIR [--framing wide|tall] [--draft] [--samples N] [--frames a:b:step]

``SKILLS_DIR`` holds one record per obstacle type as ``capture_skills.sh``
writes them, and ``hero.npz``, the opening's own vault. ``G1_SCENE.blend``
supplies the G1's visual meshes. Run inside Blender 4.2.

The shot, in frames:
  vault   the opening's vault, alone on a dark floor, the camera at its side
  reveal  the camera draws back and the skills around it come out of the dark
  field   it rises until all sixteen are in view
  card    and on, until the floor is seen whole: the back of a graphics card
  clear   robots and obstacles fade from it
  turn    the card turns its fans and its lit edge to the camera

Writes ``OUT_DIR/<framing>/f_####.png`` over a transparent background, and
``timeline.json`` with the frame at which each part starts."""

import argparse
import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "course_sequence"))
import card  # noqa: E402
import stage  # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1 :]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("skills", type=Path)
parser.add_argument("out", type=Path)
parser.add_argument("--visor", type=Path, required=True)
parser.add_argument("--framing", choices=("wide", "tall"), default="wide")
parser.add_argument("--draft", action="store_true")
parser.add_argument("--samples", type=int)
parser.add_argument("--frames", help="first:last[:step], or a comma-separated list")
args = parser.parse_args(argv)

SIZES = {"wide": (1440, 810), "tall": (576, 960)}
# The stations, front row first. The opening's vault is HERO; a row of None
# keeps the three nearest places for it alone.
ROWS = [
    ["low_step", "cat_vault", "high_step", "low_climb_58"],
    ["speed_vault", "HERO", "hurdle", "low_roll_78"],
    ["high_climb_58", "low_climb_76", "high_roll_134", "jump_35"],
    ["low_climb_94", "high_climb_76", "low_roll_90", "high_climb_94"],
]
CELL = (11.6, 4.9)  # metres along and across a station
MARGIN = (1.4, 1.3)
STRIDE = 2  # control steps a frame: 25 frames a second of a 50 Hz rollout
PARTS = {"vault": 64, "reveal": 56, "field": 52, "card": 40, "clear": 28, "turn": 84, "rest": 6}
starts, total = {}, 0
for name, count in PARTS.items():
    starts[name] = total
    total += count

LENGTH = 4 * CELL[0] + 2 * MARGIN[0]
WIDTH = 4 * CELL[1] + 2 * MARGIN[1]
THICK = WIDTH * 0.29


def ease(t):
    return stage.smooth(t)


def span(frame, part, lead=0, tail=0):
    """How far a frame is through a part, with frames of lead and tail taken off."""
    first = starts[part] + lead
    last = starts[part] + PARTS[part] - 1 - tail
    return min(1.0, max(0.0, (frame - first) / max(1, last - first)))


# ---------------------------------------------------------------- the records
def load(name):
    record = np.load(args.skills / f"{name}.npz", allow_pickle=True)
    events = json.loads(str(record["events"]))
    root = record["qpos"][:, :3] - record["origin"]
    boxes = record["boxes"][record["groups"].astype(bool).any(axis=0)]
    enter = next(e["enter"] for e in events if e["enter"] is not None)
    leave = max(e["leave"] for e in events if e["leave"] is not None)
    return {"name": name, "transforms": record["transforms"], "root": root, "origin": record["origin"],
            "boxes": boxes, "enter": enter, "leave": leave, "mesh_names": record["mesh_names"], "clip": str(record["clip"])}


def station(record, column, row):
    """The rigid motion that carries a record onto its place on the card's back:
    its run along the card (the vault's row to the right, its neighbours to the
    left), its obstacle at the middle of the cell."""
    root = record["root"]
    way = root[min(len(root) - 1, record["leave"] + 40), :2] - root[max(0, record["enter"] - 60), :2]
    turn = -math.atan2(way[1], way[0]) + (0.0 if row % 2 else math.pi)
    middle = (root[record["enter"], :2] + root[min(len(root) - 1, record["leave"]), :2]) / 2 + record["origin"][:2]
    place = Vector((-LENGTH / 2 + MARGIN[0] + (column + 0.5) * CELL[0], -WIDTH / 2 + MARGIN[1] + (row + 0.5) * CELL[1], 0))
    return Matrix.Translation(place) @ Matrix.Rotation(turn, 4, "Z") @ Matrix.Translation((-middle[0], -middle[1], -record["origin"][2]))


hero = load("hero")
records, where = [], []
for row, names in enumerate(ROWS):
    for column, name in enumerate(names):
        record = hero if name == "HERO" else load(name)
        records.append(record)
        where.append(station(record, column, row))
hero_index = records.index(hero)

# When each record plays. The vault is timed so that the robot is over the box
# in the middle of its part; the others cross their obstacles one after another
# while the camera rises.
first_step = [0] * len(records)
first_step[hero_index] = max(0, hero["enter"] - STRIDE * 27)
order = [k for k in range(len(records)) if k != hero_index]
for n, k in enumerate(order):
    crossing = starts["reveal"] + 22 + (n * 11) % 78
    first_step[k] = records[k]["enter"] - STRIDE * (crossing - starts["reveal"]) - STRIDE * 6


def step_of(k, frame):
    since = frame if k == hero_index else frame - starts["reveal"]
    return int(min(len(records[k]["transforms"]) - 1, max(0, first_step[k] + STRIDE * since)))


# ------------------------------------------------------------------ the scene
scene = bpy.context.scene
parts, head = stage.robot(hero["mesh_names"], args.visor)
trims = list(head.children)


def fading(mat):
    """Let a material fade: returns the node whose value is its opacity."""
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    out = nodes["Material Output"]
    surface = out.inputs["Surface"].links[0].from_socket
    mix = nodes.new("ShaderNodeMixShader")
    clear = nodes.new("ShaderNodeBsdfTransparent")
    value = nodes.new("ShaderNodeValue")
    value.outputs[0].default_value = 1.0
    links.new(value.outputs[0], mix.inputs["Fac"])
    links.new(clear.outputs[0], mix.inputs[1])
    links.new(surface, mix.inputs[2])
    links.new(mix.outputs[0], out.inputs["Surface"])
    return value


# Two sets of every finish: the vault's robot and box, and all the others, so
# that the others can come out of the dark while the vault is already there.
box_mat = stage.material("Obstacle", (0.045, 0.16, 0.62), 0.0, 0.42, coat=0.15)
finishes = {mat.name: mat for ob in parts + trims for mat in ob.data.materials}
finishes[box_mat.name] = box_mat
sets = []
for group in range(2):
    made = {name: (mat if group == 0 else mat.copy()) for name, mat in finishes.items()}
    sets.append({"materials": made, "opacity": [fading(mat) for mat in made.values()]})


def dress(ob, group):
    for slot in ob.material_slots:
        wanted = sets[group]["materials"][slot.material.name.split(".")[0]]
        slot.link = "OBJECT"
        slot.material = wanted


robots = []
for k in range(len(records)):
    group = 0 if k == hero_index else 1
    if k == hero_index:
        mine, mine_trims = parts, trims
    else:
        mine = [ob.copy() for ob in parts]
        mine_trims = [ob.copy() for ob in trims]
        for ob in mine + mine_trims:
            scene.collection.objects.link(ob)
        for trim in mine_trims:
            trim.parent = mine[parts.index(head)]
    for ob in mine + mine_trims:
        dress(ob, group)
    robots.append(mine)

boxes = []
for k, record in enumerate(records):
    group = 0 if k == hero_index else 1
    for box in record["boxes"]:
        bpy.ops.mesh.primitive_cube_add(size=1)
        ob = bpy.context.object
        ob.dimensions = [float(v) for v in box[7:]]
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        local = Matrix.Translation([float(v) for v in box[:3]]) @ Quaternion([float(v) for v in box[3:7]]).to_matrix().to_4x4()
        ob.matrix_world = where[k] @ local
        bevel = ob.modifiers.new("Edges", "BEVEL")
        bevel.width, bevel.segments = 0.012, 3
        ob.data.materials.append(box_mat)
        dress(ob, group)
        boxes.append(ob)

root, pool, line_width = card.build(LENGTH, WIDTH, THICK)
centre = Vector((0, 0, -THICK / 2))

# Light: a dark room that brightens toward the top, a broad key and a cool rim.
world = scene.world or bpy.data.worlds.new("Room")
scene.world = world
world.use_nodes = True
wn, wl = world.node_tree.nodes, world.node_tree.links
wn.clear()
coord = wn.new("ShaderNodeTexCoord")
split = wn.new("ShaderNodeSeparateXYZ")
wl.new(coord.outputs["Generated"], split.inputs[0])
ramp = wn.new("ShaderNodeValToRGB")
ramp.color_ramp.elements[0].position = 0.3
ramp.color_ramp.elements[0].color = (0.004, 0.005, 0.006, 1)
ramp.color_ramp.elements[1].position = 0.95
ramp.color_ramp.elements[1].color = (0.75, 0.8, 0.86, 1)
wl.new(split.outputs["Z"], ramp.inputs[0])
room = wn.new("ShaderNodeBackground")
wl.new(ramp.outputs[0], room.inputs["Color"])
wl.new(room.outputs[0], wn.new("ShaderNodeOutputWorld").inputs["Surface"])


def sun(name, color, angle):
    lamp = bpy.data.lights.new(name, "SUN")
    lamp.color, lamp.angle = color, math.radians(angle)
    ob = bpy.data.objects.new(name, lamp)
    scene.collection.objects.link(ob)
    return ob


key = sun("Key", (1.0, 0.99, 0.96), 34)
rim = sun("Rim", (0.8, 0.9, 1.0), 12)
camera_data = bpy.data.cameras.new("Camera")
camera_data.clip_start, camera_data.clip_end = 0.05, 3000
camera = bpy.data.objects.new("Camera", camera_data)
scene.collection.objects.link(camera)
scene.camera = camera

scene.render.engine = "CYCLES"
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
        scene.cycles.use_denoising = True
        if backend == "OPTIX":
            scene.cycles.denoiser = "OPTIX"
        break
scene.cycles.samples = args.samples or (16 if args.draft else 128)
scene.cycles.max_bounces = 6
scene.cycles.transparent_max_bounces = 16
width, height = SIZES[args.framing]
scene.render.resolution_x, scene.render.resolution_y = width, height
scene.render.resolution_percentage = 50 if args.draft else 100
scene.render.film_transparent = True
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGBA"
scene.render.image_settings.compression = 20
scene.render.use_persistent_data = True
scene.view_settings.view_transform = "AgX"
scene.view_settings.look = "AgX - Base Contrast"

# ------------------------------------------------------------------ the shot
hero_root = np.array([(where[hero_index] @ Vector(hero["root"][step_of(hero_index, f)] + hero["origin"]))[:] for f in range(total)])
followed = stage.blur(hero_root, 5.0)
run = hero_root[PARTS["vault"] - 1] - hero_root[0]
heading = math.degrees(math.atan2(run[1], run[0]))
tall = args.framing == "tall"
# The camera at the vault's side: ahead of the robot, to its right and above its
# waist. A portrait picture is too narrow to hold the card across it, so there
# the camera goes round to the card's end and the card stands upright at the last.
if tall:
    SIDE = {"az": heading - 50, "el": 13.0, "dist": 4.7, "lens": 50.0, "lift": 0.12}
    NEAR = {"az": -38.0, "el": 22.0, "dist": 26.0, "lens": 50.0, "lift": 0.0}  # the vault among its neighbours
    WHOLE = {"az": -7.0, "el": 47.0, "dist": 104.0, "lens": 50.0, "lift": 0.0}  # every station in view
    APART = {"az": -7.0, "el": 52.0, "dist": 142.0, "lens": 50.0, "lift": 0.0}  # the card seen as a thing
    SHOWN = {"az": -7.0, "el": 14.0, "dist": 112.0, "lens": 50.0, "lift": 0.0}  # its fans to the camera
    TURNED = Quaternion((0, 0, 1), math.radians(-27)) @ Quaternion((0, 1, 0), math.radians(-90)) @ Quaternion((1, 0, 0), math.radians(12))
else:
    SIDE = {"az": heading - 40, "el": 8.0, "dist": 5.6, "lens": 50.0, "lift": 0.0}
    NEAR = {"az": -64.0, "el": 19.0, "dist": 19.0, "lens": 50.0, "lift": 0.0}
    WHOLE = {"az": -82.0, "el": 40.0, "dist": 76.0, "lens": 50.0, "lift": 0.0}
    APART = {"az": -74.0, "el": 44.0, "dist": 108.0, "lens": 50.0, "lift": 0.0}
    SHOWN = {"az": -78.0, "el": 30.0, "dist": 102.0, "lens": 50.0, "lift": 0.0}
    # Half a turn in its own plane as it rolls over brings the lit edge to the
    # front; the roll stops where the fans and that edge both face the camera.
    TURNED = Quaternion((0, 0, 1), math.radians(-30)) @ Quaternion((1, 0, 0), math.radians(-150)) @ Quaternion((0, 0, 1), math.radians(180))


def blend(a, b, t):
    return {key: a[key] + (b[key] - a[key]) * t for key in a}


def reach(a, b, t):
    """Between two views, the distance by ratio so that a dolly starts as gently as it ends."""
    view = blend(a, b, t)
    view["dist"] = a["dist"] * (b["dist"] / a["dist"]) ** t
    return view


def shot(frame):
    """Camera and card for a frame."""
    followed_now = Vector(followed[min(frame, total - 1)]) + Vector((0, 0, 0.02))
    middle = Vector((0, 0, 0))
    view, target = dict(SIDE), followed_now
    if frame >= starts["reveal"]:
        view = reach(SIDE, NEAR, ease(span(frame, "reveal")))
    if frame >= starts["field"]:
        t = ease(span(frame, "field"))
        view = reach(NEAR, WHOLE, t)
        target = followed_now.lerp(middle, t)
    if frame >= starts["card"]:
        t = ease(span(frame, "card"))
        view = reach(WHOLE, APART, t)
        target = middle.lerp(centre, t)
    turned = ease(span(frame, "turn"))
    if frame >= starts["turn"]:
        view = reach(APART, SHOWN, turned)
        target = centre.copy()
    return view, target, turned


def frame_setup(frame):
    view, target, turned = shot(frame)
    az, el = math.radians(view["az"]), math.radians(view["el"])
    away = Vector((math.cos(az) * math.cos(el), math.sin(az) * math.cos(el), math.sin(el)))
    target = target + Vector((0, 0, view["lift"]))
    camera.location = target + away * view["dist"]
    camera.rotation_euler = away.to_track_quat("Z", "Y").to_euler()
    camera_data.lens = view["lens"]
    # The card turns about its own middle.
    turn = Quaternion().slerp(TURNED, turned)
    root.matrix_world = Matrix.Translation(centre) @ turn.to_matrix().to_4x4() @ Matrix.Translation(-centre)
    # Lights stand by the camera: the key over its right shoulder, the rim behind the scene.
    right = Vector((-math.sin(az), math.cos(az), 0))
    toward = Vector((math.cos(az), math.sin(az), 0))
    up = Vector((0, 0, 1))
    # Upright in a portrait picture, the card's fans face the camera squarely, so the key comes round to the front.
    front = turned if tall else 0.0
    key.rotation_euler = (-(right * 0.5 + toward * (0.55 + 0.75 * front) + up * (1.0 - 0.5 * front))).to_track_quat("-Z", "Y").to_euler()
    rim.rotation_euler = (-(-toward * 0.9 - right * 0.4 + up * 0.45)).to_track_quat("-Z", "Y").to_euler()
    shown = ease(span(frame, "clear", lead=4))
    key.data.energy = 2.3 + 1.1 * shown
    rim.data.energy = 1.5 + 1.1 * shown
    room.inputs["Strength"].default_value = 0.9 + 0.7 * shown
    # The pool of light on the floor opens from the vault to the whole card.
    opened = ease(min(1.0, (span(frame, "reveal", lead=4) + span(frame, "field", tail=12)) / 2)) if frame >= starts["reveal"] else 0.0
    pool.location = Vector(followed[min(frame, total - 1)]).lerp(Vector((0, 0, 0)), opened)
    pool.location.z = 0
    radius = 8.0 * (LENGTH * 2.2 / 8.0) ** opened
    pool.scale = (radius, radius, radius)
    line_width.outputs[0].default_value = max(0.006, 0.0011 * view["dist"])
    # Who is there: the vault from the start, the others from the dark, nobody after the clear.
    gone = ease(span(frame, "clear"))
    for value in sets[0]["opacity"]:
        value.outputs[0].default_value = 1.0 - gone
    arrived = ease(span(frame, "reveal", lead=3, tail=PARTS["reveal"] - 30))
    for value in sets[1]["opacity"]:
        value.outputs[0].default_value = arrived * (1.0 - gone)
    hidden = frame >= starts["turn"]
    others = frame < starts["reveal"]
    for k, mine in enumerate(robots):
        off = hidden or (others and k != hero_index)
        for ob in mine:
            ob.hide_render = off
            for child in ob.children:
                child.hide_render = off
        if not off:
            transforms = records[k]["transforms"][step_of(k, frame)]
            for ob, t in zip(mine, transforms):
                ob.matrix_world = where[k] @ Matrix(np.vstack((t, [0, 0, 0, 1])).tolist())
    for ob in boxes:
        ob.hide_render = hidden
    for ob in boxes:
        if ob.material_slots[0].material is sets[1]["materials"][box_mat.name]:
            ob.hide_render = hidden or others


if args.frames and "," in args.frames:
    wanted = [int(v) for v in args.frames.split(",")]
elif args.frames:
    bits = [int(v) for v in args.frames.split(":")]
    wanted = list(range(bits[0], bits[1] + 1, bits[2] if len(bits) > 2 else 1))
else:
    wanted = list(range(total))
target_dir = args.out / args.framing
target_dir.mkdir(parents=True, exist_ok=True)
(args.out / "timeline.json").write_text(json.dumps({
    "frameCount": total, "fps": 25, "starts": starts, "parts": PARTS,
    "stations": [{"skill": r["name"], "clip": r["clip"], "firstStep": first_step[k]} for k, r in enumerate(records)],
    "card": {"length": round(LENGTH, 2), "width": round(WIDTH, 2), "thickness": round(THICK, 2)},
}, indent=1))
for frame in wanted:
    frame_setup(frame)
    scene.render.filepath = str(target_dir / f"f_{frame:04d}.png")
    bpy.ops.render.render(write_still=True)
    print(f"frame {frame} of {total}", flush=True)
