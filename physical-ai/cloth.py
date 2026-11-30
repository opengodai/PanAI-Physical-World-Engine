"""Deterministic MuJoCo shell cloth with explicit material and fixture geometry."""

import json
import math
from pathlib import Path
import re
import runpy
from xml.etree import ElementTree as xml


validation = runpy.run_path(str(Path(__file__).with_name("physical_ai_world.py")))
record, scalar, unique_object = (validation[key] for key in ("record", "scalar", "unique_object"))


def integer(value, lower, upper):
    if type(value) is not int or not lower <= value <= upper:
        raise ValueError(f"Expected an integer in [{lower}, {upper}]")
    return value


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
        raise ValueError("Cloth and fixtures need stable IDs")
    return value


def vector(value, lower, upper):
    if not isinstance(value, list) or len(value) != 3:
        raise ValueError("Expected three coordinates in metres")
    return [scalar(item, lower, upper) for item in value]


def numbers(values):
    return " ".join(format(float(value), ".16g") for value in values)


def native_model(job, step):
    panel = record(job["panel"], ("widthM", "lengthM", "verticesX", "verticesY", "centerM",
                                  "arealDensityKgM2", "thicknessM", "youngPa", "poisson", "dampingSeconds",
                                  "contactRadiusM", "pinnedEdges", "friction", "selfCollision"))
    width, length = (scalar(panel[key], .01, 10) for key in ("widthM", "lengthM"))
    nx, ny = (integer(panel[key], 2, 32) for key in ("verticesX", "verticesY"))
    if nx * ny > 576:
        raise ValueError("Use a cloth mesh with at most 576 vertices")
    center = vector(panel["centerM"], -50, 50)
    density = scalar(panel["arealDensityKgM2"], .005, 30)
    thickness = scalar(panel["thicknessM"], .00001, .05)
    dx, dy = width / (nx - 1), length / (ny - 1)
    radius = scalar(panel["contactRadiusM"], .00001, .05)
    if 2 * radius >= min(dx, dy):
        raise ValueError("Cloth contact diameter must be smaller than its in-plane vertex spacing")
    friction = scalar(panel["friction"], 0, 5)
    self_contact = panel["selfCollision"]
    if type(self_contact) is not bool:
        raise ValueError("selfCollision must be boolean")
    pin_edges = panel["pinnedEdges"]
    boundary = {"x-min": range(ny), "x-max": range((nx - 1) * ny, nx * ny),
                "y-min": range(0, nx * ny, ny), "y-max": range(ny - 1, nx * ny, ny)}
    if (not isinstance(pin_edges, list) or any(not isinstance(edge, str) or edge not in boundary for edge in pin_edges)
            or len(set(pin_edges)) != len(pin_edges)):
        raise ValueError("Select each pinned cloth edge at most once")
    pins = sorted({index for edge in pin_edges for index in boundary[edge]})
    if len(pins) == nx * ny:
        raise ValueError("At least one cloth vertex must be free")
    root = xml.Element("mujoco", model="panai-cloth")
    gravity = scalar(job.get("gravityMps2", 9.80665), 0, 100)
    xml.SubElement(root, "option", timestep=numbers([step]), integrator="discrete", gravity=numbers([0, 0, -gravity]))
    world = xml.SubElement(root, "worldbody")
    if "floorZM" in job:
        floor = scalar(job["floorZM"], -50, center[2] - radius)
        xml.SubElement(world, "geom", name="floor", type="plane", size="1 1 .1", pos=numbers([0, 0, floor]),
                       friction=numbers([friction, .005, .0001]))
    boxes = job.get("fixtures", [])
    if not isinstance(boxes, list) or len(boxes) > 16:
        raise ValueError("Provide up to 16 fixed box fixtures")
    ids = {"floor"}
    for box in boxes:
        record(box, ("id", "centerM", "sizeM"))
        name = identifier(box["id"])
        if name in ids:
            raise ValueError("Fixture IDs must be unique")
        ids.add(name)
        position = vector(box["centerM"], -50, 50)
        half = [value / 2 for value in vector(box["sizeM"], .002, 25)]
        horizontal_overlap = (abs(position[0] - center[0]) <= width / 2 + half[0] + radius and
                              abs(position[1] - center[1]) <= length / 2 + half[1] + radius)
        if horizontal_overlap and position[2] - half[2] - radius <= center[2] <= position[2] + half[2] + radius:
            raise ValueError(f"Fixture {name} intersects the initial cloth")
        xml.SubElement(world, "geom", name=name, type="box", size=numbers(half), pos=numbers(position),
                       friction=numbers([friction, .005, .0001]))
    mass = width * length * density
    flex = xml.SubElement(world, "flexcomp", name="fabric", type="grid", dim="2", count=f"{nx} {ny} 1",
                          spacing=numbers([dx, dy, min(dx, dy)]), pos=numbers(center),
                          mass=numbers([mass]), radius=numbers([radius]))
    xml.SubElement(flex, "elasticity", elastic2d="both", thickness=numbers([thickness]),
                   young=numbers([scalar(panel["youngPa"], 100, 1e10)]),
                   poisson=numbers([scalar(panel["poisson"], 0, .49)]),
                   damping=numbers([scalar(panel["dampingSeconds"], 0, 10)]))
    xml.SubElement(flex, "contact", selfcollide="auto" if self_contact else "none", friction=numbers([friction, .005, .0001]))
    if pins:
        xml.SubElement(flex, "pin", id=" ".join(map(str, pins)))
    grip = None
    if "grip" in job:
        spec = record(job["grip"], ("edge", "displacementM", "rampSeconds"))
        edge = spec["edge"]
        if not isinstance(edge, str) or edge not in boundary:
            raise ValueError("Select a named moving grip edge")
        vertices = list(boundary[edge])
        if set(vertices).intersection(pins):
            raise ValueError("The moving grip edge cannot share a fixed vertex")
        displacement = vector(spec["displacementM"], -2, 2)
        ramp = scalar(spec["rampSeconds"], step, step * job["steps"])
        xml.SubElement(world, "body", name="cloth-gripper", mocap="true", pos=numbers(center))
        equality = xml.SubElement(root, "equality")
        for index in vertices:
            xml.SubElement(equality, "connect", body1=f"fabric_{index}", body2="cloth-gripper", anchor="0 0 0",
                           solref=numbers([4 * step, 1]), solimp=".99 .999 .001")
        grip = (vertices, center, displacement, ramp)
    return xml.tostring(root, encoding="unicode"), pins, mass, density, nx * ny, grip


def contacts(mujoco, model, data, np):
    by_fixture = {}
    crossed = 0
    force = np.zeros(6)
    for index in range(data.ncon):
        contact = data.contact[index]
        has_flex = contact.flex >= 0
        if has_flex.all():
            crossed += 1
            continue
        if not has_flex.any():
            continue
        fixture = int(contact.geom[0] if not has_flex[0] else contact.geom[1])
        if fixture < 0:
            raise RuntimeError("Native cloth contact did not identify its fixture")
        name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_GEOM, fixture)
        mujoco.mj_contactForce(model, data, index, force)
        group = by_fixture.setdefault(name, {"contacts": 0, "normalForceN": 0.})
        group["contacts"] += 1
        group["normalForceN"] += max(0., float(force[0]))
    return by_fixture, crossed


def run_job(_backend, _device, request):
    import mujoco
    import numpy as np

    job = record(json.loads(request.read_bytes(), object_pairs_hook=unique_object),
                 ("schemaVersion", "clothId", "panel", "stepSeconds", "steps", "sampleEvery"),
                 ("floorZM", "fixtures", "gravityMps2", "grip"))
    if type(job["schemaVersion"]) is not int or job["schemaVersion"] != 1:
        raise ValueError("Expected cloth schema version 1")
    name = identifier(job["clothId"])
    dt = scalar(job["stepSeconds"], .00001, .01)
    steps = integer(job["steps"], 1, 10000)
    sample = integer(job["sampleEvery"], 1, steps)
    xml_text, pins, mass, density, count, grip = native_model(job, dt)
    if count * steps > 1500000 or count * (1 + math.ceil(steps / sample)) > 250000:
        raise ValueError("Cloth run exceeds the vertex-step or saved vertex limit")
    Path("cloth-model.xml").write_text(xml_text, encoding="utf-8")
    model = mujoco.MjModel.from_xml_string(xml_text)
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    rest = data.flexvert_xpos.copy()
    edges, triangles = model.flex_edge.copy(), model.flex_elem.reshape(-1, 3).copy()
    if model.nflex != 1 or model.nflexvert != count or len(triangles) == 0:
        raise RuntimeError("MuJoCo did not compile the intended cloth mesh")
    rest_lengths = np.linalg.norm(rest[edges[:, 1]] - rest[edges[:, 0]], axis=1)
    if np.any(rest_lengths <= 0):
        raise RuntimeError("Native cloth mesh includes a zero-length edge")
    Path("cloth-rest-mesh.json").write_text(json.dumps({"schema": "panai.cloth-mesh.v1", "clothId": name,
        "verticesM": rest.tolist(), "triangles": triangles.tolist(), "edges": edges.tolist(), "pinnedVertexIds": pins},
        separators=(",", ":"), allow_nan=False), encoding="utf-8")
    clocks = list(range(0, steps, sample)) + [steps]
    previous = fixture_frames = self_frames = 0
    minimum_z, peak_sag, peak_strain, anchor_drift, peak_normal = float(rest[:, 2].min()), 0., 0., 0., 0.
    first_contact = None
    peak_grip_force = peak_tracking_error = 0.
    if grip is not None:
        grip_vertices, grip_origin, displacement, ramp = grip
        grip_origin, displacement = np.asarray(grip_origin), np.asarray(displacement)
        if model.nmocap != 1 or model.neq != len(grip_vertices):
            raise RuntimeError("MuJoCo did not compile the intended moving cloth fixture")
        equality_type = int(mujoco.mjtConstraint.mjCNSTR_EQUALITY)
    with Path("cloth-state.jsonl").open("x", encoding="utf-8") as stream:
        for index in clocks:
            if index:
                if grip is None:
                    mujoco.mj_step(model, data, nstep=index - previous)
                else:
                    for tick in range(previous + 1, index + 1):
                        data.mocap_pos[0] = grip_origin + min(1., tick * dt / ramp) * displacement
                        mujoco.mj_step(model, data)
                mujoco.mj_forward(model, data)
            current = data.flexvert_xpos
            if not np.isfinite(current).all() or not math.isclose(data.time, index * dt, rel_tol=1e-9, abs_tol=1e-12):
                raise RuntimeError("Native cloth simulation reset or produced invalid vertex state")
            previous = index
            length = np.linalg.norm(current[edges[:, 1]] - current[edges[:, 0]], axis=1)
            strain = length / rest_lengths - 1
            sag = float(np.max(rest[:, 2] - current[:, 2]))
            fixed = float(np.linalg.norm(current[pins] - rest[pins], axis=1).max()) if pins else 0.
            fixture, self_contacts = contacts(mujoco, model, data, np)
            if fixture and first_contact is None:
                first_contact = index * dt
            fixture_frames += bool(fixture)
            self_frames += self_contacts > 0
            minimum_z = min(minimum_z, float(current[:, 2].min()))
            peak_sag, peak_strain, anchor_drift = max(peak_sag, sag), max(peak_strain, float(strain.max())), max(anchor_drift, fixed)
            peak_normal = max(peak_normal, math.fsum(row["normalForceN"] for row in fixture.values()))
            frame = {"timeSeconds": index * dt, "verticesM": current.tolist(), "sagM": sag, "fixtureContacts": fixture,
                     "selfContacts": self_contacts, "maximumTensileEdgeStrain": max(0., float(strain.max()))}
            if grip is not None:
                forces = data.efc_force[data.efc_type == equality_type]
                if len(forces) != 3 * len(grip_vertices):
                    raise RuntimeError("MuJoCo did not return all moving-grip constraint force components")
                reaction = float(np.linalg.norm(forces.reshape(-1, 3).sum(axis=0)))
                commanded = data.mocap_pos[0] - grip_origin
                actual = current[grip_vertices] - rest[grip_vertices]
                error = float(np.linalg.norm(actual - commanded, axis=1).max())
                peak_grip_force, peak_tracking_error = max(peak_grip_force, reaction), max(peak_tracking_error, error)
                frame["grip"] = {"commandedDisplacementM": commanded.tolist(), "meanActualDisplacementM": actual.mean(axis=0).tolist(),
                                 "trackingErrorM": error, "reactionN": reaction}
            stream.write(json.dumps(frame, separators=(",", ":"), allow_nan=False) + "\n")
    with Path("cloth-final.obj").open("x", encoding="utf-8") as stream:
        for vertex in current:
            stream.write("v " + numbers(vertex) + "\n")
        for face in triangles:
            stream.write("f " + " ".join(str(int(i) + 1) for i in face) + "\n")
    summary = {"schema": "panai.cloth-result.v1", "clothId": name, "solverVersion": mujoco.__version__,
               "massKg": mass, "arealDensityKgM2": density, "vertices": count, "triangles": len(triangles),
               "sampleCount": len(clocks), "stopSeconds": steps * dt, "minimumSampledZM": minimum_z,
               "maximumSampledSagM": peak_sag, "maximumSampledTensileEdgeStrain": peak_strain,
               "maximumSampledPinDriftM": anchor_drift, "firstSampledFixtureContactSeconds": first_contact,
               "fixtureContactFrames": fixture_frames, "selfContactFrames": self_frames,
               "peakSampledFixtureNormalForceN": peak_normal}
    if grip is not None:
        summary.update(peakSampledGripReactionN=peak_grip_force, maximumSampledGripTrackingErrorM=peak_tracking_error,
                       gripVertexIds=grip_vertices)
    filename = "cloth-summary.json"
    Path(filename).write_text(json.dumps(summary, allow_nan=False, separators=(",", ":")), encoding="utf-8")
    return {**summary, "files": [request.name, "cloth-model.xml", "cloth-rest-mesh.json",
                                "cloth-state.jsonl", "cloth-final.obj", filename]}
