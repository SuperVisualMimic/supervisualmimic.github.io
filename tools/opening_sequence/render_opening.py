"""Render the site's opening as one shot: the vault, the pull back to every
skill and on to 4,096 environments, the chip whose face they stand on, and the
graphics card that closes over it.

  blender -b G1_SCENE.blend --python render_opening.py -- SKILLS_DIR OUT_DIR \
      --visor VISOR_DIR [--framing wide|tall] [--draft] [--samples N] [--frames a:b:step]

``SKILLS_DIR`` holds one record per obstacle type as ``capture_skills.sh``
writes them, and ``hero.npz``, the opening's own vault. ``G1_SCENE.blend``
supplies the G1's visual meshes. Run inside Blender 4.2.

The shot, in frames:
  vault    the opening's vault, alone on a dark floor, the camera at its side
  sixteen  the camera draws back and the fifteen other skills come out of the dark
  grid     it keeps going until the sixteen have repeated into 4,096 environments,
           as many as the policy trains in at once
  chip     their floor is the face of a chip: its package comes into view, then the board
  build    the card closes over the chip: body, fins, vapour chamber, fans, lid
  turn     the card turns its fans to the camera and its lines of light come on

Writes ``OUT_DIR/<framing>/f_####.png`` on black, and ``timeline.json`` with
the frame at which each part starts."""

import argparse
import json
import math
import random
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
import studio  # noqa: E402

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
# The sixteen stations at the middle of the field, front row first; the same
# sixteen repeat over the whole of it. The opening's vault is HERO.
ROWS = [
    ["low_step", "cat_vault", "high_step", "low_climb_58"],
    ["speed_vault", "HERO", "hurdle", "low_roll_78"],
    ["high_climb_58", "low_climb_76", "high_roll_134", "jump_35"],
    ["low_climb_94", "high_climb_76", "low_roll_90", "high_climb_94"],
]
CELL = (11.6, 7.0)  # metres along and across an environment
GRID = 64  # environments each way: 4,096, the number the policy trains in
HOME = GRID // 2 - 2  # the first of the four middle cells
FIELD = (GRID * CELL[0], GRID * CELL[1])
UNIT = FIELD[0] / 30.0  # metres of scene to a millimetre of card: the chip is 30 mm long
CHIP = (30.0, FIELD[1] / UNIT)
STRIDE = 2  # control steps a frame: 25 frames a second of a 50 Hz rollout
FADE = 16  # control steps over which a robot leaves at the end of its run and returns at the start
PARTS = {"vault": 64, "sixteen": 50, "grid": 60, "chip": 48, "build": 80, "turn": 60, "rest": 6}
starts, total = {}, 0
for name, count in PARTS.items():
    starts[name] = total
    total += count


def ease(t):
    return stage.smooth(t)


def span(frame, part, lead=0, tail=0):
    """How far a frame is through a part, with frames of lead and tail taken off."""
    first = starts[part] + lead
    last = starts[part] + PARTS[part] - 1 - tail
    return min(1.0, max(0.0, (frame - first) / max(1, last - first)))


def between(x, low, high):
    return ease((x - low) / (high - low))


def cell_place(i, j):
    return Vector(((i - (GRID - 1) / 2) * CELL[0], (j - (GRID - 1) / 2) * CELL[1], 0))


# ---------------------------------------------------------------- the records
def load(name):
    record = np.load(args.skills / f"{name}.npz", allow_pickle=True)
    events = json.loads(str(record["events"]))
    root = record["qpos"][:, :3] - record["origin"]
    boxes = record["boxes"][record["groups"].astype(bool).any(axis=0)]
    enter = next(e["enter"] for e in events if e["enter"] is not None)
    leave = max(e["leave"] for e in events if e["leave"] is not None)
    return {"name": name, "transforms": record["transforms"], "root": root, "origin": record["origin"],
            "boxes": boxes, "enter": enter, "leave": leave, "mesh_names": record["mesh_names"], "clip": str(record["clip"]),
            "last": int(min(len(record["transforms"]) - 1, leave + 80))}


def station(record, column, row):
    """The rigid motion that carries a record onto its cell: its run along the
    field (every other row the other way), its obstacle at the cell's middle."""
    root = record["root"]
    way = root[min(len(root) - 1, record["leave"] + 40), :2] - root[max(0, record["enter"] - 60), :2]
    turn = -math.atan2(way[1], way[0]) + (0.0 if row % 2 else math.pi)
    middle = (root[record["enter"], :2] + root[min(len(root) - 1, record["leave"]), :2]) / 2 + record["origin"][:2]
    return Matrix.Translation(cell_place(HOME + column, HOME + row)) @ Matrix.Rotation(turn, 4, "Z") @ Matrix.Translation(
        (-middle[0], -middle[1], -record["origin"][2]))


hero = load("hero")
records, where = [], []
for row, names in enumerate(ROWS):
    for column, name in enumerate(names):
        record = hero if name == "HERO" else load(name)
        records.append(record)
        where.append(station(record, column, row))
hero_index = records.index(hero)
hero["last"] = len(hero["transforms"]) - 1

# When each record plays. The vault is timed so that the robot is over the box
# in the middle of its part; the fifteen others cross their obstacles one after
# another while the camera rises. A run that has ended starts again, as an
# episode does in training; the copies further out run on clocks of their own.
first_step = [0] * len(records)
first_step[hero_index] = max(0, hero["enter"] - STRIDE * 27)
order = [k for k in range(len(records)) if k != hero_index]
for n, k in enumerate(order):
    crossing = 22 + (n * 11) % 78
    first_step[k] = records[k]["enter"] - STRIDE * crossing - STRIDE * 6
COPIES = 3
rng = random.Random(4096)
phase = [[rng.randrange(records[k]["last"]) for k in range(len(records))] for _ in range(COPIES)]


def playhead(k, copy, frame):
    """The control step a robot shows, and how solid it is: it fades at the end
    of a run and returns at the start. Copy 0 is the middle sixteen."""
    last = records[k]["last"]
    if copy == 0:
        since = frame if k == hero_index else frame - starts["sixteen"]
        raw = first_step[k] + STRIDE * since
        if raw <= last:
            return max(0, raw), 1.0 - between(raw, last - FADE, last)
        raw -= last
    else:
        raw = phase[copy - 1][k] + STRIDE * frame
    wrapped = raw % last
    return wrapped, min(between(wrapped, 0, FADE), 1.0 - between(wrapped, last - FADE, last))


# ------------------------------------------------------------------ the scene
scene = bpy.context.scene
parts, head = stage.robot(hero["mesh_names"], args.visor)
trims = list(head.children)
pool = bpy.data.objects.new("Pool of light", None)
scene.collection.objects.link(pool)


def fading(mat, pooled):
    """Let a material fade: by a value for all who wear it, by each object's
    own alpha, and (for all but the vault) by the pool of light, outside which
    nobody is there yet. Returns the value's node."""
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    out = nodes["Material Output"]
    surface = out.inputs["Surface"].links[0].from_socket
    mix = nodes.new("ShaderNodeMixShader")
    clear = nodes.new("ShaderNodeBsdfTransparent")
    value = nodes.new("ShaderNodeValue")
    value.outputs[0].default_value = 1.0
    own = nodes.new("ShaderNodeObjectInfo")
    both = nodes.new("ShaderNodeMath")
    both.operation = "MULTIPLY"
    links.new(value.outputs[0], both.inputs[0])
    links.new(own.outputs["Alpha"], both.inputs[1])
    factor = both.outputs[0]
    if pooled:
        coord = nodes.new("ShaderNodeTexCoord")
        coord.object = pool
        distance = nodes.new("ShaderNodeVectorMath")
        distance.operation = "LENGTH"
        links.new(coord.outputs["Object"], distance.inputs[0])
        inside = nodes.new("ShaderNodeMapRange")
        inside.interpolation_type = "SMOOTHERSTEP"
        inside.inputs["From Min"].default_value, inside.inputs["From Max"].default_value = 0.5, 0.82
        inside.inputs["To Min"].default_value, inside.inputs["To Max"].default_value = 1.0, 0.0
        links.new(distance.outputs["Value"], inside.inputs["Value"])
        lit = nodes.new("ShaderNodeMath")
        lit.operation = "MULTIPLY"
        links.new(factor, lit.inputs[0])
        links.new(inside.outputs["Result"], lit.inputs[1])
        factor = lit.outputs[0]
    links.new(factor, mix.inputs["Fac"])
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
    sets.append({"materials": made, "opacity": [fading(mat, group == 1) for mat in made.values()]})


def dress(ob, group):
    for slot in ob.material_slots:
        wanted = sets[group]["materials"][slot.material.name.split(".")[0]]
        slot.link = "OBJECT"
        slot.material = wanted


def robot_copy(holder):
    mine = [ob.copy() for ob in parts]
    mine_trims = [ob.copy() for ob in trims]
    for ob in mine + mine_trims:
        holder.objects.link(ob)
        dress(ob, 1)
    for trim in mine_trims:
        trim.parent = mine[parts.index(head)]
    return mine, mine_trims


# The middle sixteen stand in the scene itself.
robots, robot_trims, boxes = [], [], []
for k, record in enumerate(records):
    if k == hero_index:
        mine, mine_trims = parts, trims
        for ob in mine + mine_trims:
            dress(ob, 0)
    else:
        mine, mine_trims = robot_copy(scene.collection)
    robots.append(mine)
    robot_trims.append(mine_trims)
    made = []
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
        dress(ob, 0 if k == hero_index else 1)
        made.append(ob)
    boxes.append(made)

# Every other cell of the field shows one of three copies of its station, each
# copy on its own clock. A copy lives in a collection of its own, outside the
# scene, and the cells are instances of it.
copies = []
for n in range(COPIES):
    for k, record in enumerate(records):
        holder = bpy.data.collections.new(f"Station {k} copy {n + 1}")
        mine, mine_trims = robot_copy(holder)
        for box in boxes[k]:
            twin = box.copy()
            holder.objects.link(twin)
            dress(twin, 1)
        copies.append({"record": k, "copy": n + 1, "holder": holder, "robot": mine, "trims": mine_trims})
field = bpy.data.collections.new("Environments")
scene.collection.children.link(field)
for j in range(GRID):
    for i in range(GRID):
        column, row = (i - HOME) % 4, (j - HOME) % 4
        if HOME <= i < HOME + 4 and HOME <= j < HOME + 4:
            continue
        cell = bpy.data.objects.new(f"Environment {i}.{j}", None)
        cell.instance_type = "COLLECTION"
        cell.instance_collection = copies[rng.randrange(COPIES) * len(records) + row * 4 + column]["holder"]
        cell.location = cell_place(i, j) - cell_place(HOME + column, HOME + row)
        field.objects.link(cell)

# The card, with the field as the face of its chip.
face, pool_node, floor = card.silicon("Card chip face", UNIT, CELL)
pool_node.object = pool
gpu = card.build(UNIT, CHIP, face)
root, groups = gpu["root"], gpu["groups"]
LONG = gpu["size"][0]
WATT = LONG * LONG  # what a light one card's length away needs to do what a watt does at a metre
centre = Vector((0, 0, (card.TOP + card.BOTTOM) / 2 * UNIT))
members = {name: [ob for ob in group.children_recursive if ob.type == "MESH"] for name, group in groups.items()}
around_chip = [ob for ob in members["board"] if ob is not gpu["die"]]

# Light. On the field: a dark room that brightens toward the top, a broad key
# and a cool rim, as in the site's other sequences. On the card: a black studio
# with long strips of light. One gives way to the other as the chip comes into view.
sky = studio.room(0.9)


def sun(name, color, angle):
    lamp = bpy.data.lights.new(name, "SUN")
    lamp.color, lamp.angle = color, math.radians(angle)
    ob = bpy.data.objects.new(name, lamp)
    scene.collection.objects.link(ob)
    return ob


key = sun("Key", (1.0, 0.99, 0.96), 34)
rim = sun("Rim", (0.8, 0.9, 1.0), 12)
strips = {
    "top": (studio.strip("Top", (3.2 * LONG, 0.8 * LONG)), 34),
    "back": (studio.strip("Back", (3.0 * LONG, 0.35 * LONG)), 190),
    "left": (studio.strip("Left", (0.45 * LONG, 1.7 * LONG)), 110),
    "right": (studio.strip("Right", (0.35 * LONG, 1.5 * LONG)), 55),
    "front": (studio.strip("Front", (1.6 * LONG, 0.5 * LONG)), 7),
}
# The chip's own light on whatever comes down over it.
chip_light = studio.strip("Chip light", (CHIP[0] * UNIT, CHIP[1] * UNIT), (0.4, 0.86, 1.0))
chip_light.location = (0, 0, 0.15 * UNIT)
chip_light.rotation_euler = (math.pi, 0, 0)
chip_light.visible_camera = False

camera_data = bpy.data.cameras.new("Camera")
camera_data.clip_start, camera_data.clip_end = 0.05, 60 * LONG
camera = bpy.data.objects.new("Camera", camera_data)
scene.collection.objects.link(camera)
scene.camera = camera
studio.cycles(args.samples or (16 if args.draft else 128), SIZES[args.framing], args.draft)
studio.glow(threshold=6.0, size=7)

# ------------------------------------------------------------------ the shot
hero_root = np.array([(where[hero_index] @ Vector(hero["root"][min(hero["last"], first_step[hero_index] + STRIDE * f)] + hero["origin"]))[:]
                      for f in range(total)])
followed = stage.blur(hero_root, 5.0)
run = hero_root[PARTS["vault"] - 1] - hero_root[0]
heading = math.degrees(math.atan2(run[1], run[0]))
tall = args.framing == "tall"
# Views: where the camera is from what it looks at (bearing, height, distance
# in metres) and how shallow its focus is. A portrait picture is too narrow to
# hold the card across it, so there the camera goes round to the card's end and
# the card stands upright at the last.
if tall:
    SIDE = {"az": heading - 50, "el": 13.0, "dist": 4.7, "lift": 0.12, "shallow": 0.0}
    SIXTEEN = {"az": -20.0, "el": 42.0, "dist": 104.0, "lift": 0.0, "shallow": 0.0}
    WHOLE = {"az": -6.0, "el": 56.0, "dist": 1500.0, "lift": 0.0, "shallow": 0.0}
    BOARD = {"az": -16.0, "el": 44.0, "dist": 1.02 * LONG, "lift": 0.0, "shallow": 0.011}
    CLOSED = {"az": -24.0, "el": 36.0, "dist": 2.1 * LONG, "lift": 0.0, "shallow": 0.009}
    SHOWN = {"az": 0.0, "el": 6.0, "dist": 2.05 * LONG, "lift": 0.0, "shallow": 0.004}
    TURNED = Quaternion((0, 0, 1), math.radians(26)) @ Quaternion((0, 1, 0), math.radians(90)) @ Quaternion((0, 0, 1), math.radians(-8))
else:
    SIDE = {"az": heading - 40, "el": 8.0, "dist": 5.6, "lift": 0.0, "shallow": 0.0}
    SIXTEEN = {"az": -80.0, "el": 38.0, "dist": 84.0, "lift": 0.0, "shallow": 0.0}
    WHOLE = {"az": -88.0, "el": 52.0, "dist": 1250.0, "lift": 0.0, "shallow": 0.0}
    BOARD = {"az": -72.0, "el": 40.0, "dist": 0.66 * LONG, "lift": 0.0, "shallow": 0.011}
    CLOSED = {"az": -64.0, "el": 34.0, "dist": 1.32 * LONG, "lift": 0.0, "shallow": 0.009}
    SHOWN = {"az": -90.0, "el": 13.0, "dist": 2.05 * LONG, "lift": 0.0, "shallow": 0.004}
    # Tilted up toward the camera and turned a little, its lit edge along the bottom.
    TURNED = Quaternion((0, 0, 1), math.radians(-27)) @ Quaternion((1, 0, 0), math.radians(50))

KEYS = [(0, SIDE), (starts["sixteen"] + 4, SIDE), (starts["grid"], SIXTEEN), (starts["chip"], WHOLE), (starts["build"], BOARD),
        (starts["turn"], CLOSED), (starts["rest"], SHOWN), (total - 1, SHOWN)]


def track(points, sigma=6.0):
    """A value for every frame from (frame, value) points: straight between
    them, then smoothed so that the camera never stops and starts."""
    frames = np.arange(total)
    return stage.blur(np.interp(frames, [p[0] for p in points], [p[1] for p in points]), sigma)


path = {name: track([(f, v[name]) for f, v in KEYS]) for name in ("az", "el", "lift", "shallow")}
path["dist"] = np.exp(track([(f, math.log(v["dist"])) for f, v in KEYS]))
with_hero = track([(0, 1.0), (starts["sixteen"] + 4, 1.0), (starts["grid"] + 10, 0.0), (total - 1, 0.0)])
with_card = track([(0, 0.0), (starts["chip"], 0.0), (starts["build"], 1.0), (total - 1, 1.0)])

# How the card comes together: each part's place before it arrives (millimetres
# along the card's thickness) and the stretch of the build in which it travels.
ARRIVALS = {
    "body": (-260.0, 0.0, 0.42),
    "stack_left": (330.0, 0.08, 0.52),
    "stack_right": (330.0, 0.14, 0.58),
    "chamber": (380.0, 0.26, 0.68),
    "fan_left": (430.0, 0.42, 0.82),
    "fan_right": (430.0, 0.46, 0.86),
    "lid": (480.0, 0.58, 1.0),
}
COVERED = 0.7  # of the build: the chamber is down and the chip is out of sight
spin, angle = [], 0.0
for f in range(total):
    angle += math.radians(9.0) * between(f, starts["build"] + 0.8 * PARTS["build"], starts["build"] + 0.8 * PARTS["build"] + 36)
    spin.append(angle)


def frame_setup(frame):
    az, el, dist = math.radians(path["az"][frame]), math.radians(path["el"][frame]), float(path["dist"][frame])
    away = Vector((math.cos(az) * math.cos(el), math.sin(az) * math.cos(el), math.sin(el)))
    on_floor = Vector(followed[frame]) * float(with_hero[frame])
    target = on_floor + Vector((0, 0, 0.02 * with_hero[frame])) + centre * float(with_card[frame]) + Vector((0, 0, path["lift"][frame]))
    camera.location = target + away * dist
    camera.rotation_euler = away.to_track_quat("Z", "Y").to_euler()
    camera_data.lens = 50.0
    studio.focus(camera_data, dist, float(path["shallow"][frame]) if path["shallow"][frame] > 2e-4 else 0.0)

    # The card: its parts arrive, then it turns about its own middle.
    built = span(frame, "build")
    for name, (start, begin, end) in ARRIVALS.items():
        t = min(1.0, max(0.0, (built - begin) / (end - begin))) if frame >= starts["build"] else 0.0
        groups[name].location = (0, 0, start * (1.0 - t) ** 3)
        for ob in members[name]:
            ob.hide_render = t <= 0.0
    # From a robot's height the parts of the board would stand on the horizon like buildings.
    for ob in around_chip:
        ob.hide_render = dist < 250.0
    turned = ease(span(frame, "turn"))
    root.matrix_world = Matrix.Translation(centre) @ Quaternion().slerp(TURNED, turned).to_matrix().to_4x4() @ Matrix.Translation(-centre)
    for rotor, way in zip(gpu["fans"], (1, -1)):
        rotor.rotation_euler = (0, 0, way * (0.3 + spin[frame]))
    lit = between(frame, starts["turn"] - 8, starts["turn"] + 16)
    gpu["lights"]["lines"].default_value = 14.0 * lit
    gpu["lights"]["edge"].default_value = 9.0 * lit

    # Lights stand by the camera. The field's give way to the studio's as the chip comes into view.
    right = Vector((-math.sin(az), math.cos(az), 0))
    toward = Vector((math.cos(az), math.sin(az), 0))
    up = Vector((0, 0, 1))
    front = turned if tall else 0.0
    key.rotation_euler = (-(right * 0.5 + toward * 0.55 + up)).to_track_quat("-Z", "Y").to_euler()
    rim.rotation_euler = (-(-toward * 0.9 - right * 0.4 + up * 0.45)).to_track_quat("-Z", "Y").to_euler()
    outdoors = 1.0 - between(frame, starts["chip"] - 14, starts["chip"] + 8)
    key.data.energy = 2.3 * outdoors
    rim.data.energy = 1.5 * outdoors
    sky.default_value = 0.9 * outdoors
    indoors = between(frame, starts["chip"] - 10, starts["chip"] + 22) * (0.42 + 0.58 * between(built, 0.3, 1.0))
    studio.aim(strips["top"][0], centre + (up * 1.7 - toward * (0.25 - 1.6 * front)) * LONG, centre)
    studio.aim(strips["back"][0], centre + (up * 0.75 - toward * 1.9) * LONG, centre)
    studio.aim(strips["left"][0], centre + (-right * 1.9 + up * 0.35 - toward * 0.5) * LONG, centre)
    studio.aim(strips["right"][0], centre + (right * 2.0 + up * 0.5 + toward * 0.3) * LONG, centre)
    studio.aim(strips["front"][0], centre + (toward * 2.0 + up * 0.1 - right * 0.9) * LONG, centre)
    for light, watts in strips.values():
        light.data.energy = watts * WATT * indoors
    # Lying flat, the card mirrors the strips above and behind it straight into the lens: hold those back until it turns.
    strips["back"][0].data.energy *= 0.3 + 0.7 * turned
    strips["top"][0].data.energy *= 0.6 + 0.4 * turned
    chip_light.data.energy = 6.0 * WATT * between(frame, starts["grid"] + 30, starts["chip"] + 10) * (1.0 - between(built, 0.5, COVERED))

    # The floor: a pool of light that opens with the camera's distance, the
    # metre grid giving way to the environments' cells and then to silicon.
    pool.location = (on_floor.x, on_floor.y, 0)
    radius = min(2600.0, max(8.0, 1.43 * dist))
    pool.scale = (radius, radius, radius)
    floor["line"].default_value = max(0.006, 0.0011 * dist)
    floor["grid"].default_value = 1.0 - between(dist, 60, 170)
    floor["cells"].default_value = between(dist, 40, 130)
    floor["cell line"].default_value = min(1.3, max(0.05, 0.0016 * dist))
    floor["far"].default_value = between(dist, 150, 950)
    floor["time"].default_value = float(frame)

    # Who is there: the vault from the start, the fifteen others once the camera
    # draws back, everyone further out as the pool of light reaches them, and
    # nobody once the chip is covered.
    arrived = ease(span(frame, "sixteen", lead=3, tail=PARTS["sixteen"] - 30))
    for value in sets[1]["opacity"]:
        value.outputs[0].default_value = arrived
    covered = frame >= starts["build"] + COVERED * PARTS["build"]
    alone = frame < starts["sixteen"]
    for k, mine in enumerate(robots):
        off = covered or (alone and k != hero_index)
        for ob in mine + robot_trims[k] + boxes[k]:
            ob.hide_render = off
        if not off:
            step, solid = playhead(k, 0, frame)
            for ob, t in zip(mine, records[k]["transforms"][step]):
                ob.matrix_world = where[k] @ Matrix(np.vstack((t, [0, 0, 0, 1])).tolist())
            for ob in mine + robot_trims[k]:
                ob.color = (1, 1, 1, solid)
    field.hide_render = covered or alone
    if not field.hide_render:
        for twin in copies:
            k = twin["record"]
            step, solid = playhead(k, twin["copy"], frame)
            for ob, t in zip(twin["robot"], records[k]["transforms"][step]):
                ob.matrix_world = where[k] @ Matrix(np.vstack((t, [0, 0, 0, 1])).tolist())
            for ob in twin["robot"] + twin["trims"]:
                ob.color = (1, 1, 1, solid)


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
    "environments": GRID * GRID,
    "stations": [{"skill": r["name"], "clip": r["clip"], "firstStep": first_step[k]} for k, r in enumerate(records)],
    "card": {"length": round(gpu["size"][0], 1), "width": round(gpu["size"][1], 1), "thickness": round(gpu["size"][2], 1),
             "metresPerMillimetre": round(UNIT, 3)},
}, indent=1))
for frame in wanted:
    frame_setup(frame)
    scene.render.filepath = str(target_dir / f"f_{frame:04d}.png")
    bpy.ops.render.render(write_still=True)
    print(f"frame {frame} of {total}", flush=True)
