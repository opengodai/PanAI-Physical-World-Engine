"""Render the full-height steel frame from the original IFC-derived Blender scene."""

import argparse
import json
import math
import sys
from collections import Counter
from pathlib import Path

import bpy
from mathutils import Vector


def family(name):
    kind, _, label = name.partition("/")
    if kind == "IfcColumn" and label.startswith("钢柱"):
        return "columns"
    if kind == "IfcBeam" and label.startswith(("钢梁", "楼面", "钢梯平台边梁")):
        return "beams"
    if kind == "IfcMember":
        if label.startswith(("钢椽", "屋面承托")):
            return "roof"
        if label.startswith(("钢梯", "室外钢梯梁")):
            return "secondary"
    return None


def render(output, frame_count):
    if frame_count < 12:
        raise ValueError("Use at least 12 frames for the three stages")
    original = bpy.context.scene
    scene = bpy.data.scenes.new("PanAI / villa steel frame")
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 20
    scene.cycles.use_denoising = True
    scene.render.use_persistent_data = True
    prefs = bpy.context.preferences.addons["cycles"].preferences
    try:
        prefs.compute_device_type = "CUDA"
        prefs.refresh_devices()
        cards = [device for device in prefs.devices if device.type == "CUDA"]
        if cards:
            for device in prefs.devices:
                device.use = device == cards[0]
            scene.cycles.device = "GPU"
    except TypeError:
        pass
    scene.render.resolution_x, scene.render.resolution_y = 1024, 640
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.world = bpy.data.worlds.new("Steel studio")
    scene.world.color = (0.25, 0.29, 0.34)
    scene.view_settings.view_transform = "AgX"
    materials = {}
    for key, color in {
        "columns": (0.17, 0.31, 0.40),
        "beams": (0.39, 0.53, 0.60),
        "roof": (0.61, 0.46, 0.28),
        "secondary": (0.28, 0.39, 0.45),
    }.items():
        mat = bpy.data.materials.new(key)
        mat.use_nodes = True
        bsdf = mat.node_tree.nodes.get("Principled BSDF")
        bsdf.inputs["Base Color"].default_value = (*color, 1)
        bsdf.inputs["Metallic"].default_value = 0.45
        bsdf.inputs["Roughness"].default_value = 0.35
        materials[key] = mat

    counts = Counter()
    points = []
    components = []
    envelope = []
    exterior_types = {
        "IfcWall",
        "IfcWallStandardCase",
        "IfcRoof",
        "IfcSlab",
        "IfcWindow",
        "IfcDoor",
        "IfcCovering",
        "IfcRailing",
        "IfcPlate",
        "IfcMember",
    }
    depsgraph = bpy.context.evaluated_depsgraph_get()
    for source in original.objects:
        group = family(source.name)
        kind = source.name.partition("/")[0]
        if source.type != "MESH" or (not group and kind not in exterior_types):
            continue
        if not group and any(
            term in source.name
            for term in ("池", "庭院", "围护立柱", "入水", "扶手支柱")
        ):
            continue
        if kind == "IfcSlab" and not source.name.split("/", 1)[1].startswith(
            ("楼板", "钢楼板", "钢梯平台", "屋面板", "防滑钢踏板")
        ):
            continue
        evaluated = source.evaluated_get(depsgraph)
        mesh = bpy.data.meshes.new_from_object(evaluated, depsgraph=depsgraph)
        if group:
            mesh.materials.clear()
            mesh.materials.append(materials[group])
            for poly in mesh.polygons:
                poly.material_index = 0
        obj = bpy.data.objects.new(source.name, mesh)
        scene.collection.objects.link(obj)
        obj.matrix_world = evaluated.matrix_world.copy()
        corners = [evaluated.matrix_world @ Vector(v) for v in evaluated.bound_box]
        if not group:
            envelope.append((obj, corners))
            continue
        points.extend(corners)
        components.append((obj, group, corners, obj.location.copy()))
        counts[group] += 1
    if not all(counts[key] for key in materials):
        raise ValueError(f"Incomplete steel frame selection: {counts}")
    bpy.context.window.scene = scene
    lo, hi = [Vector(fn(p[i] for p in points) for i in range(3)) for fn in (min, max)]
    center = (lo + hi) / 2
    span = (hi - lo).length
    for offset, power, size in (((-1, -1, 2), 40000, 14), ((1, 1, 1.2), 28000, 12)):
        light = bpy.data.lights.new("Softbox", "AREA")
        light.energy, light.size = power, size
        obj = bpy.data.objects.new("Softbox", light)
        scene.collection.objects.link(obj)
        obj.location = center + Vector(offset) * span * 0.6
        obj.rotation_euler = (center - obj.location).to_track_quat("-Z", "Y").to_euler()
    camera = bpy.data.objects.new(
        "Frame overview", bpy.data.cameras.new("Frame overview")
    )
    scene.collection.objects.link(camera)
    scene.camera = camera
    camera.data.type = "ORTHO"
    output.mkdir()
    for i in range(frame_count):
        progress = i / (frame_count - 1)
        explosion = min(1.0, max(0.0, (progress - 0.53) / 0.34))
        explosion = explosion**2 * (3 - 2 * explosion)
        shown = []
        for obj, group, corners, initial in components:
            z = sum(v.z for v in corners) / len(corners)
            if group == "roof":
                offset = Vector((0, 0, 6.5))
            elif group == "secondary":
                offset = Vector((-2.7, -1.5, 0.3))
            elif group == "beams":
                level = 0 if z < 1 else 1 if z < 4.5 else 2
                offset = Vector((0, 0, 1 + 1.7 * level))
            else:
                offset = Vector((0, 0, 0))
            shift = offset * explosion
            obj.location = initial + shift
            shown.extend(v + shift for v in corners)
        for obj, corners in envelope:
            obj.hide_render = progress >= 0.27
            if not obj.hide_render:
                shown.extend(corners)
        angle = math.radians(-57 + 10 * math.sin(math.tau * progress))
        direction = Vector((math.cos(angle), math.sin(angle), 0.55)).normalized()
        rotation = (-direction).to_track_quat("-Z", "Y")
        right, up = rotation @ Vector((1, 0, 0)), rotation @ Vector((0, 1, 0))
        x = [p.dot(right) for p in shown]
        y = [p.dot(up) for p in shown]
        subject = (
            center
            + right * ((max(x) + min(x)) / 2 - center.dot(right))
            + up * ((max(y) + min(y)) / 2 - center.dot(up))
        )
        camera.location = subject + direction * span * 1.5
        camera.rotation_euler = rotation.to_euler()
        camera.data.ortho_scale = 1.11 * max(max(x) - min(x), (max(y) - min(y)) * 1.6)
        scene.render.filepath = str(output / f"frame-{i:03d}.png")
        bpy.ops.render.render(write_still=True, scene=scene.name)
    print(
        json.dumps(
            {"members": dict(counts), "zRangeM": [lo.z, hi.z], "frames": frame_count}
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--frames", type=int, default=24)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1 :])
    render(args.output.resolve(), args.frames)
