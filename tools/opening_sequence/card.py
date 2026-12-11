"""A graphics card built from primitives, for the site's opening: a two-fan,
flow-through card in the manner of the one the policies were trained on, with
no maker's marks. It is modelled in millimetres, part by part, so that it can
be shown open: the board with the chip at its middle, the shell's body, the
two stacks of fins, the vapour chamber with its heat pipes, the fans, the lid.

The chip's face is the floor the robots train on: the card's origin is the
middle of that face, +z toward the fans. ``build(metres_per_mm)`` scales the
card so that the chip is as large as the field of environments.

Used inside Blender 4.2 by ``render_opening.py``."""

import math
import random

import bmesh
import bpy
from mathutils import Matrix, Vector

# Millimetres.
LENGTH, WIDTH = 304.0, 137.0
TOP, BOTTOM = 18.0, -22.0  # the fan face and the back face
WALL = 3.2
CORNER = 14.0
BORDER = 6.0  # frame around the openings of a face
ARM = 5.0  # width of the frame's diagonal bars
SKIN = 2.0  # thickness of a face
FAN_X = 84.0
FAN_Z = 10.5  # mid-plane of the fans' blades
BOARD = (118.0, 112.0)
BOARD_TOP = -2.8


# ------------------------------------------------------------------ outlines
def rounded_rect(length, width, radius, steps=10):
    points = []
    for cx, cy, start in ((length / 2 - radius, width / 2 - radius, 0), (-length / 2 + radius, width / 2 - radius, 90),
                          (-length / 2 + radius, -width / 2 + radius, 180), (length / 2 - radius, -width / 2 + radius, 270)):
        for k in range(steps + 1):
            a = math.radians(start + 90 * k / steps)
            points.append((cx + radius * math.cos(a), cy + radius * math.sin(a)))
    return points


def circle(radius, count=96, centre=(0, 0)):
    return [(centre[0] + radius * math.cos(2 * math.pi * k / count), centre[1] + radius * math.sin(2 * math.pi * k / count))
            for k in range(count)]


def fillet(points, radii, steps=6):
    """Round the corners of a polygon."""
    out = []
    count = len(points)
    for i, point in enumerate(points):
        radius = radii[i] if isinstance(radii, (list, tuple)) else radii
        p = Vector(point)
        a, b = Vector(points[i - 1]) - p, Vector(points[(i + 1) % count]) - p
        if radius <= 0:
            out.append((p.x, p.y))
            continue
        la, lb = a.length, b.length
        a.normalize()
        b.normalize()
        half = a.angle(b) / 2
        reach = min(radius / math.tan(half), la * 0.45, lb * 0.45)
        radius = reach * math.tan(half)
        centre = p + (a + b).normalized() * (radius / math.sin(half))
        start, end = p + a * reach, p + b * reach
        a0 = math.atan2(start.y - centre.y, start.x - centre.x)
        a1 = math.atan2(end.y - centre.y, end.x - centre.x)
        sweep = (a1 - a0 + math.pi) % (2 * math.pi) - math.pi
        for k in range(steps + 1):
            angle = a0 + sweep * k / steps
            out.append((centre.x + radius * math.cos(angle), centre.y + radius * math.sin(angle)))
    return out


def mirrored(points):
    return [(-x, y) for x, y in points][::-1]


def flipped(points):
    return [(x, -y) for x, y in points][::-1]


HALF = WIDTH / 2 - BORDER
REACH = LENGTH / 2 - BORDER
TIP = ARM * math.sqrt(2)


def window():
    """The opening at the right-hand end of a face: fins show through it, and
    on the fan face it holds a fan. Its inner edges are the frame's diagonals."""
    return fillet([(TIP, 0), (TIP + HALF, -HALF), (REACH, -HALF), (REACH, HALF), (TIP + HALF, HALF)],
                  [3.0, 6.0, CORNER - BORDER, CORNER - BORDER, 6.0])


def panel(inset=0.0):
    """The triangle between the diagonals at the upper long edge."""
    d = inset * (1 + math.sqrt(2))
    return fillet([(0, inset * math.sqrt(2)), (HALF - d, HALF - inset), (-HALF + d, HALF - inset)],
                  [2.5 - inset, 4.0 - inset, 4.0 - inset])


def half_height(x):
    """How far a fin at this distance along the card reaches across it."""
    x = abs(x)
    reach = min(HALF, x - TIP) - 0.8
    corner = CORNER - BORDER
    if x > REACH - corner:
        reach = min(reach, HALF - corner + math.sqrt(max(0.0, corner ** 2 - (x - (REACH - corner)) ** 2)) - 0.8)
    return reach


# -------------------------------------------------------------------- meshes
def _object(name, bm, mat, parent, smooth=False):
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    if smooth:
        for poly in mesh.polygons:
            poly.use_smooth = True
    ob = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(ob)
    ob.parent = parent
    mesh.materials.append(mat)
    return ob


def prism(name, outline, z0, z1, mat, parent, bevel=0.0, holes=(), segments=3):
    """Extrude a flat outline (and holes cut from it) between two heights."""
    bm = bmesh.new()
    loops = []
    for ring in (outline, *holes):
        verts = [bm.verts.new((x, y, z0)) for x, y in ring]
        loops.append([bm.edges.new((a, b)) for a, b in zip(verts, verts[1:] + verts[:1])])
    bmesh.ops.triangle_fill(bm, use_beauty=True, use_dissolve=False, edges=[e for loop in loops for e in loop])
    bmesh.ops.dissolve_limit(bm, angle_limit=math.radians(1), verts=bm.verts, edges=bm.edges)
    extruded = bmesh.ops.extrude_face_region(bm, geom=list(bm.faces))
    bmesh.ops.translate(bm, vec=(0, 0, z1 - z0), verts=[g for g in extruded["geom"] if isinstance(g, bmesh.types.BMVert)])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    ob = _object(name, bm, mat, parent)
    if bevel:
        mod = ob.modifiers.new("Edges", "BEVEL")
        mod.width, mod.segments, mod.limit_method, mod.angle_limit = bevel, segments, "ANGLE", math.radians(35)
        mod.harden_normals = True
        for poly in ob.data.polygons:
            poly.use_smooth = True
    return ob


def box(name, size, location, mat, parent, bevel=0.0, turn=0.0):
    half = [s / 2 for s in size]
    outline = [(-half[0], -half[1]), (half[0], -half[1]), (half[0], half[1]), (-half[0], half[1])]
    ob = prism(name, outline, -half[2], half[2], mat, parent, bevel)
    ob.location = location
    ob.rotation_euler = (0, 0, turn)
    return ob


def boxes(name, items, mat, parent):
    """Many plain boxes as one mesh: (centre, size) each."""
    bm = bmesh.new()
    for centre, size in items:
        made = bmesh.ops.create_cube(bm, size=1.0)
        bmesh.ops.scale(bm, vec=size, verts=made["verts"])
        bmesh.ops.translate(bm, vec=centre, verts=made["verts"])
    return _object(name, bm, mat, parent)


def tube(name, start, end, radius, mat, parent, sides=20):
    """A round bar along x."""
    bm = bmesh.new()
    made = bmesh.ops.create_cone(bm, cap_ends=True, segments=sides, radius1=radius, radius2=radius, depth=abs(end - start))
    bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=Matrix.Rotation(math.pi / 2, 3, "Y"), verts=made["verts"])
    ob = _object(name, bm, mat, parent, smooth=True)
    for poly in ob.data.polygons:
        poly.use_smooth = abs(poly.normal.x) < 0.5
    ob.location = ((start + end) / 2, 0, 0)
    return ob


# ----------------------------------------------------------------- materials
def finish(name, color, rough, metal=1.0, coat=0.0, aniso=0.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    node = mat.node_tree.nodes["Principled BSDF"]
    node.inputs["Base Color"].default_value = (*color, 1)
    node.inputs["Metallic"].default_value = metal
    node.inputs["Roughness"].default_value = rough
    node.inputs["Coat Weight"].default_value = coat
    node.inputs["Coat Roughness"].default_value = 0.12
    node.inputs["Anisotropic"].default_value = aniso
    return mat


def blasted(name, color, rough, amount=0.06):
    """Bead-blasted metal: the same finish with a grain in its roughness, so a
    long highlight breaks up as it does on the real thing."""
    mat = finish(name, color, rough)
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    coord = nodes.new("ShaderNodeTexCoord")
    noise = nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 3.0
    noise.inputs["Detail"].default_value = 6.0
    links.new(coord.outputs["Object"], noise.inputs["Vector"])
    spread = nodes.new("ShaderNodeMapRange")
    spread.inputs["To Min"].default_value, spread.inputs["To Max"].default_value = rough - amount, rough + amount
    links.new(noise.outputs["Fac"], spread.inputs["Value"])
    links.new(spread.outputs["Result"], nodes["Principled BSDF"].inputs["Roughness"])
    return mat


def _mixer(nodes, kind="Color", blend="MIX"):
    """A Mix node and its sockets for one kind of data: (node, factor, a, b, result)."""
    node = nodes.new("ShaderNodeMix")
    node.data_type = {"Color": "RGBA", "Float": "FLOAT"}[kind]
    if kind == "Color":
        node.blend_type = blend
    pick = lambda sockets, label: next(s for s in sockets if s.identifier == label)
    return (node, pick(node.inputs, "Factor_Float"), pick(node.inputs, f"A_{kind}"), pick(node.inputs, f"B_{kind}"),
            pick(node.outputs, f"Result_{kind}"))


def glowing(name, color, strength):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    node = mat.node_tree.nodes["Principled BSDF"]
    node.inputs["Base Color"].default_value = (0.02, 0.02, 0.02, 1)
    node.inputs["Emission Color"].default_value = (*color, 1)
    node.inputs["Emission Strength"].default_value = strength
    return mat, node.inputs["Emission Strength"]


def traced(name):
    """A black circuit board: runs of fine parallel traces under the mask."""
    mat = finish(name, (0.006, 0.008, 0.009), 0.33, 0.0, coat=0.35)
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    bsdf = nodes["Principled BSDF"]
    coord = nodes.new("ShaderNodeTexCoord")
    cells = nodes.new("ShaderNodeTexVoronoi")
    cells.distance = "CHEBYCHEV"
    cells.inputs["Scale"].default_value = 0.06
    links.new(coord.outputs["Object"], cells.inputs["Vector"])
    split = nodes.new("ShaderNodeSeparateXYZ")
    links.new(coord.outputs["Object"], split.inputs[0])
    pick = nodes.new("ShaderNodeSeparateColor")
    links.new(cells.outputs["Color"], pick.inputs[0])

    def lines(axis):
        wave = nodes.new("ShaderNodeMath")
        wave.operation = "MULTIPLY"
        wave.inputs[1].default_value = 2.2
        links.new(split.outputs[axis], wave.inputs[0])
        fract = nodes.new("ShaderNodeMath")
        fract.operation = "FRACT"
        links.new(wave.outputs[0], fract.inputs[0])
        on = nodes.new("ShaderNodeMath")
        on.operation = "GREATER_THAN"
        on.inputs[1].default_value = 0.55
        links.new(fract.outputs[0], on.inputs[0])
        return on.outputs[0]

    way = nodes.new("ShaderNodeMath")
    way.operation = "GREATER_THAN"
    way.inputs[1].default_value = 0.5
    links.new(pick.outputs[0], way.inputs[0])
    _, factor, a, b, chosen = _mixer(nodes, "Float")
    links.new(way.outputs[0], factor)
    links.new(lines("X"), a)
    links.new(lines("Y"), b)
    # A third of the board carries no traces at all.
    bare = nodes.new("ShaderNodeMath")
    bare.operation = "GREATER_THAN"
    bare.inputs[1].default_value = 0.33
    links.new(pick.outputs[1], bare.inputs[0])
    trace = nodes.new("ShaderNodeMath")
    trace.operation = "MULTIPLY"
    links.new(chosen, trace.inputs[0])
    links.new(bare.outputs[0], trace.inputs[1])
    _, factor, a, b, tinted = _mixer(nodes)
    a.default_value = (0.006, 0.008, 0.009, 1)
    b.default_value = (0.02, 0.026, 0.028, 1)
    links.new(trace.outputs[0], factor)
    links.new(tinted, bsdf.inputs["Base Color"])
    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.25
    bump.inputs["Distance"].default_value = 0.05
    links.new(trace.outputs[0], bump.inputs["Height"])
    links.new(bump.outputs[0], bsdf.inputs["Normal"])
    return mat


def silicon(name, metres_per_mm, cell):
    """The chip's face. From a robot's height it is the studio's floor, dark
    with a metre grid and a pool of light; from far off the environments' cells
    show instead, and it takes the sheen of silicon and flickers cell by cell.
    Returns the material, the pool of light's node (give it an empty: its place
    is the pool's centre, its scale the radius) and the values to set by frame."""
    mat = finish(name, (0.03, 0.034, 0.04), 0.58, 0.2)
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    bsdf = nodes["Principled BSDF"]

    def value(label, default):
        node = nodes.new("ShaderNodeValue")
        node.name = node.label = label
        node.outputs[0].default_value = default
        return node.outputs[0]

    def maths(op, a, b=None, clamp=False):
        node = nodes.new("ShaderNodeMath")
        node.operation, node.use_clamp = op, clamp
        for socket, given in zip(node.inputs, (a, b)):
            if given is None:
                continue
            if isinstance(given, (int, float)):
                socket.default_value = given
            else:
                links.new(given, socket)
        return node.outputs[0]

    def mix(a, b, factor, blend="MIX"):
        _, f, first, second, result = _mixer(nodes, "Color", blend)
        for socket, given in ((first, a), (second, b), (f, factor)):
            if isinstance(given, tuple):
                socket.default_value = (*given, 1)
            elif isinstance(given, (int, float)):
                socket.default_value = given
            else:
                links.new(given, socket)
        return result

    values = {"line": value("Line width", 0.012), "grid": value("Metre grid", 1.0), "cells": value("Cells", 0.0),
              "cell line": value("Cell line width", 0.05), "far": value("Far", 0.0), "time": value("Time", 0.0)}
    coord = nodes.new("ShaderNodeTexCoord")
    metres = nodes.new("ShaderNodeVectorMath")
    metres.operation = "SCALE"
    metres.inputs["Scale"].default_value = metres_per_mm
    links.new(coord.outputs["Object"], metres.inputs[0])
    split = nodes.new("ShaderNodeSeparateXYZ")
    links.new(metres.outputs["Vector"], split.inputs[0])

    def lines(axis, period, width, shift=0.0):
        fract = maths("FRACT", maths("ADD", maths("DIVIDE", split.outputs[axis], period), shift))
        centred = maths("ABSOLUTE", maths("SUBTRACT", fract, 0.5))
        return maths("GREATER_THAN", centred, maths("SUBTRACT", 0.5, maths("DIVIDE", width, period)))

    grid = maths("MULTIPLY", maths("MAXIMUM", lines("X", 1.0, values["line"]), lines("Y", 1.0, values["line"])), values["grid"])
    cells = maths("MULTIPLY", maths("MAXIMUM", lines("X", cell[0], values["cell line"]), lines("Y", cell[1], values["cell line"])),
                  values["cells"])
    line = maths("MAXIMUM", grid, cells, clamp=True)

    pool = nodes.new("ShaderNodeTexCoord")
    pool.name = "Pool"
    distance = nodes.new("ShaderNodeVectorMath")
    distance.operation = "LENGTH"
    links.new(pool.outputs["Object"], distance.inputs[0])
    lit = nodes.new("ShaderNodeMapRange")
    lit.interpolation_type = "SMOOTHERSTEP"
    lit.inputs["From Min"].default_value, lit.inputs["From Max"].default_value = 0.25, 1.0
    lit.inputs["To Min"].default_value, lit.inputs["To Max"].default_value = 1.0, 0.0
    links.new(distance.outputs["Value"], lit.inputs["Value"])
    lit = lit.outputs["Result"]

    # Silicon: a hue that shifts with the angle of view and from region to region.
    def cell_index(size):
        scaled = nodes.new("ShaderNodeVectorMath")
        scaled.operation = "DIVIDE"
        scaled.inputs[1].default_value = (size[0], size[1], 1.0)
        links.new(metres.outputs["Vector"], scaled.inputs[0])
        floor = nodes.new("ShaderNodeVectorMath")
        floor.operation = "FLOOR"
        links.new(scaled.outputs["Vector"], floor.inputs[0])
        return floor.outputs["Vector"]

    def random(vector):
        node = nodes.new("ShaderNodeTexWhiteNoise")
        node.noise_dimensions = "2D"
        links.new(vector, node.inputs["Vector"])
        return node.outputs["Value"]

    here = cell_index(cell)
    region = random(cell_index((cell[0] * 8, cell[1] * 16)))
    block = random(cell_index((cell[0] * 4, cell[1] * 4)))
    facing = nodes.new("ShaderNodeLayerWeight")
    facing.inputs["Blend"].default_value = 0.5
    hue = maths("FRACT", maths("ADD", maths("ADD", 0.46, maths("MULTIPLY", region, 0.2)), maths("MULTIPLY", facing.outputs["Facing"], 0.3)))
    sheen = nodes.new("ShaderNodeCombineColor")
    sheen.mode = "HSV"
    links.new(hue, sheen.inputs[0])
    sheen.inputs[1].default_value = 0.8
    links.new(maths("ADD", 0.35, maths("MULTIPLY", block, 0.65)), sheen.inputs[2])
    floor = mix((0.026, 0.03, 0.036), (0.085, 0.095, 0.11), line)
    silicon_base = mix((0.0, 0.0, 0.0), sheen.outputs["Color"], 0.16)
    silicon_lines = mix(silicon_base, (0.01, 0.012, 0.014), cells)
    base = mix(floor, silicon_lines, maths("MULTIPLY", values["far"], 0.85))
    links.new(mix(base, lit, 1.0, "MULTIPLY"), bsdf.inputs["Base Color"])

    # Cells flicker one by one, as if each were at work.
    flicker = nodes.new("ShaderNodeTexNoise")
    flicker.noise_dimensions = "4D"
    flicker.inputs["Scale"].default_value = 1.0
    flicker.inputs["Detail"].default_value = 0.0
    spread = nodes.new("ShaderNodeVectorMath")
    spread.operation = "MULTIPLY"
    spread.inputs[1].default_value = (7.31, 5.17, 1.0)
    links.new(here, spread.inputs[0])
    links.new(spread.outputs["Vector"], flicker.inputs["Vector"])
    links.new(maths("MULTIPLY", values["time"], 0.11), flicker.inputs["W"])
    spark = nodes.new("ShaderNodeMapRange")
    spark.inputs["From Min"].default_value, spark.inputs["From Max"].default_value = 0.64, 0.8
    links.new(flicker.outputs["Fac"], spark.inputs["Value"])
    spark = maths("MULTIPLY", maths("POWER", spark.outputs["Result"], 2.0), maths("SUBTRACT", 1.0, cells))
    light = mix(mix((0.0, 0.0, 0.0), sheen.outputs["Color"], 0.035), (0.5, 0.95, 1.0), maths("MULTIPLY", spark, 0.9))
    links.new(light, bsdf.inputs["Emission Color"])
    links.new(maths("MULTIPLY", maths("MULTIPLY", values["far"], lit), 1.0), bsdf.inputs["Emission Strength"])
    values["glow"] = bsdf.inputs["Emission Strength"].links[0].from_node.inputs[1]

    # In the dark the floor does not shine; as silicon it is nearly a mirror.
    def by_distance(near_low, near_high, far_value, socket):
        near = nodes.new("ShaderNodeMapRange")
        near.inputs["To Min"].default_value, near.inputs["To Max"].default_value = near_low, near_high
        links.new(lit, near.inputs["Value"])
        _, f, first, second, result = _mixer(nodes, "Float")
        links.new(values["far"], f)
        links.new(near.outputs["Result"], first)
        second.default_value = far_value
        links.new(result, socket)

    by_distance(0.0, 0.14, 0.5, bsdf.inputs["Specular IOR Level"])
    by_distance(0.0, 0.2, 0.7, bsdf.inputs["Metallic"])
    by_distance(0.58, 0.58, 0.34, bsdf.inputs["Roughness"])
    return mat, pool, values


# --------------------------------------------------------------------- parts
def _group(name, parent):
    ob = bpy.data.objects.new(name, None)
    bpy.context.scene.collection.objects.link(ob)
    ob.parent = parent
    return ob


def _face(name, z_out, sign, mats, parent, lines=None):
    """One face of the shell: the frame with its diagonals, the two dark
    panels between them. ``sign`` is +1 for the fan face, -1 for the back."""
    z_in = z_out - sign * SKIN
    low, high = min(z_in, z_out), max(z_in, z_out)
    right = window()
    holes = [right[::-1], mirrored(right)[::-1], panel()[::-1], flipped(panel())[::-1]]
    prism(f"{name} frame", rounded_rect(LENGTH, WIDTH, CORNER, 14), low, high, mats["frame"], parent, bevel=0.55, holes=holes)
    span = (low - 0.4, high - 0.7) if sign > 0 else (low + 0.7, high + 0.4)
    for k, outline in enumerate((panel(0.25), flipped(panel(0.25)))):
        prism(f"{name} panel {k}", outline, span[0], span[1], mats["panel"], parent, bevel=0.3)
    if lines is not None:
        # Lines of light along the diagonals where they meet.
        for sx in (-1, 1):
            for sy in (-1, 1):
                along = 22.5 / math.sqrt(2)  # the middle of the line, out from the crossing
                x, y = sx * (TIP / 2 + along), sy * along
                box(f"{name} line {sx}{sy}", (30.0, 0.7, 0.5), (x, y, z_out + sign * 0.05), lines, parent,
                    turn=math.radians(45) * sx * sy)


def _fins(name, side, mat, parent, pitch=1.45, thick=0.42):
    items = []
    x = TIP + 2.0
    while x < REACH - 0.6:
        reach = half_height(x)
        if reach > 1.0:
            items.append(((side * x, 0, (-19.4 + 3.8) / 2), (thick, 2 * reach, 3.8 + 19.4)))
        x += pitch
    return boxes(name, items, mat, parent)


def _fan(name, mats, parent, count=7, r0=18.2, r1=55.6, depth=9.4):
    """A fan's rotor, about its own axis: hub, swept blades, the ring at their tips."""
    rotor = _group(name, parent)
    bm = bmesh.new()
    spans, chords = 16, 8
    for b in range(count):
        base = 2 * math.pi * b / count
        grid = []
        for i in range(spans + 1):
            s = i / spans
            radius = r0 + (r1 - r0) * s
            sweep = math.radians(38) * s ** 1.25
            chord = (2 * math.pi / count) * (1.04 - 0.2 * s)
            rise = depth * (1.0 - 0.34 * s)
            row = []
            for j in range(chords + 1):
                c = j / chords
                angle = base + sweep + (c - 0.5) * chord
                z = (c - 0.5) * rise + 1.0 * math.sin(math.pi * c)
                row.append(bm.verts.new((radius * math.cos(angle), radius * math.sin(angle), z)))
            grid.append(row)
        for i in range(spans):
            for j in range(chords):
                bm.faces.new((grid[i][j], grid[i + 1][j], grid[i + 1][j + 1], grid[i][j + 1]))
    blades = _object(f"{name} blades", bm, mats["fan"], rotor, smooth=True)
    solid = blades.modifiers.new("Thickness", "SOLIDIFY")
    solid.thickness, solid.offset = 0.9, 0.0
    hub = prism(f"{name} hub", circle(19.0), -5.4, 5.6, mats["fan"], rotor, bevel=1.4, segments=4)
    prism(f"{name} cap", circle(12.5), 5.6, 5.9, mats["cap"], rotor, bevel=0.2)
    prism(f"{name} ring", circle(57.4), -4.6, 4.6, mats["fan"], rotor, bevel=0.5, holes=[circle(55.4)[::-1]])
    del hub
    return rotor


def _board(mats, parent, rng, chip):
    """The board with the chip at its middle: its package, the memory around
    it, rows of power stages along three edges, and the small parts between."""
    bx, by = BOARD
    prism("Board", fillet([(-bx / 2, -by / 2), (bx / 2, -by / 2), (bx / 2, by / 2), (-bx / 2, by / 2)], 2.0), BOARD_TOP - 1.6, BOARD_TOP,
          mats["board"], parent, bevel=0.15)
    taken = []

    def part(name, size, at, mat, bevel=0.25):
        box(name, size, (at[0], at[1], BOARD_TOP + size[2] / 2), mat, parent, bevel=bevel)
        taken.append((at[0], at[1], size[0] / 2 + 0.8, size[1] / 2 + 0.8))

    # The package: substrate, the stiffener's frame, and the chip itself.
    part("Substrate", (52.0, 46.0, 2.0), (0, 0), mats["substrate"], 0.2)
    prism("Stiffener", fillet([(-26, -23), (26, -23), (26, 23), (-26, 23)], 1.5), -0.8, -0.12, mats["steel"], parent, bevel=0.22,
          holes=[fillet([(-19.5, -13.5), (19.5, -13.5), (19.5, 13.5), (-19.5, 13.5)], 1.0)[::-1]])
    die = box("Chip", (chip[0], chip[1], 0.8), (0, 0, -0.4), mats["die"], parent)
    caps = []
    for k in range(22):
        x = -16.5 + k * 1.57
        for y in (-11.3, 11.3):
            caps.append(((x, y, -0.62), (0.9, 1.5, 0.36)))
    for k in range(10):
        y = -7.6 + k * 1.69
        for x in (-17.3, 17.3):
            caps.append(((x, y, -0.62), (1.5, 0.9, 0.36)))
    boxes("Package capacitors", caps, mats["tan"], parent)
    # Memory on all four sides.
    for k, y in enumerate((-32, -16, 0, 16, 32)):
        for side in (-1, 1):
            part(f"Memory {side}{k}", (12.0, 14.0, 1.0), (side * 43.0, y), mats["chip"])
    for k, x in enumerate((-17, 0, 17)):
        for side in (-1, 1):
            part(f"Memory row {side}{k}", (14.0, 12.0, 1.0), (x, side * 38.5), mats["chip"])
    # Power stages: a choke and its driver, along three edges.
    for k in range(10):
        x = -49.5 + k * 11.0
        part(f"Choke top {k}", (8.6, 8.6, 6.4), (x, 50.6), mats["choke"], 0.7)
    for k in range(9):
        for side in (-1, 1):
            part(f"Driver {side}{k}", (5.0, 5.0, 0.9), (side * 54.0, -40.0 + k * 10.0), mats["chip"])
    for k in range(9):
        x = -44.0 + k * 11.0
        part(f"Capacitor {k}", (6.6, 6.6, 5.2), (x, -51.0), mats["can"], 1.2)
    # The small parts.
    small = {"tan": [], "chip": [], "steel": []}
    for _ in range(2400):
        w, d = rng.choice(((1.0, 0.5), (0.5, 1.0), (1.6, 0.8), (0.8, 1.6), (2.0, 1.2), (3.0, 3.0)))
        x, y = rng.uniform(-bx / 2 + 1.5, bx / 2 - 1.5), rng.uniform(-by / 2 + 1.5, by / 2 - 1.5)
        if any(abs(x - tx) < hw + w / 2 and abs(y - ty) < hd + d / 2 for tx, ty, hw, hd in taken):
            continue
        kind = "chip" if w == 3.0 else rng.choice(("tan", "tan", "chip", "steel"))
        height = 0.9 if w == 3.0 else rng.uniform(0.3, 0.6)
        small[kind].append(((x, y, BOARD_TOP + height / 2), (w, d, height)))
        taken.append((x, y, w / 2 + 0.25, d / 2 + 0.25))
    for kind, items in small.items():
        boxes(f"Small parts {kind}", items, mats[kind], parent)
    return die


def build(metres_per_mm, chip=(30.0, 18.1), face=None):
    """Returns the card: ``root`` (an empty at the middle of the chip's face),
    ``groups`` (the parts that come together, each an empty at rest), the two
    fans' rotors, the chip, and the strengths of its lights."""
    scene = bpy.context.scene
    rng = random.Random(7)
    root = bpy.data.objects.new("Card", None)
    scene.collection.objects.link(root)
    mm = _group("Card millimetres", root)
    mm.scale = (metres_per_mm,) * 3

    lines_mat, lines_strength = glowing("Card lines", (0.92, 0.96, 1.0), 14.0)
    edge_mat, edge_strength = glowing("Card edge light", (0.92, 0.96, 1.0), 9.0)
    mats = {
        "frame": blasted("Card frame", (0.105, 0.108, 0.115), 0.36),
        "panel": finish("Card panels", (0.012, 0.012, 0.013), 0.46, 0.0, coat=0.1),
        "fins": finish("Card fins", (0.03, 0.031, 0.034), 0.44, 0.9),
        "fan": finish("Card fans", (0.011, 0.011, 0.012), 0.4, 0.0, coat=0.25),
        "cap": finish("Card fan caps", (0.03, 0.03, 0.032), 0.22, 0.6),
        "pipe": finish("Card heat pipes", (0.34, 0.33, 0.32), 0.27),
        "chamber": blasted("Card vapour chamber", (0.3, 0.295, 0.29), 0.34, 0.05),
        "board": traced("Card board"),
        "substrate": finish("Card substrate", (0.012, 0.03, 0.022), 0.4, 0.0, coat=0.3),
        "steel": finish("Card steel", (0.27, 0.275, 0.28), 0.32, aniso=0.5),
        "bracket": finish("Card bracket", (0.42, 0.43, 0.44), 0.34),
        "chip": finish("Card chips", (0.014, 0.014, 0.015), 0.52, 0.0),
        "choke": finish("Card chokes", (0.085, 0.086, 0.09), 0.62, 0.3),
        "can": finish("Card capacitors", (0.2, 0.2, 0.205), 0.3),
        "tan": finish("Card small parts", (0.17, 0.115, 0.065), 0.5, 0.0),
        "gold": finish("Card contacts", (0.83, 0.6, 0.2), 0.3),
        "slot": finish("Card openings", (0.004, 0.004, 0.005), 0.6, 0.0),
        "die": face or finish("Card chip", (0.02, 0.022, 0.026), 0.3, 0.6),
    }
    groups = {name: _group(f"Card {name}", mm) for name in ("board", "body", "stack_left", "stack_right", "chamber", "fan_left", "fan_right", "lid")}

    die = _board(mats, groups["board"], rng, chip)

    # The body: the band round the card, its back face, the bracket and the edge connector.
    body = groups["body"]
    prism("Band", rounded_rect(LENGTH, WIDTH, CORNER, 14), BOTTOM + SKIN, TOP - SKIN - 0.25, mats["frame"], body, bevel=0.45,
          holes=[rounded_rect(LENGTH - 2 * WALL, WIDTH - 2 * WALL, CORNER - WALL, 14)[::-1]])
    _face("Back", BOTTOM, -1, mats, body)
    # The long edge that faces out of a computer: a recess with two vents, the
    # power socket, and a bar of light.
    y_edge = -WIDTH / 2
    box("Edge recess", (118.0, 0.5, 21.0), (10.0, y_edge - 0.05, -1.0), mats["panel"], body, bevel=0.2)
    for k in (-1, 1):
        box(f"Edge vent {k}", (74.0, 0.6, 2.4), (-6.0, y_edge - 0.12, -1.0 + k * 3.6), mats["slot"], body)
    box("Power socket", (19.0, 1.6, 10.0), (50.0, y_edge - 0.3, -1.0), mats["chip"], body, bevel=0.4)
    pins = []
    for row in (-1, 1):
        for k in range(6):
            pins.append(((43.0 + k * 2.8, y_edge - 1.15, -1.0 + row * 2.1), (1.7, 0.3, 2.6)))
    boxes("Power pins", pins, mats["slot"], body)
    box("Edge light", (40.0, 0.5, 1.2), (104.0, y_edge - 0.1, -1.0), edge_mat, body)
    # The bracket and its ports.
    x_end = -LENGTH / 2
    prism("Bracket", fillet([(-60.0, BOTTOM + 1.0), (58.0, BOTTOM + 1.0), (58.0, TOP - 1.0), (-60.0, TOP - 1.0)], 1.0), 0, 1.0,
          mats["bracket"], body, bevel=0.2).matrix_basis = (
        Matrix.Translation((x_end - 1.4, 0, 0)) @ Matrix.Rotation(math.pi / 2, 4, "Y") @ Matrix.Rotation(math.pi / 2, 4, "Z"))
    for k in range(4):
        box(f"Port {k}", (0.5, 15.5 if k else 14.0, 5.2), (x_end - 1.5, -38.0 + k * 22.5, -9.0), mats["slot"], body, bevel=0.15)
    holes = []
    for row in range(5):
        for k in range(26):
            holes.append(((x_end - 1.5, -50.0 + k * 4.0 + (2.0 if row % 2 else 0.0), 2.0 + row * 2.9), (0.4, 2.6, 1.7)))
    boxes("Bracket vents", holes, mats["slot"], body)
    # The edge connector, under the other long edge.
    box("Connector", (86.0, 9.0, 1.6), (-64.0, WIDTH / 2 + 4.0, BOARD_TOP - 0.8), mats["substrate"], body)
    contacts = []
    for k in range(82):
        if 10 <= k <= 11:
            continue
        for face in (-1, 1):
            contacts.append(((-105.5 + k * 1.0, WIDTH / 2 + 5.4, BOARD_TOP - 0.8 + face * 0.82), (0.62, 5.6, 0.06)))
    boxes("Contacts", contacts, mats["gold"], body)

    # The cooler: fins at both ends, the chamber on the chip, pipes from one to the other.
    _fins("Fins left", -1, mats["fins"], groups["stack_left"])
    _fins("Fins right", 1, mats["fins"], groups["stack_right"])
    chamber = groups["chamber"]
    prism("Vapour chamber", fillet([(-44, -45), (44, -45), (44, 45), (-44, 45)], 5.0), 0.25, 4.6, mats["chamber"], chamber, bevel=0.6)
    prism("Chamber rim", fillet([(-38, -39), (38, -39), (38, 39), (-38, 39)], 4.0), 4.6, 5.3, mats["chamber"], chamber, bevel=0.3,
          holes=[fillet([(-35, -36), (35, -36), (35, 36), (-35, 36)], 3.0)[::-1]])
    for sx in (-1, 1):
        for sy in (-1, 1):
            prism(f"Chamber screw {sx}{sy}", circle(2.6, 24, (sx * 40.5, sy * 41.5)), 4.6, 6.0, mats["steel"], chamber, bevel=0.3)
    for side in (-1, 1):
        for k in range(5):
            pipe = tube(f"Heat pipe {side}{k}", side * 40.0, side * 138.0, 2.6, mats["pipe"], chamber)
            pipe.location.y, pipe.location.z = (k - 2) * 21.0, 1.9

    # The fans, each in its own group so that it can be lowered in, and the lid over them.
    fans = []
    for name, side in (("fan_left", -1), ("fan_right", 1)):
        rotor = _fan(f"Fan {name[4:]}", mats, groups[name])
        rotor.location = (side * FAN_X, 0, FAN_Z)
        rotor.rotation_euler = (0, 0, 0.3 * side)
        fans.append(rotor)
        # What the rotor turns on: a boss on four arms.
        for k in range(4):
            box(f"Fan {name[4:]} arm {k}", (60.0, 2.4, 1.6), (side * FAN_X + 30 * math.cos(math.radians(45 + 90 * k)),
                                                             30 * math.sin(math.radians(45 + 90 * k)), FAN_Z - 5.9),
                mats["fan"], groups[name], turn=math.radians(45 + 90 * k))
    lid = groups["lid"]
    _face("Lid", TOP, 1, mats, lid, lines=lines_mat)
    for side in (-1, 1):
        prism(f"Fan surround {side}", circle(61.2, 96, (side * FAN_X, 0)), FAN_Z - 5.4, TOP - 0.35, mats["frame"], lid, bevel=0.5,
              holes=[circle(58.6, 96, (side * FAN_X, 0))[::-1]])

    return {"root": root, "mm": mm, "groups": groups, "fans": fans, "die": die, "materials": mats,
            "lights": {"lines": lines_strength, "edge": edge_strength},
            "size": (LENGTH * metres_per_mm, WIDTH * metres_per_mm, (TOP - BOTTOM) * metres_per_mm)}
