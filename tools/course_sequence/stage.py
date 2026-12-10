"""The studio the site's sequences are rendered in, after the motion library's
renders: a glossy white G1 on a charcoal floor with a fine grid, dark obstacles
whose top edges carry a lime inlay, a broad soft key and a lime light low on one
side. ``render.py`` and ``render_probes.py`` build their scenes from this.

Run inside Blender 4.2, opened on the paper's G1 scene file, which supplies the
robot's visual meshes; everything else is built here.
"""

import math
import sys

import bmesh
import bpy
import numpy as np
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Matrix, Vector

LIME = "#c6d660"
LIME_LIGHT = (0.52, 0.72, 0.1)
SIZES = {"wide": (1440, 810), "tall": (810, 1080)}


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


def mix(a, b, w):
    """Blend two shots. A shot is where the camera looks, from which side, how
    high and how far, and the ellipse of floor that is lit (along and across the
    camera's right axis). Azimuth is the camera's bearing from its target,
    measured from +x."""
    return {
        "target": a["target"].lerp(b["target"], w),
        "az": a["az"] + (b["az"] - a["az"]) * w,
        "el": a["el"] + (b["el"] - a["el"]) * w,
        # Distances blend in log space so that a pull-back has an even pace.
        "dist": math.exp(math.log(a["dist"]) + (math.log(b["dist"]) - math.log(a["dist"])) * w),
        "pool": tuple(math.exp(math.log(p) + (math.log(q) - math.log(p)) * w) for p, q in zip(a["pool"], b["pool"])),
    }


def collection(name):
    """A named collection of the scene, made on first use."""
    scene = bpy.context.scene
    found = scene.collection.children.get(name)
    if found is None:
        found = bpy.data.collections.new(name)
        scene.collection.children.link(found)
    return found


def place(ob, name):
    """Move an object into the named collection, so view layers can treat the
    robot, the terrain and the drawn marks differently."""
    for holder in list(ob.users_collection):
        holder.objects.unlink(ob)
    collection(name).objects.link(ob)
    return ob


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


def _finish_actuators(mat):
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


def robot(mesh_names, visor_dir):
    """Clear the scene down to the G1's visual meshes and give them the motion
    library's finish. Returns the parts in the record's order, and the head."""
    sys.path.insert(0, str(visor_dir))
    from visor import visor_parts

    scene = bpy.context.scene
    parts = [bpy.data.objects[str(n)] for n in mesh_names]
    keep = set(parts)
    for ob in list(scene.objects):
        if ob not in keep:
            bpy.data.objects.remove(ob, do_unlink=True)
    shell = material("G1 shell", (0.86, 0.87, 0.88), 0.42, 0.17, coat=0.6)
    joints = material("G1 joints", (0.009, 0.011, 0.014), 0.18, 0.37)
    for ob in parts:
        ob.animation_data_clear()
        ob.parent = None
        ob.hide_render = False
        place(ob, "Robot")
        dark = ob.name in ("pelvis", "head_link", "logo_link") or any(
            s in ob.name for s in ("hip_pitch", "ankle_roll", "rubber_hand")
        )
        ob.data.materials.clear()
        ob.data.materials.append(joints if dark else shell)
    _finish_actuators(material("G1 motor housings", (0.035, 0.038, 0.042), 0.48, 0.29))
    glass = material("G1 visor", (0.005, 0.009, 0.018), 0.18, 0.22)
    led = material("G1 face light", (0.01, 0.3, 0.6), 0.05, 0.24, (0.02, 0.5, 1.0), 2.6)
    head = bpy.data.objects["head_link"]
    for detail in visor_parts(head.data, glass, led):
        trim = bpy.data.objects.new(detail.name, detail)
        collection("Robot").objects.link(trim)
        trim.parent = head
    return parts, head


def pose(parts, transforms):
    """Place every visual mesh by its recorded 3x4 transform."""
    for ob, t in zip(parts, transforms):
        ob.matrix_world = Matrix(np.vstack((t, [0, 0, 0, 1])).tolist())


def _cube(box):
    bpy.ops.mesh.primitive_cube_add(size=1, location=box[:3])
    ob = bpy.context.object
    ob.dimensions = box[7:]
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    ob.rotation_mode = "QUATERNION"
    ob.rotation_quaternion = box[3:7]
    return ob


def _top_outline(mesh):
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


def _inlay(parent, mat):
    """A lit line set in from the top edge, and short ticks down each side."""
    points = _top_outline(parent.data)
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
    data.materials.append(mat)
    ob = bpy.data.objects.new(data.name, data)
    collection("Terrain").objects.link(ob)
    ob.parent = parent
    ob.visible_shadow = False
    return ob


_finishes = {}


def obstacle(boxes, name):
    """One obstacle from the boxes that make it up (the matcher builds some from
    overlapping boxes), in the frame of its first box. Returns the mesh object
    and its inlay."""
    if not _finishes:
        _finishes["stone"] = material("Obstacle", (0.05, 0.058, 0.05), 0.2, 0.42)
        _finishes["inlay"] = material("Inlay", (0.02, 0.025, 0.01), 0, 0.5, LIME_LIGHT, 3.4)
    first, *others = [_cube(b) for b in boxes]
    bpy.context.view_layer.update()
    for other in others:
        mod = first.modifiers.new("Join", "BOOLEAN")
        mod.operation, mod.solver, mod.object = "UNION", "EXACT", other
        bpy.context.view_layer.objects.active = first
        bpy.ops.object.modifier_apply(modifier=mod.name)
        bpy.data.objects.remove(other, do_unlink=True)
    first.name = name
    place(first, "Terrain")
    trim = _inlay(first, _finishes["inlay"])
    bevel = first.modifiers.new("Edges", "BEVEL")
    bevel.width, bevel.segments = 0.006, 3
    first.modifiers.new("Normals", "WEIGHTED_NORMAL")
    first.data.materials.append(_finishes["stone"])
    bpy.context.view_layer.update()
    return first, trim


def curve(name, xy, z, radius, mat, group="Terrain"):
    """A line drawn on the floor: it casts no shadow and no light of its own."""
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
    collection(group).objects.link(ob)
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


class Studio:
    """Floor, lights, camera and render settings. ``aim`` points all of it at a
    shot; the lights keep their places relative to the camera, and the rig
    grows with the shot, measured against ``reference`` metres of distance."""

    LINE = 0.00072  # half-width of lines drawn on the floor, per metre from the camera
    ACCENT = 60.0  # watts of the lime light at the reference distance

    def __init__(self, framing, lens, reference, centre, lit, draft=False, samples=None):
        scene = self.scene = bpy.context.scene
        self.reference = reference
        self.width, self.height = SIZES[framing]
        self.line_mat = material("Route", (0.02, 0.025, 0.01), 0, 0.6, LIME_LIGHT, 1.1)

        bpy.ops.mesh.primitive_plane_add(size=600, location=(centre[0], centre[1], 0))
        floor = self.floor = place(bpy.context.object, "Terrain")
        floor.name = "Floor"
        focus = self.focus = bpy.data.objects.new("Lit floor", None)
        collection("Rig").objects.link(focus)
        floor_mat = bpy.data.materials.new("Stage floor")
        floor_mat.use_nodes = True
        nodes, links = floor_mat.node_tree.nodes, floor_mat.node_tree.links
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
        self._line_width = nodes.new("ShaderNodeValue")
        self._grid_coarse = nodes.new("ShaderNodeValue")

        def grid_lines(axis, period):
            scaled = math_node("DIVIDE", split.outputs[axis], period)
            fract = math_node("FRACT", scaled)
            centred = math_node("ABSOLUTE", math_node("SUBTRACT", fract, 0.5))
            edge = math_node("SUBTRACT", 0.5, math_node("DIVIDE", self._line_width.outputs[0], period))
            return math_node("GREATER_THAN", centred, edge)

        def grid(period):
            return math_node("MAXIMUM", grid_lines("X", period), grid_lines("Y", period))

        fine = math_node("MULTIPLY", grid(0.5), math_node("SUBTRACT", 1.0, self._grid_coarse.outputs[0]))
        lines = math_node("MAXIMUM", fine, grid(1.0), clamp=True)
        base = nodes.new("ShaderNodeMixRGB")
        base.inputs[1].default_value = (0.058, 0.064, 0.061, 1)
        base.inputs[2].default_value = (0.12, 0.132, 0.126, 1)
        links.new(lines, base.inputs[0])
        links.new(base.outputs[0], bsdf.inputs["Base Color"])
        # The floor is lit inside an ellipse that follows the camera and is clear
        # outside it, so every frame falls away to the studio's dark backdrop.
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

        # Soft light from overhead.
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

        def sun(name, strength, color, angle):
            lamp = bpy.data.lights.new(name, "SUN")
            lamp.energy, lamp.color, lamp.angle = strength, color, math.radians(angle)
            ob = bpy.data.objects.new(name, lamp)
            collection("Rig").objects.link(ob)
            return ob

        camera_data = bpy.data.cameras.new("Camera")
        camera_data.lens = lens
        camera_data.clip_start, camera_data.clip_end = 0.05, 400
        self.camera = bpy.data.objects.new("Camera", camera_data)
        collection("Rig").objects.link(self.camera)
        scene.camera = self.camera
        # A broad key keeps the shadows soft, as a studio softbox would.
        self.key = sun("Key", 1.9, (1.0, 0.99, 0.96), 38)
        self.rim = sun("Rim", 1.2, (0.85, 0.92, 1.0), 14)
        accent_data = bpy.data.lights.new("Lime accent", "AREA")
        accent_data.shape, accent_data.color = "DISK", (0.6, 0.86, 0.16)
        accent_data.specular_factor = 0.0  # a glow on the surfaces, without its own reflection in them
        self.accent = bpy.data.objects.new("Lime accent", accent_data)
        collection("Rig").objects.link(self.accent)
        # The rim outlines the robot and the obstacles; on the floor it would only
        # glare. The lime light colours the floor and the obstacles, and leaves
        # the robot white.
        outlined = bpy.data.collections.new("Rim receivers")
        tinted = bpy.data.collections.new("Accent receivers")
        tinted.objects.link(floor)
        for ob in lit:
            outlined.objects.link(ob)
            if ob.users_collection and ob.users_collection[0].name == "Terrain":
                tinted.objects.link(ob)
        self.rim.light_linking.receiver_collection = outlined
        self.accent.light_linking.receiver_collection = tinted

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
        scene.cycles.samples = samples or (12 if draft else 128)
        scene.cycles.max_bounces = 6
        scene.render.resolution_x, scene.render.resolution_y = self.width, self.height
        scene.render.resolution_percentage = 45 if draft else 100
        scene.render.film_transparent = True
        scene.render.image_settings.file_format = "PNG"
        scene.render.image_settings.color_mode = "RGBA"
        scene.render.image_settings.compression = 20
        scene.render.use_persistent_data = True
        scene.view_settings.view_transform = "AgX"
        scene.view_settings.look = "AgX - Base Contrast"
        scene.view_settings.exposure = 0.0

    def aim(self, shot):
        az, el = math.radians(shot["az"]), math.radians(shot["el"])
        away = Vector((math.cos(az) * math.cos(el), math.sin(az) * math.cos(el), math.sin(el)))
        self.camera.location = shot["target"] + away * shot["dist"]
        self.camera.rotation_euler = away.to_track_quat("Z", "Y").to_euler()
        # The lit ellipse lies on the floor under the target, turned with the camera.
        focus = self.focus
        focus.location = (shot["target"].x, shot["target"].y, 0)
        focus.rotation_euler = (0, 0, az + math.pi / 2)
        focus.scale = (shot["pool"][0], shot["pool"][1], 1)
        # The light rig turns and grows with the shot.
        right = Vector((-math.sin(az), math.cos(az), 0))
        toward = Vector((math.cos(az), math.sin(az), 0))
        up = Vector((0, 0, 1))
        size = shot.get("rig", shot["dist"]) / self.reference
        ground = Vector(focus.location)
        # Where the key stands, to the camera's right, toward the camera and up.
        kx, ky, kz = shot.get("key", (0.45, 0.6, 1.0))
        self.key.rotation_euler = (-(right * kx + toward * ky + up * kz)).to_track_quat("-Z", "Y").to_euler()
        self.rim.rotation_euler = (-(-toward * 0.8 - right * 0.35 + up * 0.5)).to_track_quat("-Z", "Y").to_euler()
        accent = self.accent
        accent.location = ground + (-right * 2.9 + toward * 1.2 + up * 1.7) * size
        accent.rotation_euler = (accent.location - (ground - right * 2.4 * size)).to_track_quat("Z", "Y").to_euler()
        accent.data.size = 1.8 * size
        accent.data.energy = self.ACCENT * size * size
        grid = shot.get("grid", shot["dist"])
        self._line_width.outputs[0].default_value = 0.00042 * grid
        self._grid_coarse.outputs[0].default_value = smooth((grid - 12) / 10)
        return right, toward, away

    def project(self, point):
        """Where a world point falls in the picture, from its top-left corner."""
        x, y, depth = world_to_camera_view(self.scene, self.camera, Vector(point))
        return [round(x, 4), round(1 - y, 4)] if depth > 0 else None
