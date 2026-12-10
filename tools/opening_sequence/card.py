"""A graphics card built from primitives, for the site's opening: a slab in the
manner of a two-fan flagship card, with no maker's marks. Its flat back is the
floor the robots perform on (the card's local z = 0, facing up); the fans, the
frame's braces and the lit edge are on the other faces.

Used inside Blender 4.2 by ``render_opening.py``."""

import math

import bmesh
import bpy
from mathutils import Matrix, Vector


def _rounded_rect(length, width, radius, steps=10):
    points = []
    for cx, cy, start in ((length / 2 - radius, width / 2 - radius, 0), (-length / 2 + radius, width / 2 - radius, 90),
                          (-length / 2 + radius, -width / 2 + radius, 180), (length / 2 - radius, -width / 2 + radius, 270)):
        for k in range(steps + 1):
            a = math.radians(start + 90 * k / steps)
            points.append((cx + radius * math.cos(a), cy + radius * math.sin(a)))
    return points


def _prism(name, outline, z0, z1, mat, parent, bevel=0.0, holes=()):
    """Extrude a flat outline (and holes cut from it) between two heights."""
    bm = bmesh.new()
    loops = []
    for ring in (outline, *holes):
        verts = [bm.verts.new((x, y, z0)) for x, y in ring]
        loops.append([bm.edges.new((a, b)) for a, b in zip(verts, verts[1:] + verts[:1])])
    filled = bmesh.ops.triangle_fill(bm, use_beauty=True, use_dissolve=False, edges=[e for loop in loops for e in loop])
    faces = [g for g in filled["geom"] if isinstance(g, bmesh.types.BMFace)]
    bmesh.ops.dissolve_limit(bm, angle_limit=math.radians(1), verts=bm.verts, edges=bm.edges)
    faces = list(bm.faces)
    extruded = bmesh.ops.extrude_face_region(bm, geom=faces)
    bmesh.ops.translate(bm, vec=(0, 0, z1 - z0), verts=[g for g in extruded["geom"] if isinstance(g, bmesh.types.BMVert)])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    ob = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(ob)
    ob.parent = parent
    mesh.materials.append(mat)
    if bevel:
        mod = ob.modifiers.new("Edges", "BEVEL")
        mod.width, mod.segments, mod.limit_method, mod.angle_limit = bevel, 3, "ANGLE", math.radians(40)
        ob.modifiers.new("Normals", "WEIGHTED_NORMAL")
    return ob


def _box(name, size, location, mat, parent, bevel=0.0):
    half = [s / 2 for s in size]
    outline = [(-half[0], -half[1]), (half[0], -half[1]), (half[0], half[1]), (-half[0], half[1])]
    ob = _prism(name, outline, -half[2], half[2], mat, parent, bevel)
    ob.location = location
    return ob


def _circle(radius, count=72, centre=(0, 0)):
    return [(centre[0] + radius * math.cos(2 * math.pi * k / count), centre[1] + radius * math.sin(2 * math.pi * k / count))
            for k in range(count)]


def _metal(name, color, rough, metal=1.0, coat=0.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    node = mat.node_tree.nodes["Principled BSDF"]
    node.inputs["Base Color"].default_value = (*color, 1)
    node.inputs["Metallic"].default_value = metal
    node.inputs["Roughness"].default_value = rough
    node.inputs["Coat Weight"].default_value = coat
    return mat


def _finned(name, color, period, axis):
    """Dark metal with the look of a stack of fins: fine ridges along one axis."""
    mat = _metal(name, color, 0.42, 0.85)
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    coord = nodes.new("ShaderNodeTexCoord")
    split = nodes.new("ShaderNodeSeparateXYZ")
    links.new(coord.outputs["Object"], split.inputs[0])
    scaled = nodes.new("ShaderNodeMath")
    scaled.operation = "MULTIPLY"
    scaled.inputs[1].default_value = 2 * math.pi / period
    links.new(split.outputs[axis], scaled.inputs[0])
    wave = nodes.new("ShaderNodeMath")
    wave.operation = "SINE"
    links.new(scaled.outputs[0], wave.inputs[0])
    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.9
    bump.inputs["Distance"].default_value = period * 0.5
    links.new(wave.outputs[0], bump.inputs["Height"])
    links.new(bump.outputs[0], nodes["Principled BSDF"].inputs["Normal"])
    # The gaps between fins are darker than their edges.
    shade = nodes.new("ShaderNodeMapRange")
    shade.inputs["From Min"].default_value, shade.inputs["From Max"].default_value = -1.0, 1.0
    shade.inputs["To Min"].default_value, shade.inputs["To Max"].default_value = 0.25, 1.0
    links.new(wave.outputs[0], shade.inputs["Value"])
    tint = nodes.new("ShaderNodeMixRGB")
    tint.blend_type = "MULTIPLY"
    tint.inputs[0].default_value = 1.0
    tint.inputs[1].default_value = (*color, 1)
    links.new(shade.outputs[0], tint.inputs[2])
    links.new(tint.outputs[0], nodes["Principled BSDF"].inputs["Base Color"])
    return mat


def _plate(name, grid):
    """The card's back, the floor of the stage: dark metal with an engraved
    metre grid and a pool of light. ``focus`` (an empty) is the pool's centre,
    its scale the pool's radius; outside the pool the plate falls to darkness."""
    mat = _metal(name, (0.03, 0.034, 0.04), 0.58, 0.2)
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    bsdf = nodes["Principled BSDF"]
    coord = nodes.new("ShaderNodeTexCoord")
    split = nodes.new("ShaderNodeSeparateXYZ")
    links.new(coord.outputs["Object"], split.inputs[0])
    width = nodes.new("ShaderNodeValue")
    width.name = width.label = "Line width"
    width.outputs[0].default_value = 0.012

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

    def lines(axis, period):
        fract = math_node("FRACT", math_node("DIVIDE", split.outputs[axis], period))
        centred = math_node("ABSOLUTE", math_node("SUBTRACT", fract, 0.5))
        return math_node("GREATER_THAN", centred, math_node("SUBTRACT", 0.5, math_node("DIVIDE", width.outputs[0], period)))

    line = math_node("MAXIMUM", lines("X", grid), lines("Y", grid), clamp=True)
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
    base = nodes.new("ShaderNodeMixRGB")
    base.inputs[1].default_value = (0.026, 0.03, 0.036, 1)
    base.inputs[2].default_value = (0.085, 0.095, 0.11, 1)
    links.new(line, base.inputs[0])
    dim = nodes.new("ShaderNodeMixRGB")
    dim.blend_type = "MULTIPLY"
    dim.inputs[0].default_value = 1.0
    links.new(base.outputs[0], dim.inputs[1])
    links.new(lit.outputs["Result"], dim.inputs[2])
    links.new(dim.outputs[0], bsdf.inputs["Base Color"])
    # In the dark the plate does not shine either.
    spec = nodes.new("ShaderNodeMapRange")
    spec.inputs["To Min"].default_value, spec.inputs["To Max"].default_value = 0.0, 0.14
    links.new(lit.outputs["Result"], spec.inputs["Value"])
    links.new(spec.outputs["Result"], bsdf.inputs["Specular IOR Level"])
    metal = nodes.new("ShaderNodeMapRange")
    metal.inputs["To Min"].default_value, metal.inputs["To Max"].default_value = 0.0, 0.2
    links.new(lit.outputs["Result"], metal.inputs["Value"])
    links.new(metal.outputs["Result"], bsdf.inputs["Metallic"])
    return mat, pool, width


def _blade(r0, radius, start):
    """The outline of one swept fan blade."""
    def at(r, deg):
        a = math.radians(deg)
        return (r * math.cos(a), r * math.sin(a))

    lead = [at(r0 + (radius - r0) * t, start + 58 * t ** 1.35) for t in [k / 10 for k in range(11)]]
    tip = [at(radius, start + 58 + 27 * k / 6) for k in range(1, 7)]
    trail = [at(r0 + (radius - r0) * t, start + 33 + 52 * t ** 1.2) for t in [k / 10 for k in range(9, -1, -1)]]
    return lead + tip + trail


def build(length, width, thickness):
    """Returns the card's root (an empty at the centre of its back), the pool
    of light's empty and the plate's line-width node."""
    scene = bpy.context.scene
    root = bpy.data.objects.new("Card", None)
    scene.collection.objects.link(root)
    L, W, T = length, width, thickness
    frame = _metal("Card frame", (0.2, 0.205, 0.215), 0.3)
    silver = _metal("Card braces", (0.55, 0.56, 0.58), 0.24)
    steel = _metal("Card bracket", (0.6, 0.61, 0.63), 0.33)
    dark = _finned("Card fins", (0.035, 0.037, 0.04), W * 0.011, "X")
    edge_fins = _finned("Card edge fins", (0.035, 0.037, 0.04), W * 0.011, "X")
    fan_mat = _metal("Card fans", (0.02, 0.021, 0.024), 0.36, 0.3, 0.4)
    gold = _metal("Card contacts", (0.83, 0.6, 0.2), 0.3)
    board = _metal("Card board", (0.01, 0.05, 0.035), 0.5, 0.0)
    lamp = bpy.data.materials.new("Card light")
    lamp.use_nodes = True
    glow = lamp.node_tree.nodes["Principled BSDF"]
    glow.inputs["Base Color"].default_value = (0.9, 0.92, 0.95, 1)
    glow.inputs["Emission Color"].default_value = (0.9, 0.94, 1.0, 1)
    glow.inputs["Emission Strength"].default_value = 4.0
    plate_mat, pool_node, line_width = _plate("Card back", 1.0)

    corner = W * 0.085
    rim = W * 0.03
    # The shell, with the back plate set into it a hand's breadth.
    _prism("Shell", _rounded_rect(L, W, corner), -T, -0.02, frame, root, bevel=W * 0.006)
    _prism("Rim", _rounded_rect(L, W, corner), -0.02, 0.06, frame, root, bevel=0.02,
           holes=[_rounded_rect(L - 2 * rim, W - 2 * rim, corner - rim)[::-1]])
    plate = _prism("Back", _rounded_rect(L - 2 * rim, W - 2 * rim, corner - rim), -0.03, 0.0, plate_mat, root)
    pool = bpy.data.objects.new("Pool of light", None)
    scene.collection.objects.link(pool)
    pool.parent = root
    pool_node.object = pool

    # The fan side: a finned field, two fans in their rings, and the frame's braces.
    z = -T
    well = W * 0.4
    centres = (-L * 0.305, L * 0.305)
    _prism("Fin field", _rounded_rect(L - 2 * rim, W - 2 * rim, corner - rim), z - 0.04, z, dark, root)
    for k, cx in enumerate(centres):
        _prism(f"Fan ring {k}", _circle(well * 1.04, centre=(cx, 0)), z - 0.3, z, frame, root, bevel=0.05,
               holes=[_circle(well * 0.97, centre=(cx, 0))[::-1]])
        _prism(f"Fan floor {k}", _circle(well * 0.97, centre=(cx, 0)), z - 0.06, z - 0.02, dark, root)
        hub = _prism(f"Fan hub {k}", _circle(well * 0.27), -0.42, -0.08, fan_mat, root, bevel=0.03)
        hub.location = (cx, 0, z)
        for b in range(9):
            blade = _prism(f"Fan blade {k}.{b}", _blade(well * 0.25, well * 0.93, 40 * b + 11 * k), -0.035, 0.035, fan_mat, root)
            # Pitched about its own span, as a blade that moves air is.
            angle = math.radians(40 * b + 11 * k + 45)
            span = Vector((math.cos(angle), math.sin(angle), 0))
            blade.matrix_parent_inverse = Matrix.Identity(4)
            blade.matrix_basis = Matrix.Translation((cx, 0, z - 0.2)) @ Matrix.Rotation(math.radians(-16), 4, span)
    half_block = L * 0.118
    brace = W * 0.085
    for side in (-1, 1):
        x0 = side * half_block
        x1 = side * (half_block + W * 0.3)
        for end in (-1, 1):
            y_out = end * (W / 2 - rim)
            _prism(f"Brace {side}{end}", [(x0, y_out), (x1, y_out), (x1 - side * brace * 0.55, y_out), (x0, end * W * 0.05)][:: side * end],
                   z - 0.22, z, silver, root, bevel=0.03)
    _prism("Centre block", [(-half_block, -W / 2 + rim), (half_block, -W / 2 + rim), (half_block, W / 2 - rim), (-half_block, W / 2 - rim)],
           z - 0.16, z, frame, root, bevel=0.04)
    _prism("Fan side rim", _rounded_rect(L, W, corner), z - 0.2, z, silver, root, bevel=0.04,
           holes=[_rounded_rect(L - 2 * rim, W - 2 * rim, corner - rim)[::-1]])

    # The long edges: fins behind a silver rail, and a line of light on the one that faces out.
    for end in (-1, 1):
        panel = _box(f"Edge fins {end}", (L * 0.74, 0.06, T * 0.56), (0, end * (W / 2 + 0.01), -T / 2), edge_fins, root)
    _box("Edge light", (L * 0.3, 0.1, T * 0.07), (0, -(W / 2 + 0.05), -T * 0.5), lamp, root, bevel=0.02)
    _box("Edge rail", (L * 0.34, 0.07, T * 0.16), (0, -(W / 2 + 0.03), -T * 0.5), silver, root, bevel=0.02)

    # The bracket at one end, and the edge connector under the other long edge.
    _box("Bracket", (0.16, W * 1.04, T * 1.16), (-L / 2 - 0.08, 0, -T / 2), steel, root, bevel=0.03)
    for k in range(3):
        _box(f"Port {k}", (0.2, W * 0.13, T * 0.2), (-L / 2 - 0.1, -W * 0.26 + k * W * 0.2, -T * 0.34), dark, root)
    _box("Bracket vents", (0.2, W * 0.62, T * 0.2), (-L / 2 - 0.1, 0, -T * 0.72), dark, root)
    tab = _box("Connector", (L * 0.3, W * 0.055, 0.12), (-L * 0.14, W / 2 + W * 0.0275, -T * 0.55), board, root)
    count = 46
    for k in range(count):
        x = -L * 0.14 - L * 0.14 + (k + 0.5) * L * 0.28 / count
        if abs(k - 9) < 1.5:
            continue
        for face in (-1, 1):
            _box(f"Contact {k}{face}", (L * 0.28 / count * 0.55, W * 0.04, 0.012), (x, W / 2 + W * 0.031, -T * 0.55 + face * 0.062), gold, root)
    return root, pool, line_width
