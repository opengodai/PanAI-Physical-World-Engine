"""Tessellate a named STEP assembly and render it in a Blender workshop."""

import argparse
import json
import math
import sys
from pathlib import Path


def prepare(source, target):
    import cadquery as cq

    report = json.loads((source / "assembly.json").read_text())
    assembly = cq.Assembly.importStep(str(source / "conveyor-drive.step"))
    meshes = []
    for stage in report["stages"]:
        for component in stage["components"]:
            name = component["name"]
            item = assembly.objects[name]
            shape = item.obj.moved(item.loc)
            if len(shape.Solids()) != 1:
                raise ValueError(f"Expected one STEP solid for {name}")
            points, faces = shape.tessellate(0.8, 0.12)
            meshes.append(
                {
                    "name": name,
                    "stage": stage["id"],
                    "faces": faces,
                    "points": [[xyz / 1000 for xyz in p.toTuple()] for p in points],
                }
            )
    if len(meshes) != report["components"] or len({m["name"] for m in meshes}) != len(
        meshes
    ):
        raise ValueError("STEP component inventory differs from the manifest")
    with target.open("x") as stream:
        json.dump(meshes, stream, separators=(",", ":"))
    print(f"Prepared {len(meshes)} STEP components in metres")


def render(source, output, frame_count, selected):
    import bpy
    from bpy_extras.object_utils import world_to_camera_view
    from mathutils import Vector

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    output.mkdir()
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 24
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 5
    scene.render.use_persistent_data = True
    preferences = bpy.context.preferences.addons["cycles"].preferences
    try:
        preferences.compute_device_type = "CUDA"
        preferences.refresh_devices()
        cards = [device for device in preferences.devices if device.type == "CUDA"]
        if cards:
            for device in preferences.devices:
                device.use = device == cards[0]
            scene.cycles.device = "GPU"
    except TypeError:
        pass
    scene.render.resolution_x, scene.render.resolution_y = 960, 540
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.view_settings.exposure = -0.55
    scene.world = bpy.data.worlds.new("Workshop ambient")
    scene.world.color = (0.17, 0.19, 0.23)

    def material(name, dark, light, roughness, metallic, scale, relief=0.1):
        mat = bpy.data.materials.new(name)
        mat.diffuse_color = (*light, 1)
        mat.use_nodes = True
        nodes = mat.node_tree.nodes
        links = mat.node_tree.links
        shader = nodes.get("Principled BSDF")
        shader.inputs["Metallic"].default_value = metallic
        shader.inputs["Roughness"].default_value = roughness
        noise = nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = scale
        noise.inputs["Detail"].default_value = 3
        coord = nodes.new("ShaderNodeTexCoord")
        links.new(coord.outputs["Object"], noise.inputs["Vector"])
        ramp = nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].position = 0.23
        ramp.color_ramp.elements[1].position = 0.79
        ramp.color_ramp.elements[0].color = (*dark, 1)
        ramp.color_ramp.elements[1].color = (*light, 1)
        links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
        links.new(ramp.outputs["Color"], shader.inputs["Base Color"])
        bump = nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = relief
        bump.inputs["Distance"].default_value = 0.003
        links.new(noise.outputs["Fac"], bump.inputs["Height"])
        links.new(bump.outputs["Normal"], shader.inputs["Normal"])
        return mat

    paint = material(
        "Graphite powder coat",
        (0.027, 0.052, 0.065),
        (0.067, 0.112, 0.132),
        0.37,
        0.28,
        125,
    )
    motor = material(
        "Petrol blue enamel", (0.02, 0.13, 0.16), (0.042, 0.30, 0.34), 0.30, 0.27, 170
    )
    reducer = material(
        "Cast housing enamel",
        (0.035, 0.116, 0.125),
        (0.075, 0.236, 0.249),
        0.43,
        0.29,
        190,
    )
    steel = material(
        "Machined steel", (0.20, 0.22, 0.24), (0.43, 0.48, 0.52), 0.25, 0.79, 360
    )
    guard = material(
        "Safety amber powder coat",
        (0.54, 0.22, 0.028),
        (0.96, 0.57, 0.067),
        0.38,
        0.18,
        100,
    )
    rubber = material(
        "Fabric-reinforced rubber",
        (0.012, 0.014, 0.015),
        (0.035, 0.039, 0.041),
        0.69,
        0.02,
        250,
    )
    concrete = material(
        "Trowelled concrete",
        (0.025, 0.034, 0.046),
        (0.075, 0.086, 0.10),
        0.67,
        0.06,
        11,
        0.27,
    )
    wall = material("Cladding", (0.05, 0.065, 0.08), (0.085, 0.11, 0.14), 0.58, 0.1, 33)
    moving_parts = []
    meshes = json.loads(source.read_text())
    for item in meshes:
        name = item["name"]
        stage = item["stage"]
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(item["points"], [], item["faces"])
        mesh.update()
        obj = bpy.data.objects.new(name, mesh)
        scene.collection.objects.link(obj)
        moving_parts.append((obj, name, stage))
        if stage == "guards":
            mat = guard
        elif stage == "belt" or name.startswith(("lagged-drum", "coupling-insert")):
            mat = rubber
        elif name.startswith(("motor-", "fan-", "terminal-box")):
            mat = motor
        elif name.startswith(("reducer-lower", "bolted-reducer")):
            mat = reducer
        elif stage == "drum" or name.startswith(
            ("cover-bolt", "coupling-hub", "foot-")
        ):
            mat = steel
        else:
            mat = paint
        mesh.materials.append(mat)
        if name.startswith(
            (
                "shaft-",
                "lagged-drum",
                "carry-idler",
                "return-idler",
                "motor-fin",
                "motor-frame",
                "fan-end",
                "coupling-",
            )
        ):
            for polygon in mesh.polygons:
                polygon.use_smooth = abs(polygon.normal.y) < 0.95

    def box(name, position, dims, mat):
        bpy.ops.mesh.primitive_cube_add(size=1, location=position)
        obj = bpy.context.object
        obj.name = name
        obj.dimensions = dims
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        obj.data.materials.append(mat)
        return obj

    box("Concrete slab", (1, 0, -0.12), (32, 24, 0.24), concrete)
    box("Rear wall", (1, 4.15, 3), (26, 0.15, 6), wall)
    box("Rear wall base", (1, 4.05, 0.18), (26, 0.15, 0.36), concrete)
    for x in range(-10, 13, 3):
        box("Portal column", (x, 3.92, 2.9), (0.20, 0.33, 5.8), paint)
        box("Portal crossbeam", (x, -1.3, 4.9), (0.21, 10.6, 0.28), paint)
    for x in range(-10, 13):
        box("Cladding seam", (x, 4.06, 2.5), (0.018, 0.026, 5), steel)
    for x in range(-10, 13):
        box("Aisle marking", (x * 0.48, -2.58, 0.002), (0.32, 0.038, 0.004), guard)
    for y in (-3.1, 1.55, 3.05):
        box("Floor joint", (1, y, 0.001), (24, 0.009, 0.002), paint)
    for x in (-3.7, 6.2):
        box("Steel material bin", (x, 2.75, 0.41), (1.38, 0.80, 0.82), paint)
        for dx in (-0.47, 0.47):
            box("Material bin skid", (x + dx, 2.75, 0.11), (0.13, 0.99, 0.15), steel)

    def aim(obj, point):
        obj.rotation_euler = (
            (Vector(point) - obj.location).to_track_quat("-Z", "Y").to_euler()
        )

    def area(name, where, where_to, energy, width, height, color):
        light = bpy.data.lights.new(name, "AREA")
        light.energy, light.shape, light.size, light.size_y = (
            energy,
            "RECTANGLE",
            width,
            height,
        )
        light.color = color
        obj = bpy.data.objects.new(name, light)
        scene.collection.objects.link(obj)
        obj.location = where
        aim(obj, where_to)

    area(
        "High bay above assembly",
        (1.0, -0.45, 4.45),
        (1, -0.5, 0),
        1000,
        4.2,
        1.4,
        (1, 0.92, 0.80),
    )
    area(
        "Side loading-door daylight",
        (-3.1, -1.5, 3.3),
        (0.8, -0.45, 0.5),
        1300,
        3.1,
        2.8,
        (0.80, 0.91, 1),
    )
    area(
        "High bay fill",
        (4.0, 1.7, 4.42),
        (1.35, -0.4, 0.4),
        1350,
        3.0,
        1.2,
        (0.86, 0.94, 1),
    )
    area("Rear wall wash", (0, 2.2, 4.27), (1, 4, 1.6), 500, 6, 1, (1, 0.90, 0.77))

    data = bpy.data.cameras.new("Workshop camera")
    cam = bpy.data.objects.new("Workshop camera", data)
    scene.collection.objects.link(cam)
    scene.camera = cam
    # Lift the belt and lid off their actual CAD seats, then reseat them for the final shot.
    for i in range(frame_count):
        if selected is not None and i != selected:
            continue
        t = i / max(1, frame_count - 1)
        opened = 0.5 - 0.5 * math.cos(math.tau * min(1.0, max(0.0, (t - 0.12) / 0.69)))
        for obj, name, stage in moving_parts:
            lift = 0.0
            if stage == "guards":
                lift = 1.14
            elif stage == "belt":
                lift = 0.82
            elif name == "bolted-reducer-cover" or name.startswith("cover-bolt"):
                lift = 0.42
            obj.location.z = opened * lift
        if 0.69 <= t < 0.86:
            cam.location = (1.35, -3.12, 1.70)
            aim(cam, (0.09, -1.12, 0.81))
            cam.data.lens = 50
        else:
            angle = math.radians(-132 + 34 * t)
            cam.location = (
                1.18 + 5.65 * math.cos(angle),
                -0.68 + 5.65 * math.sin(angle),
                3.25 + 0.7 * opened,
            )
            aim(cam, (1.11, -0.61, 0.54 + 0.43 * opened))
            cam.data.lens = 42
            bpy.context.view_layer.update()
            corners = [
                world_to_camera_view(scene, cam, obj.matrix_world @ Vector(corner))
                for obj, _, _ in moving_parts
                for corner in obj.bound_box
            ]
            # Fit the assembled and lifted geometry to the same safe picture area.
            extent = max(abs(value - 0.5) for point in corners for value in point[:2])
            cam.data.lens *= min(1.0, 0.455 / max(extent, 0.001))
        scene.render.filepath = str(output / f"frame-{i:03d}.png")
        bpy.ops.render.render(write_still=True)
    print(
        f"Rendered workshop scene from {len(meshes)} STEP components on {scene.cycles.device}"
    )


if __name__ == "__main__":
    if "--" in sys.argv:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("mesh_data", type=Path)
        parser.add_argument("output", type=Path)
        parser.add_argument("--frames", type=int, default=24)
        parser.add_argument("--preview", type=int)
        args = parser.parse_args(sys.argv[sys.argv.index("--") + 1 :])
        if args.frames < 3 or (
            args.preview is not None and not 0 <= args.preview < args.frames
        ):
            parser.error(
                "Specify at least three frames and a preview index within the frame range"
            )
        render(
            args.mesh_data.resolve(), args.output.resolve(), args.frames, args.preview
        )
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("assembly", type=Path)
        parser.add_argument("output", type=Path)
        args = parser.parse_args()
        prepare(args.assembly, args.output)
