"""The dark studio the opening's card is lit in: long strips of light on a
black ground, so that near-black metal is drawn by its highlights, and a glow
on whatever is lit from within.

Used inside Blender 4.2 by ``render_opening.py``."""

import math

import bpy
from mathutils import Vector


def strip(name, size, color=(1.0, 1.0, 1.0)):
    """A long soft light. Place it with ``aim``."""
    lamp = bpy.data.lights.new(name, "AREA")
    lamp.shape = "RECTANGLE"
    lamp.size, lamp.size_y = size
    lamp.color = color
    ob = bpy.data.objects.new(name, lamp)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def aim(light, at, toward, roll=0.0):
    light.location = at
    quat = (Vector(toward) - Vector(at)).to_track_quat("-Z", "Y")
    light.rotation_euler = quat.to_euler()
    if roll:
        light.rotation_euler.rotate_axis("Z", roll)


def room(strength=0.0):
    """A black world that the camera sees as black whatever light it gives."""
    scene = bpy.context.scene
    world = scene.world or bpy.data.worlds.new("Room")
    scene.world = world
    world.use_nodes = True
    nodes, links = world.node_tree.nodes, world.node_tree.links
    nodes.clear()
    coord = nodes.new("ShaderNodeTexCoord")
    split = nodes.new("ShaderNodeSeparateXYZ")
    links.new(coord.outputs["Generated"], split.inputs[0])
    ramp = nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.3
    ramp.color_ramp.elements[0].color = (0.004, 0.005, 0.006, 1)
    ramp.color_ramp.elements[1].position = 0.95
    ramp.color_ramp.elements[1].color = (0.75, 0.8, 0.86, 1)
    links.new(split.outputs["Z"], ramp.inputs[0])
    light = nodes.new("ShaderNodeBackground")
    light.inputs["Strength"].default_value = strength
    links.new(ramp.outputs[0], light.inputs["Color"])
    black = nodes.new("ShaderNodeBackground")
    black.inputs["Color"].default_value = (0, 0, 0, 1)
    seen = nodes.new("ShaderNodeLightPath")
    mix = nodes.new("ShaderNodeMixShader")
    links.new(seen.outputs["Is Camera Ray"], mix.inputs["Fac"])
    links.new(light.outputs[0], mix.inputs[1])
    links.new(black.outputs[0], mix.inputs[2])
    links.new(mix.outputs[0], nodes.new("ShaderNodeOutputWorld").inputs["Surface"])
    return light.inputs["Strength"]


def glow(threshold=2.5, size=7, mix=0.0):
    """Bloom on the brightest things in the picture: lit lines, hot highlights."""
    scene = bpy.context.scene
    scene.use_nodes = True
    nodes, links = scene.node_tree.nodes, scene.node_tree.links
    nodes.clear()
    layers = nodes.new("CompositorNodeRLayers")
    glare = nodes.new("CompositorNodeGlare")
    glare.glare_type = "FOG_GLOW"
    glare.quality = "HIGH"
    glare.threshold, glare.size, glare.mix = threshold, size, mix
    out = nodes.new("CompositorNodeComposite")
    links.new(layers.outputs["Image"], glare.inputs["Image"])
    links.new(glare.outputs["Image"], out.inputs["Image"])
    return glare


def cycles(samples, size, draft=False):
    scene = bpy.context.scene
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
    scene.cycles.samples = samples
    scene.cycles.max_bounces = 6
    scene.cycles.transparent_max_bounces = 16
    scene.render.resolution_x, scene.render.resolution_y = size
    scene.render.resolution_percentage = 50 if draft else 100
    scene.render.film_transparent = False
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.compression = 20
    scene.render.use_persistent_data = True
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Base Contrast"


def focus(camera_data, distance, shallow):
    """Focus at a distance with a depth of field that does not depend on the
    scene's scale: ``shallow`` is the lens opening as a fraction of the distance."""
    dof = camera_data.dof
    dof.use_dof = shallow > 0
    if shallow > 0:
        dof.focus_distance = distance
        dof.aperture_fstop = (camera_data.lens / 1000.0) / (2.0 * shallow * distance)


def direction(az, el):
    az, el = math.radians(az), math.radians(el)
    return Vector((math.cos(az) * math.cos(el), math.sin(az) * math.cos(el), math.sin(el)))
