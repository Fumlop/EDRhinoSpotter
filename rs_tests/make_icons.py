"""Render the bookmark row icons into icons/: terrain-none, terrain-flat,
terrain-hills, terrain-rough, note. pencil.png comes from make_pencil_icon.py, trash.png from make_trash_icon.py (PIL).

    "C:\\Program Files\\Blender Foundation\\Blender 5.2\\blender" -b -P rs_tests/make_icons.py

256 x 256 px RGBA, Blender Workbench, studio light, transparent film. The grey is a shade mask:
rs_core/icons.py tints it to one colour (0.85 grey = full colour) and crops it to its alpha box.
Side view, orthographic, 3.0 units across; the ground bar is 2.6 x 0.5 units.
"""

import math
import os

import bpy
from mathutils import Vector

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "icons")
SIZE = 256                          # px, the masters' maximum
BODY = (0.85, 0.85, 0.85, 1)
DARK = (0.12, 0.12, 0.12, 1)        # detail strokes: the note's lines


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.render.resolution_x = scene.render.resolution_y = SIZE
    scene.render.film_transparent = True
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    shading = scene.display.shading
    shading.light = "STUDIO"
    shading.color_type = "OBJECT"
    shading.show_cavity = True
    shading.cavity_type = "BOTH"
    scene.view_settings.view_transform = "Standard"
    data = bpy.data.cameras.new("cam")
    data.type = "ORTHO"
    data.ortho_scale = 3.0
    cam = bpy.data.objects.new("cam", data)
    scene.collection.objects.link(cam)
    cam.location = (0, -10, 0)
    cam.rotation_euler = Vector((0, 1, 0)).to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam


def box(size, at=(0, 0, 0), bevel=0.0, colour=BODY):
    bpy.ops.mesh.primitive_cube_add(size=1, location=at)
    obj = bpy.context.object
    obj.scale = size
    obj.color = colour
    if bevel:
        mod = obj.modifiers.new("bevel", "BEVEL")
        mod.width = bevel
        mod.segments = 4
    return obj


def render(name):
    bpy.context.scene.render.filepath = os.path.join(OUT, f"{name}.png")
    bpy.ops.render.render(write_still=True)


# Not set: "?" on a 2.0 unit ground bar.
reset()
box((2.0, 1, 0.4), at=(0, 0, -1.0))
bpy.ops.object.text_add(location=(0, 0, -0.7))
mark = bpy.context.object
mark.data.body = "?"
mark.data.size = 2.9
mark.data.extrude = 0.12
mark.data.offset = 0.04             # bolder stroke at 16 px
mark.data.align_x = "CENTER"
mark.rotation_euler = (math.radians(90), 0, 0)
mark.color = BODY
render("terrain-none")

# Flat: ground bar with a level surface line over it.
reset()
box((2.6, 1, 0.5), at=(0, 0, -0.45))
box((2.6, 1, 0.06), at=(0, 0, 0.0))
render("terrain-flat")


def hills():
    """Two 4-sided peaks, 1.2 and 0.75 units high, on the ground bar. Returns the objects."""
    objects = [box((2.6, 1, 0.5), at=(0, 0, -0.55))]
    for x, r, h in ((-0.45, 0.8, 1.2), (0.6, 0.6, 0.75)):
        bpy.ops.mesh.primitive_cone_add(radius1=r, depth=h, vertices=4,
                                        location=(x, 0, -0.3 + h / 2))
        bpy.context.object.rotation_euler = (0, 0, math.radians(45))
        bpy.context.object.color = BODY
        objects.append(bpy.context.object)

    return objects


reset()
hills()
render("terrain-hills")

# Too rough to land: the hills with a 0.85 unit gap cut at 45 degrees, a 0.36 unit bar in it.
reset()
peaks = hills()
gap = box((4.0, 4.0, 0.85), at=(0, 0, 0.05))
gap.rotation_euler = (0, math.radians(-45), 0)
gap.hide_render = True
for peak in peaks:
    cut = peak.modifiers.new("gap", "BOOLEAN")
    cut.operation = "DIFFERENCE"
    cut.object = gap
bar = box((2.9, 1, 0.36), at=(0, 0, 0.05))
bar.rotation_euler = (0, math.radians(-45), 0)
render("terrain-rough")

# Note: page with 4 dark lines.
reset()
box((1.6, 0.2, 2.0), bevel=0.05)
for z in (0.45, 0.1, -0.25, -0.6):
    box((1.05, 0.1, 0.12), at=(0, -0.15, z), colour=DARK)
render("note")
