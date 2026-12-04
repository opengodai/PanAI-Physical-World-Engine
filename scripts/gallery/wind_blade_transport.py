"""Render the synthetic blade-transport trace, then compose its plan-view clearance replay."""

import argparse
import json
import math
import sys
from pathlib import Path


def route(s, radius):
    arc = math.pi * radius / 2
    if s < 0:
        return s, 0.0, 0.0
    if s > arc:
        return radius, radius + s - arc, math.pi / 2
    a = s / radius
    return radius * math.sin(a), radius * (1 - math.cos(a)), a


def indices(data):
    last = len(data["poses"]) - 1
    return sorted({round(i * last / 39) for i in range(40)} | {data["criticalPose"]})


def render(data, output):
    import bpy
    from mathutils import Vector

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 12
    scene.cycles.use_denoising = True
    scene.render.use_persistent_data = True
    pref = bpy.context.preferences.addons["cycles"].preferences
    try:
        pref.compute_device_type = "CUDA"
        pref.refresh_devices()
        cards = [d for d in pref.devices if d.type == "CUDA"]
        if cards:
            for d in pref.devices:
                d.use = d == cards[0]
            scene.cycles.device = "GPU"
    except TypeError:
        pass
    scene.render.resolution_x, scene.render.resolution_y = 920, 560
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.world = bpy.data.worlds.new("Overcast daylight")
    scene.world.color = (0.45, 0.52, 0.64)

    def mat(name, rgb, rough=0.55, metallic=0):
        material = bpy.data.materials.new(name)
        material.use_nodes = True
        shader = material.node_tree.nodes.get("Principled BSDF")
        shader.inputs["Base Color"].default_value = (*rgb, 1)
        shader.inputs["Roughness"].default_value = rough
        shader.inputs["Metallic"].default_value = metallic
        return material

    steel = mat("Galvanized steel", (0.32, 0.39, 0.44), 0.28, 0.68)
    load = mat("Blade composite", (0.88, 0.89, 0.84), 0.37)
    accent = mat("Blade tip marking", (0.86, 0.19, 0.03))
    amber = mat("Transporter ochre", (0.73, 0.32, 0.035), 0.39, 0.25)
    rubber = mat("Rubber", (0.021, 0.024, 0.025), 0.75)
    glass = mat("Cab glazing", (0.04, 0.135, 0.18), 0.20, 0.35)
    asphalt = mat("Pavement", (0.105, 0.12, 0.13), 0.82)
    grass = mat("Grass verge", (0.14, 0.20, 0.075), 0.88)
    paint = mat("Road edge", (0.89, 0.84, 0.64))
    for material, low, high, scale in (
        (grass, (0.07, 0.10, 0.04), (0.25, 0.32, 0.12), 0.16),
        (asphalt, (0.075, 0.083, 0.09), (0.16, 0.17, 0.18), 1.7),
    ):
        tree = material.node_tree
        noise = tree.nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = scale
        tree.links.new(
            tree.nodes.new("ShaderNodeNewGeometry").outputs["Position"],
            noise.inputs["Vector"],
        )
        ramp = tree.nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].color = (*low, 1)
        ramp.color_ramp.elements[1].color = (*high, 1)
        tree.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
        tree.links.new(
            ramp.outputs["Color"],
            tree.nodes.get("Principled BSDF").inputs["Base Color"],
        )

    def mesh(name, vertices, faces, material, parent=None):
        geo = bpy.data.meshes.new(name)
        geo.from_pydata(vertices, [], faces)
        geo.update()
        obj = bpy.data.objects.new(name, geo)
        scene.collection.objects.link(obj)
        geo.materials.append(material)
        obj.parent = parent
        return obj

    def box(name, pos, dim, material, parent=None):
        bpy.ops.mesh.primitive_cube_add(size=1)
        obj = bpy.context.object
        obj.name = name
        obj.parent = parent
        obj.location = pos
        obj.dimensions = dim
        obj.data.materials.append(material)
        return obj

    def cylinder(name, pos, radius, depth, material, parent, rotation):
        bpy.ops.mesh.primitive_cylinder_add(vertices=32, radius=radius, depth=depth)
        obj = bpy.context.object
        obj.name = name
        obj.parent = parent
        obj.location = pos
        obj.rotation_euler = rotation
        obj.data.materials.append(material)
        return obj

    def pivot(name):
        obj = bpy.data.objects.new(name, None)
        scene.collection.objects.link(obj)
        return obj

    def strip(name, low, high, z, material):
        verts = []
        faces = []
        for i, s in enumerate(range(-220, 420)):
            x, y, h = route(s, data["turnRadiusM"])
            for off in (low, high):
                verts.append((x - off * math.sin(h), y + off * math.cos(h), z))
            if i:
                faces.append((2 * i - 2, 2 * i, 2 * i + 1, 2 * i - 1))
        mesh(name, verts, faces, material)

    box("Terrain", (0, 55, -0.12), (900, 900, 0.20), grass)
    half = data["roadHalfWidthM"]
    strip("Access road", -half, half, 0, asphalt)
    for side in (-half, half):
        strip("Boundary", side - 0.12, side + 0.12, 0.012, paint)
    for s in range(-150, 310, 12):
        x, y, h = route(s, data["turnRadiusM"])
        box("Lane marking", (x, y, 0.016), (4, 0.19, 0.02), paint).rotation_euler.z = h
    for s in range(-110, 285, 20):
        x, y, h = route(s, data["turnRadiusM"])
        off = half + 2
        post = (x - math.sin(h) * off, y + math.cos(h) * off)
        box("Inside verge post", (*post, 0.7), (0.18, 0.18, 1.4), paint)
        box("Reflector", (*post, 1.15), (0.19, 0.19, 0.23), accent)
    carriers = [pivot("Tractor and front carrier"), pivot("Rear steering dolly")]
    for i, carrier in enumerate(carriers):
        box("Multi-axle platform", (0, 0, 1.18), (9.3, 3.5, 0.70), amber, carrier)
        pedestal_top = 2.78 if i == 0 else 4.32
        box(
            "Support cradle",
            (0, 0, (1.53 + pedestal_top) / 2),
            (2.4, 3.35, pedestal_top - 1.53),
            steel,
            carrier,
        )
        for x in (-3.3, -1.1, 1.1, 3.3):
            for sign in (-1, 1):
                cylinder(
                    "Tyre",
                    (x, 1.68 * sign, 0.67),
                    0.64,
                    0.46,
                    rubber,
                    carrier,
                    (math.pi / 2, 0, 0),
                )
                cylinder(
                    "Wheel hub",
                    (x, 1.93 * sign, 0.67),
                    0.34,
                    0.04,
                    steel,
                    carrier,
                    (math.pi / 2, 0, 0),
                )
        if i == 0:
            box("Tractor chassis", (6.5, 0, 1.0), (5.2, 2.55, 0.48), steel, carrier)
            box("Cab", (8.1, 0, 2.36), (2.55, 2.65, 2.22), amber, carrier)
            box("Windscreen", (9.39, 0, 2.71), (0.025, 2.42, 1.03), glass, carrier)
            for sign in (-1, 1):
                box(
                    "Side window",
                    (8.28, 1.334 * sign, 2.71),
                    (1.83, 0.024, 1.0),
                    glass,
                    carrier,
                )
                cylinder(
                    "Front wheel",
                    (8.2, 1.19 * sign, 0.66),
                    0.64,
                    0.40,
                    rubber,
                    carrier,
                    (math.pi / 2, 0, 0),
                )
    blade = pivot("104 m blade")
    cylinder(
        "Root attachment flange",
        (0.12, 0, 0),
        2.02,
        0.24,
        steel,
        blade,
        (0, math.pi / 2, 0),
    )
    for k in range(24):
        a = math.tau * k / 24
        cylinder(
            "Root attachment stud",
            (-0.05, 1.81 * math.cos(a), 1.81 * math.sin(a)),
            0.09,
            0.16,
            rubber,
            blade,
            (0, math.pi / 2, 0),
        )
    vertices = []
    faces = []
    rings = data["bladeSectionsM"]
    for j, (x, width) in enumerate(rings):
        for k in range(48):
            a = math.tau * k / 48
            chord = width * 0.5 * math.cos(a)
            # Circular attachment at root, tapered asymmetric aerofoil farther out.
            z = (
                width
                * 0.5
                * math.sin(a)
                * (1 if x <= 5 else 0.23 * (1 + 0.6 * math.cos(a)))
            )
            vertices.append((x, chord, z))
            if j:
                nxt = (k + 1) % 48
                faces.append(
                    ((j - 1) * 48 + k, (j - 1) * 48 + nxt, j * 48 + nxt, j * 48 + k)
                )
    faces.extend(
        (tuple(reversed(range(48))), tuple(range(len(vertices) - 48, len(vertices))))
    )
    surface = mesh("Composite outer shell", vertices, faces, load, blade)
    surface.data.materials.append(accent)
    for face in surface.data.polygons:
        face.use_smooth = len(face.vertices) == 4
        if face.center.x > 98:
            face.material_index = 1
    light = bpy.data.lights.new("Afternoon light", "SUN")
    light.energy, light.angle = 3.1, 0.09
    sun = bpy.data.objects.new("Sun", light)
    scene.collection.objects.link(sun)
    sun.rotation_euler = (0.52, -0.49, -0.55)
    camera = bpy.data.objects.new("Tracking camera", bpy.data.cameras.new("Tracking"))
    scene.collection.objects.link(camera)
    scene.camera = camera
    camera.data.type = "ORTHO"
    camera.data.clip_end = 1000
    output.mkdir()
    for index, p in enumerate(indices(data)):
        pose = data["poses"][p]
        for obj, key, yaw in zip(
            carriers, ("front", "rear"), ("frontYaw", "rearYaw"), strict=True
        ):
            obj.location = (*pose[key], 0)
            obj.rotation_euler.z = pose[yaw]
        blade.location = (*pose["front"], 4.62)
        blade.rotation_euler.z = pose["bladeYaw"]
        root = Vector(blade.location)
        tip = Vector((*pose["tip"], 4.62))
        center = root.lerp(tip, 0.45)
        # Keep the cargo broadside while revealing the vehicle steering angles.
        a = pose["bladeYaw"] + math.pi * (
            0.38 + 0.12 * math.sin(index / len(indices(data)) * math.tau)
        )
        camera.location = center + Vector((105 * math.cos(a), 105 * math.sin(a), 69))
        camera.rotation_euler = (
            (center - camera.location).to_track_quat("-Z", "Y").to_euler()
        )
        camera.data.ortho_scale = 128
        scene.render.filepath = str(output / f"{index:03d}.png")
        bpy.ops.render.render(write_still=True)


def compose(data, frames, target):
    from PIL import Image, ImageDraw, ImageFont

    imgs = []
    radius = data["turnRadiusM"]
    path = [route(s, radius) for s in range(-145, 295)]

    def xy(point):
        return (965 + (point[0] - 4) * 1.32, 399 - (point[1] - 35) * 1.32)

    def edge(offset):
        return [
            xy((x - offset * math.sin(h), y + offset * math.cos(h))) for x, y, h in path
        ]

    for i, k in enumerate(indices(data)):
        p = data["poses"][k]
        img = Image.new("RGB", (1160, 650), "#111e28")
        d = ImageDraw.Draw(img)

        def title(loc, t, size, bold=False, color="#edf5f6", canvas=d):
            canvas.text(
                loc,
                t,
                font=ImageFont.truetype(
                    "DejaVuSans" + ("-Bold" if bold else "") + ".ttf", size
                ),
                fill=color,
            )

        title((26, 16), "PanAI  /  WIND BLADE TRANSPORT", 29, True)
        title(
            (27, 55),
            "104 m blade    /    two steerable carriers    /    simulated access road",
            16,
            color="#aec5ce",
        )
        img.paste(
            Image.open(frames / f"{i:03d}.png").convert("RGB").resize((756, 460)),
            (24, 100),
        )
        # Paint the plan in its own panel to clip long roads at the panel edges.
        panel = Image.new("RGB", img.size, "#172d3a")
        plan = ImageDraw.Draw(panel)
        half = data["roadHalfWidthM"]
        plan.polygon(edge(half) + edge(-half)[::-1], fill="#465b65")
        for q in data["poses"][: k + 1]:
            c, s = math.cos(q["bladeYaw"]), math.sin(q["bladeYaw"])
            px, py = q["front"]
            flank = [
                [
                    (px + c * d - s * sign * w / 2, py + s * d + c * sign * w / 2)
                    for d, w in data["bladeSectionsM"]
                ]
                for sign in (-1, 1)
            ]
            plan.polygon([xy(pt) for pt in flank[0] + flank[1][::-1]], fill="#427775")
        plan.line(edge(half), fill="#bdcbd0", width=2)
        plan.line(edge(-half), fill="#bdcbd0", width=2)
        plan.line(
            [xy(q["tip"]) for q in data["poses"][: k + 1]] or [xy(p["tip"])],
            fill="#ffab5c",
            width=3,
        )
        plan.line([xy(p["front"]), xy(p["tip"])], fill="white", width=3)
        for key in ("front", "rear", "tip"):
            x, y = xy(p[key])
            plan.ellipse(
                (x - 4, y - 4, x + 4, y + 4),
                fill="#ffab5c" if key == "tip" else "#58dfcc",
            )
        img.paste(panel.crop((800, 155, 1136, 560)), (800, 155))
        title((805, 110), "TIP SWEEP  /  PLAN", 19, True)
        title(
            (805, 138), "Teal: swept blade   ·   Orange: tip path", 14, color="#aec5ce"
        )
        title(
            (28, 580),
            "Blade length 104 m   ·   support span 64 m   ·   bend radius 76 m",
            17,
        )
        title(
            (804, 579),
            f"Edge margin  {p['clearanceM']:+.1f} m",
            20,
            True,
            "#ffab5c" if p["clearanceM"] < 0 else "#58dfcc",
        )
        title(
            (28, 615),
            "Offline geometry model · route and vehicles assumed",
            14,
            color="#aec5ce",
        )
        imgs.append(img)
    critical = indices(data).index(data["criticalPose"])
    durations = [130] * len(imgs)
    durations[critical] = 1150
    with target.open("xb") as stream:
        imgs[0].save(
            stream,
            format="GIF",
            save_all=True,
            append_images=imgs[1:],
            duration=durations,
            loop=0,
            optimize=True,
        )


if __name__ == "__main__":
    blender = "--" in sys.argv
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument("frames", type=Path)
    if not blender:
        parser.add_argument("output", type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1 :] if blender else None)
    trace = json.loads(args.trace.read_text())
    if blender:
        render(trace, args.frames.resolve())
    else:
        compose(trace, args.frames, args.output)
