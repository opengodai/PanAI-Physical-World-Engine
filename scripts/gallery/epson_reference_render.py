"""Render the PanAI 6R cell from a solved reference trajectory in Blender."""

import argparse
import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Quaternion, Vector


def curved_stock(scene, trace, coat, metal):
    """Intersect each stock radius with sampled ball-end cutter volumes."""
    center = np.asarray(trace["sphereCenterM"])
    radius = trace["sphereRadiusM"]
    ball = trace["cutterRadiusM"]
    bounds = trace["stockBoundsM"]
    u, v = [np.linspace(a, b, 1 + round((b - a) / 0.0007)) for a, b in bounds]
    lat, lon = np.meshgrid(
        (u - center[0]) / radius, (v - center[1]) / radius, indexing="ij"
    )
    normals = np.stack(
        (np.sin(lat), np.cos(lat) * np.sin(lon), np.cos(lat) * np.cos(lon)), axis=-1
    )
    remaining = np.full(lat.shape, radius)
    nx, ny = lat.shape
    verts = (center + normals * radius).reshape(-1, 3)
    faces = [
        (i * ny + j, (i + 1) * ny + j, (i + 1) * ny + j + 1, i * ny + j + 1)
        for i in range(nx - 1)
        for j in range(ny - 1)
    ]
    top_faces = len(faces)
    perimeter = np.concatenate(
        (
            np.arange(0, nx * ny, ny),
            np.arange((nx - 1) * ny + 1, nx * ny),
            np.arange((nx - 1) * ny - 1, 0, -ny),
            np.arange(ny - 2, 0, -1),
        )
    )
    bottom = verts[perimeter].copy()
    bottom[:, 2] = 0.543
    base = len(verts)
    for k, idx in enumerate(perimeter):
        nxt = (k + 1) % len(perimeter)
        faces.append((idx, base + k, base + nxt, perimeter[nxt]))
    faces.append(tuple(reversed(range(base, base + len(bottom)))))
    coords = np.vstack((verts, bottom)).astype(np.float32)
    mesh = bpy.data.meshes.new("Spherical workpiece · ball-end swept stock")
    mesh.from_pydata(coords.tolist(), [], faces)
    mesh.materials.append(coat)
    mesh.materials.append(metal)
    smooth = np.zeros(len(faces), dtype=bool)
    smooth[:top_faces] = True
    mesh.polygons.foreach_set("use_smooth", smooth)
    scene.collection.objects.link(
        bpy.data.objects.new("Clamped spherical workpiece", mesh)
    )
    cursor = 0
    colors = np.zeros(len(faces), dtype=np.int32)

    def advance(count):
        nonlocal cursor
        for a, b, *xyz in trace["ballContacts"][cursor:count]:
            # Bound the search in the spherical chart, including the latitude scale factor.
            pad = 2 * ball
            window = (
                slice(*u.searchsorted([a - pad, a + pad])),
                slice(*v.searchsorted([b - pad, b + pad])),
            )
            direction = normals[window]
            vector = np.asarray(xyz) - center
            projection = direction @ vector
            disc = ball**2 - (vector @ vector - projection**2)
            hit = disc >= 0
            depth = remaining[window]
            depth[hit] = np.minimum(depth[hit], projection[hit] - np.sqrt(disc[hit]))
        cursor = count
        coords[:base] = (center + normals * remaining[:, :, None]).reshape(-1, 3)
        mesh.vertices.foreach_set("co", coords.ravel())
        cut = remaining < radius - 1e-6
        colors[:top_faces] = (
            cut[:-1, :-1] & cut[1:, :-1] & cut[1:, 1:] & cut[:-1, 1:]
        ).ravel()
        mesh.polygons.foreach_set("material_index", colors)
        mesh.update()

    return advance


def render(source, output, preview):
    trace = json.loads(source.read_text())
    engraving = trace.get("operation") == "engraving"
    multihead = engraving and "headLetters" in trace
    curved = trace.get("surfaceModel") == "spherical-cap"
    trajectory = trace["frames"]
    if engraving:
        times = [f["timeS"] for f in trajectory]
        indices = np.searchsorted(times, np.linspace(0, times[-1], 46))
        finish_frames = 12 if curved else 4
        frames = [trajectory[i] for i in indices.tolist()] + [
            trajectory[-1]
        ] * finish_frames
    else:
        frames = trajectory[::2]
    if preview is not None and not 0 <= preview < len(frames):
        raise ValueError("Preview index outside the rendered frame range")
    output.mkdir()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 28
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 6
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
    scene.view_settings.exposure = -0.40
    scene.world = bpy.data.worlds.new("Cell ambient")
    scene.world.color = (0.18, 0.20, 0.25)

    def material(name, color, metallic, roughness):
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        shader = mat.node_tree.nodes.get("Principled BSDF")
        shader.inputs["Base Color"].default_value = (*color, 1)
        shader.inputs["Metallic"].default_value = metallic
        shader.inputs["Roughness"].default_value = roughness
        return mat

    white = material("Ceramic-white cast housings", (0.57, 0.64, 0.68), 0.27, 0.28)
    blue = material("Indigo joint collars", (0.035, 0.10, 0.30), 0.47, 0.30)
    steel = material("Brushed steel", (0.34, 0.39, 0.42), 0.83, 0.26)
    dark = material("Dark anodized fixture", (0.046, 0.068, 0.086), 0.45, 0.42)
    floor = material("Concrete floor", (0.25, 0.28, 0.30), 0.08, 0.65)
    machine = material("Machine panels", (0.24, 0.31, 0.34), 0.34, 0.34)
    amber = material("Cell safety marking", (0.85, 0.41, 0.034), 0.19, 0.42)
    red = material("Operator stop button", (0.67, 0.035, 0.02), 0.15, 0.32)
    fastener = material("Black oxide fasteners", (0.04, 0.046, 0.055), 0.70, 0.32)
    if multihead or curved:
        floor = material("Graphite shop floor", (0.046, 0.060, 0.076), 0.15, 0.55)
        machine = material("Powder coated cell wall", (0.075, 0.10, 0.13), 0.18, 0.38)
        plate_coat = material("Dark anodized stock", (0.012, 0.030, 0.043), 0.55, 0.30)
        scene.view_settings.exposure = -0.85

    def finish(obj, name, mat, bevel):
        obj.name = name
        obj.data.materials.append(mat)
        if bevel:
            mod = obj.modifiers.new("Machined edge radius", "BEVEL")
            mod.width, mod.segments = bevel, 3
            normal = obj.modifiers.new("Weighted normals", "WEIGHTED_NORMAL")
            normal.keep_sharp = True
        return obj

    def box(name, p, dims, mat, bevel=0.006):
        bpy.ops.mesh.primitive_cube_add(size=1, location=p)
        obj = bpy.context.object
        obj.scale = dims
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        return finish(obj, name, mat, bevel)

    def cylinder(name, p, r, depth, mat, v=64, bevel=0.003):
        bpy.ops.mesh.primitive_cylinder_add(
            vertices=v, radius=r, depth=depth, location=p
        )
        obj = bpy.context.object
        for poly in obj.data.polygons:
            poly.use_smooth = abs(poly.normal.z) < 0.75
        return finish(obj, name, mat, bevel)

    def attach(obj, parent, location, angles=(0, 0, 0)):
        obj.parent = parent
        obj.location = location
        obj.rotation_euler = angles
        return obj

    def pivot(name):
        obj = bpy.data.objects.new(name, None)
        scene.collection.objects.link(obj)
        return obj

    def text(label, where, size, mat, rotation=(0, 0, 0)):
        curve = bpy.data.curves.new(label, "FONT")
        curve.body, curve.size, curve.extrude = label, size, 0.0003
        obj = bpy.data.objects.new(label, curve)
        scene.collection.objects.link(obj)
        obj.location, obj.rotation_euler = where, rotation
        obj.data.materials.append(mat)

    box("Sealed concrete", (0, 0, -0.10), (20, 20, 0.20), floor, 0.0)
    box("Rear workshop wall", (-1.3, 0, 1.8), (0.10, 14, 3.6), machine)
    for y in (-2.9, -1.6, 0, 1.6, 2.9):
        box("Wall column", (-1.21, y, 1.8), (0.14, 0.09, 3.6), dark)
    for y in (-0.95, 0.95):
        box("Yellow perimeter line", (0.65, y, 0.002), (2.45, 0.038, 0.004), amber, 0)
    if curved:
        attach_axis = (0, math.pi / 2, 0)
        box("Fixed pedestal", (0.69, 0, 0.245), (0.47, 0.76, 0.49), dark, 0.027)
        box("Fixture base", (0.69, 0, 0.516), (0.41, 0.70, 0.054), steel, 0.015)
        for y in (-0.255, 0.255):
            box("Mounting lug", (0.69, y, 0.549), (0.12, 0.075, 0.014), dark, 0.004)
            cylinder("Fixture screw", (0.69, y * 1.08, 0.559), 0.012, 0.009, steel, 12)
        groove = material("Freshly cut alloy", (0.46, 0.43, 0.36), 0.78, 0.32)
        update_stock = curved_stock(scene, trace, plate_coat, groove)
    elif engraving:
        x_bounds, y_bounds = trace["stockBoundsM"]
        top = trace["stockTopM"]
        plate_center = (sum(x_bounds) / 2, sum(y_bounds) / 2)
        box("Fixed pedestal", (*plate_center, 0.245), (0.47, 0.76, 0.49), dark, 0.027)
        box("Fixture base", (*plate_center, 0.516), (0.41, 0.70, 0.054), steel, 0.015)
        box(
            "Plate side walls",
            (*plate_center, top - 0.010),
            (0.26, 0.56, 0.014),
            blue,
            0.002,
        )
        for y in (-0.29, 0.29):
            box(
                "Fixed low-profile clamp",
                (0.69, y, 0.551),
                (0.11, 0.042, 0.028),
                dark,
                0.004,
            )
            cylinder("Clamp fastener", (0.69, y, 0.567), 0.013, 0.007, steel, 12)
        attach_axis = (0, math.pi / 2, 0)
        # Rasterize the swept cutter disc onto a height field. Low cells expose the groove.
        nx, ny = (261, 561) if multihead else (131, 281)
        xx, yy = np.meshgrid(
            np.linspace(*x_bounds, nx), np.linspace(*y_bounds, ny), indexing="ij"
        )
        coords = np.column_stack(
            (xx.ravel(), yy.ravel(), np.full(xx.size, top))
        ).astype(np.float32)
        faces = [
            (i * ny + j, (i + 1) * ny + j, (i + 1) * ny + j + 1, i * ny + j + 1)
            for i in range(nx - 1)
            for j in range(ny - 1)
        ]
        plate = bpy.data.meshes.new("Swept stock height field")
        plate.from_pydata(coords.tolist(), [], faces)
        plate.materials.append(plate_coat if multihead else blue)
        plate.materials.append(steel)
        plate_obj = bpy.data.objects.new("Engraving stock", plate)
        scene.collection.objects.link(plate_obj)
        cut_cells = np.zeros(xx.shape, dtype=bool)
        cursor = 0

        def update_stock(count):
            nonlocal cursor
            for start, end in trace["cutsXYm"][cursor:count]:
                dx, dy = np.subtract(end, start)
                length2 = dx * dx + dy * dy
                scale = (
                    np.clip(
                        ((xx - start[0]) * dx + (yy - start[1]) * dy) / length2, 0, 1
                    )
                    if length2
                    else 0
                )
                cut_cells[:] |= (xx - start[0] - dx * scale) ** 2 + (
                    yy - start[1] - dy * scale
                ) ** 2 <= trace["cutterRadiusM"] ** 2
            cursor = count
            coords[:, 2] = top - trace["cutDepthM"] * cut_cells.ravel()
            plate.vertices.foreach_set("co", coords.ravel())
            cut_faces = (
                cut_cells[:-1, :-1]
                & cut_cells[1:, :-1]
                & cut_cells[1:, 1:]
                & cut_cells[:-1, 1:]
            )
            plate.polygons.foreach_set(
                "material_index", cut_faces.astype(np.int32).ravel()
            )
            plate.update()

    if not engraving:
        box("CNC base", (0.64, 0.83, 0.19), (0.84, 0.79, 0.38), dark, 0.032)
        box("CNC rear housing", (0.66, 1.17, 0.85), (0.83, 0.13, 1.10), machine, 0.027)
        box("CNC roof", (0.65, 0.93, 1.39), (0.84, 0.60, 0.09), machine, 0.022)
        box(
            "CNC left enclosure",
            (0.26, 0.91, 0.88),
            (0.087, 0.54, 1.02),
            machine,
            0.018,
        )
        box(
            "Machine face upright",
            (1.03, 0.91, 0.89),
            (0.09, 0.56, 0.97),
            machine,
            0.018,
        )
        box("Operator panel", (1.11, 0.78, 1.12), (0.15, 0.13, 0.24), dark, 0.011)
        box("Control screen", (1.111, 0.711, 1.142), (0.11, 0.009, 0.155), blue, 0.006)
        cylinder(
            "Emergency stop", (1.113, 0.701, 1.022), 0.019, 0.019, red
        ).rotation_euler.x = math.pi / 2
        box("Infeed pedestal", (0.76, -0.48, 0.21), (0.52, 0.43, 0.40), dark, 0.016)
        box("Infeed top plate", (0.76, -0.48, 0.401), (0.52, 0.43, 0.016), steel)
        box("Machine table", (0.79, 0.56, 0.39), (0.51, 0.54, 0.033), steel)
        box("Spindle head", (0.82, 0.97, 1.19), (0.28, 0.24, 0.19), dark, 0.027)
        cylinder("Retracted spindle nose", (0.82, 0.89, 1.067), 0.047, 0.098, steel)
        for x, y in ((0.76, -0.48), (0.82, 0.48)):
            cylinder("Part receiving nest", (x, y, 0.408), 0.115, 0.013, dark)
            for dx in (-0.12, 0.12):
                for dy in (-0.12, 0.12):
                    cylinder(
                        "Fixture screw",
                        (x + dx, y + dy, 0.413),
                        0.013,
                        0.008,
                        fastener,
                        12,
                    )
    cylinder("Robot mounting plinth", (0, 0, 0.10), 0.182, 0.2, dark)
    cylinder("Robot pedestal", (0, 0, 0.221), 0.142, 0.182, white)
    cylinder("Base rotation collar", (0, 0, 0.31), 0.153, 0.042, blue)
    if not engraving:
        text(
            "PanAI  /  MACHINE TENDING",
            (0.29, 0.613, 1.409),
            0.038,
            white,
            (math.pi / 2, 0, 0),
        )

    base, upper, fore, roll, bend, tool, payload = [
        pivot(name)
        for name in (
            "J1 turret",
            "J2 shoulder",
            "J3 elbow",
            "J4 forearm roll",
            "J5 wrist bend",
            "J6 tool roll",
            "Transfer part",
        )
    ]
    attach(
        box("Cast shoulder support", (0, 0, 0), (0.29, 0.25, 0.21), white, 0.046),
        base,
        (0.06, 0, -0.06),
    )
    attach(
        box("Upper arm casting", (0, 0, 0), (0.59, 0.151, 0.174), white, 0.061),
        upper,
        (0.295, 0, 0),
    )
    attach(
        box("Forearm casting", (0, 0, 0), (0.62, 0.120, 0.126), white, 0.050),
        fore,
        (0.317, 0, 0),
    )
    for obj, r, width in ((upper, 0.118, 0.215), (fore, 0.088, 0.155)):
        attach(
            cylinder("Transverse gearbox joint", (0, 0, 0), r, width, white),
            obj,
            (0, 0, 0),
            (math.pi / 2, 0, 0),
        )
        attach(
            cylinder("Joint cover", (0, 0, 0), r * 0.82, 0.013, blue),
            obj,
            (0, -width / 2 - 0.003, 0),
            (math.pi / 2, 0, 0),
        )
        for k in range(6):
            t = k * math.tau / 6
            attach(
                cylinder("Cover screw", (0, 0, 0), 0.006, 0.006, steel, 12),
                obj,
                (r * 0.65 * math.cos(t), -width / 2 - 0.012, r * 0.65 * math.sin(t)),
                (math.pi / 2, 0, 0),
            )
    attach(
        cylinder("Roll axis sleeve", (0, 0, 0), 0.058, 0.082, blue),
        roll,
        (-0.036, 0, 0),
        (0, math.pi / 2, 0),
    )
    attach(
        box("Wrist body", (0, 0, 0), (0.104, 0.106, 0.101), white, 0.027),
        bend,
        (0.029, 0, 0),
    )
    attach(
        cylinder("Tool mounting flange", (0, 0, 0), 0.052, 0.024, steel),
        tool,
        (-0.004, 0, 0),
        (0, math.pi / 2, 0),
    )
    if multihead:
        attach(
            box("Common wrist crossbeam", (0, 0, 0), (0.05, 0.54, 0.065), dark, 0.008),
            tool,
            (0.03, 0, 0),
        )
        heads = []
        for height in (0.018, 0.043):
            attach(
                cylinder("Common ground guideway", (0, 0, 0), 0.0055, 0.54, steel),
                tool,
                (height, 0, 0.038),
                (math.pi / 2, 0, 0),
            )
        for index, letter in enumerate(trace["headLetters"]):
            rail = attach(
                box(
                    f"{letter} transverse guide",
                    (0, 0, 0),
                    (0.020, 0.025, 0.20),
                    dark,
                    0.003,
                ),
                tool,
                (0.06, 0, 0),
            )
            slide = attach(
                box(f"{letter} slide", (0, 0, 0), (0.036, 0.025, 0.032), blue, 0.004),
                tool,
                (0, 0, 0),
            )
            head = attach(pivot(f"Head {index + 1} - {letter}"), tool, (0, 0, 0))
            attach(
                box(
                    "Cross-slide saddle", (0, 0, 0), (0.043, 0.030, 0.042), dark, 0.004
                ),
                rail,
                (-0.019, 0, 0),
            )
            for dy in (-0.008, 0.008):
                attach(
                    cylinder("Transverse rod", (0, 0, 0), 0.0035, 0.207, steel),
                    rail,
                    (0.012, dy, 0),
                )
            attach(
                box("Spindle carriage", (0, 0, 0), (0.032, 0.023, 0.022), dark, 0.004),
                head,
                (-0.079, 0, 0),
            )
            for j in range(4):
                attach(
                    cylinder("Cooling fin", (0, 0, 0), 0.0135, 0.004, steel),
                    head,
                    (-0.062 - j * 0.008, 0, 0),
                    attach_axis,
                )
            attach(
                cylinder("Quill", (0, 0, 0), 0.011, 0.11, dark),
                head,
                (-0.083, 0, 0),
                attach_axis,
            )
            attach(
                cylinder("Collet", (0, 0, 0), 0.010, 0.016, steel, 12),
                head,
                (-0.025, 0, 0),
                attach_axis,
            )
            attach(
                cylinder("Cutter", (0, 0, 0), trace["cutterRadiusM"], 0.018, steel),
                head,
                (-0.009, 0, 0),
                attach_axis,
            )
            heads.append((rail, slide, head))
    elif engraving:
        attach(
            cylinder("Wrist-mounted spindle", (0, 0, 0), 0.041, 0.077, dark),
            tool,
            (0.041, 0, 0),
            attach_axis,
        )
        attach(
            cylinder("Spindle collet", (0, 0, 0), 0.023, 0.016, steel, 12),
            tool,
            (0.084, 0, 0),
            attach_axis,
        )
        radius = trace["cutterRadiusM"]
        length = 0.028 - radius if curved else 0.028
        attach(
            cylinder("Tool shank", (0, 0, 0), radius, length, steel),
            tool,
            (0.092 + length / 2, 0, 0),
            attach_axis,
        )
        if curved:
            bpy.ops.mesh.primitive_uv_sphere_add(radius=radius)
            tip = bpy.context.object
            tip.name = "Ball nose"
            tip.data.materials.append(steel)
            attach(tip, tool, (0.12 - radius, 0, 0))
    else:
        attach(
            box("Parallel gripper body", (0, 0, 0), (0.059, 0.127, 0.094), dark, 0.008),
            tool,
            (0.042, 0, 0),
        )
        fingers = [
            attach(
                box("Gripper finger", (0, 0, 0), (0.077, 0.023, 0.028), steel, 0.006),
                tool,
                (0.113, side * 0.072, 0),
            )
            for side in (-1, 1)
        ]
        attach(
            cylinder("Flange blank", (0, 0, 0), 0.078, 0.027, steel), payload, (0, 0, 0)
        )
        attach(
            cylinder("Machined hub", (0, 0, 0), 0.051, 0.017, steel),
            payload,
            (0, 0, 0.016),
        )
        for k in range(6):
            angle = k * math.tau / 6
            attach(
                cylinder("Blank bolt position", (0, 0, 0), 0.006, 0.002, fastener),
                payload,
                (0.064 * math.cos(angle), 0.064 * math.sin(angle), 0.014),
            )

    def aim(obj, point):
        obj.rotation_euler = (
            (Vector(point) - obj.location).to_track_quat("-Z", "Y").to_euler()
        )

    for name, where, target, strength, width in (
        ("Soft skylight", (1.5, -1.7, 3.2), (0.35, 0.1, 0.56), 650, 2.8),
        ("Front panel fill", (2.9, 0.25, 1.9), (0.30, 0, 0.55), 420, 2.1),
        ("Top and rim", (-0.65, 1.7, 3.0), (0.48, 0, 0.70), 760, 2.4),
    ):
        data = bpy.data.lights.new(name, "AREA")
        data.energy, data.size = strength, width
        light = bpy.data.objects.new(name, data)
        scene.collection.objects.link(light)
        light.location = where
        aim(light, target)
        if curved:
            data.energy *= 0.38
    if curved:
        # A narrow reflected strip traverses the rounded groove walls as the camera moves.
        for name, pos, power, color, length in (
            ("Low warm rake", (0.45, -0.84, 0.90), 88, (1, 0.84, 0.64), 0.95),
            ("Cool edge strip", (0.18, 0.69, 1.04), 95, (0.68, 0.83, 1), 0.85),
        ):
            strip = bpy.data.lights.new(name, "AREA")
            strip.shape, strip.size, strip.size_y = "RECTANGLE", length, 0.09
            strip.energy, strip.color = power, color
            obj = bpy.data.objects.new(name, strip)
            scene.collection.objects.link(obj)
            obj.location = pos
            aim(obj, (0.69, 0, 0.65))
    cam = bpy.data.objects.new("Cell overview", bpy.data.cameras.new("Cell overview"))
    scene.collection.objects.link(cam)
    scene.camera = cam
    cam.data.lens = 44
    for index, frame in enumerate(frames):
        if preview is not None and index != preview:
            continue
        shoulder, elbow, wrist, flange, _ = frame["jointPointsM"]
        for obj, location, quat in zip(
            (base, upper, fore, roll, bend, tool),
            (shoulder, shoulder, elbow, wrist, wrist, flange),
            frame["linkQuaternionsXyzw"],
            strict=True,
        ):
            obj.location = location
            obj.rotation_mode = "QUATERNION"
            obj.rotation_quaternion = Quaternion((quat[3], *quat[:3]))
        if engraving:
            update_stock(frame["cutsCompleted"])
            if multihead:
                for (rail, slide, head), tip in zip(
                    heads, frame["headTipsFlangeM"], strict=True
                ):
                    rail.location.y = tip[1]
                    slide.location = (0.068, tip[1], tip[2])
                    head.location = tip
            if curved and index >= len(frames) - finish_frames:
                t = (index - (len(frames) - finish_frames)) / (finish_frames - 1)
                t = t * t * (3 - 2 * t)
                cam.location = (1.29 - 0.20 * t, -0.30 + 0.43 * t, 1.02 + 0.43 * t)
                aim(cam, (0.69, 0, 0.65))
                cam.data.lens = 43 + 5 * t
            elif curved and index >= 6:
                tip = np.array(frame["jointPointsM"][-1])
                focus = 0.45 * tip + 0.55 * np.array([0.69, 0, 0.65])
                cam.location = (
                    focus[0] + 0.57,
                    focus[1] - 0.31 + 0.16 * index / len(frames),
                    focus[2] + 0.34,
                )
                aim(cam, focus)
                cam.data.lens = 43
            elif index >= len(frames) - 4:
                cam.location = (1.27, -0.13, 1.48)
                aim(cam, (0.69, 0, 0.56))
                cam.data.lens = 48
            elif multihead and index >= 10:
                # Stay above the common rail so the independently emerging letters remain visible.
                phase = (index - 10) / (len(frames) - 14)
                cam.location = (1.30, -0.14 + 0.24 * phase, 1.24)
                aim(cam, (0.69, 0, 0.595))
                cam.data.lens = 48
            else:
                cam.location = (2.48, -1.78 + 0.55 * index / (len(frames) - 1), 1.78)
                aim(cam, (0.38, 0, 0.69))
                cam.data.lens = 42 if index < 12 else 46
        else:
            q = frame["partQuaternionXyzw"]
            payload.location = frame["partCenterM"]
            payload.rotation_mode = "QUATERNION"
            payload.rotation_quaternion = Quaternion((q[3], *q[:3]))
            for side, finger in zip((-1, 1), fingers, strict=True):
                finger.location.y = side * (0.068 if frame["gripperClosed"] else 0.088)
            cam.location = (3.04, -2.43 + 0.38 * index / (len(frames) - 1), 1.91)
            aim(cam, (0.47, 0.13, 0.71))
        scene.render.filepath = str(output / f"frame-{index:03d}.png")
        bpy.ops.render.render(write_still=True)
    print(f"Rendered reference tending cell on {scene.cycles.device}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--preview", type=int)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1 :])
    render(args.trace.resolve(), args.output.resolve(), args.preview)
