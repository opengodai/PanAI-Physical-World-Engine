"""Displacement-controlled indentation of an anchored elastic sample in MuJoCo."""

import csv
import json
import math
from pathlib import Path
import re
import runpy


PIN_TOLERANCE_M = 1e-10


def integer(value, lower, upper):
    if type(value) is not int or not lower <= value <= upper:
        raise ValueError(f"Expected an integer in [{lower}, {upper}]")
    return value


def mjcf_numbers(values):
    return " ".join(format(value, ".16g") for value in values)


def configuration(job, record, scalar, vector):
    sample = record(job["sample"], ("sizeM", "grid", "youngPa", "poisson", "densityKgM3",
                                   "dampingSeconds", "contactRadiusM"), ("baseCenterM",))
    size = vector(sample["sizeM"], .003, .5)
    base = vector(sample.get("baseCenterM", [0, 0, 0]), -100., 100.)
    if not isinstance(sample["grid"], list) or len(sample["grid"]) != 3:
        raise ValueError("Provide three grid node counts")
    grid = tuple(integer(value, 3, 10) for value in sample["grid"])
    vertices = math.prod(grid)
    if vertices > 300:
        raise ValueError("The sample mesh is limited to 300 nodes")
    spacing = [length / (count - 1) for length, count in zip(size, grid, strict=True)]
    radius = scalar(sample["contactRadiusM"], .000001, min(spacing) / 5)
    density = scalar(sample["densityKgM3"], 10., 20000.)
    young = scalar(sample["youngPa"], 10., 1e7)
    poisson = scalar(sample["poisson"], 0., .49)
    damping = scalar(sample["dampingSeconds"], 0., .3)
    tool = record(job["indenter"], ("shape", "radiusM", "initialClearanceM", "friction"), ("heightM", "offsetXYM"))
    shape = tool["shape"]
    if shape not in ("sphere", "cylinder") or (shape == "cylinder") != ("heightM" in tool):
        raise ValueError("Use a sphere or a flat-ended cylinder with a height")
    tip_radius = scalar(tool["radiusM"], .00025, min(size[:2]) / 2)
    offset = tool.get("offsetXYM", [0, 0])
    if not isinstance(offset, list) or len(offset) != 2:
        raise ValueError("Indenter offset must contain two horizontal coordinates")
    x, y = (scalar(value, -length / 2, length / 2) for value, length in zip(offset, size[:2], strict=True))
    half_height = scalar(tool["heightM"], .001, .5) / 2 if shape == "cylinder" else tip_radius
    geom_size = mjcf_numbers((tip_radius, half_height)) if shape == "cylinder" else mjcf_numbers((tip_radius,))
    center = base[0] + x, base[1] + y, base[2] + size[2] + half_height
    origin = base[0], base[1], base[2] + size[2] / 2
    clearance = scalar(tool["initialClearanceM"], radius + .000001, size[2])
    friction = scalar(tool["friction"], 0., 2.)
    step = scalar(job["stepSeconds"], .00002, .002)
    raw = job["segments"]
    if not isinstance(raw, list) or not 1 <= len(raw) <= 32:
        raise ValueError("Provide 1 to 32 displacement segments")
    indices, depths = [0], [-clearance]
    for segment in raw:
        record(segment, ("steps", "indentationM"))
        indices.append(indices[-1] + integer(segment["steps"], 1, 10000))
        depths.append(scalar(segment["indentationM"], -size[2], size[2] / 3))
    stride = integer(job["sampleEverySteps"], 1, indices[-1])
    if indices[-1] > 10000 or vertices * indices[-1] > 1_500_000:
        raise ValueError("Indentation exceeds the node-step limit")
    captures = sorted(set(range(0, indices[-1] + 1, stride)).union(indices))
    if vertices * len(captures) > 200000:
        raise ValueError("Indentation exceeds the recorded field limit")
    scene = f"""
<mujoco model="soft-indentation">
  <option timestep="{step}" integrator="discrete" gravity="0 0 0"/>
  <worldbody>
    <body name="indenter" mocap="true" pos="{mjcf_numbers((center[0], center[1], center[2] + clearance))}">
      <geom name="tip" type="{shape}" size="{geom_size}" friction="{friction} 0 0"/>
    </body>
    <flexcomp name="sample" type="grid" dim="3" count="{mjcf_numbers(grid)}" spacing="{mjcf_numbers(spacing)}"
              pos="{mjcf_numbers(origin)}" radius="{radius}" mass="{density * math.prod(size)}">
      <elasticity young="{young}" poisson="{poisson}" damping="{damping}"/>
      <contact selfcollide="none" friction="{friction} 0 0"/>
      <pin gridrange="0 0 0 {grid[0]-1} {grid[1]-1} 0"/>
    </flexcomp>
  </worldbody>
</mujoco>
"""
    return scene, center, indices, depths, captures, grid


def tip_contacts(model, data, tip, buffer, mujoco, np):
    total, active = np.zeros(3), []
    for index in range(data.ncon):
        contact = data.contact[index]
        if tip not in contact.geom:
            continue
        mujoco.mj_contactForce(model, data, index, buffer)
        if buffer[0] <= 0:
            continue
        sign = 1 if contact.geom[1] == tip else -1
        force = sign * (contact.frame.reshape(3, 3).T @ buffer[:3])
        total += force
        active.append({"pointM": contact.pos.tolist(), "reactionN": force.tolist(), "normalForceN": float(buffer[0])})
    return total, active


def edge_matrices(points, cells):
    vertices = points[cells]
    return vertices[:, 1:] - vertices[:, :1]


def sample_fields(model, data, center, indices, depths, captures, grid, mujoco, np):
    initial = data.flexvert_xpos.copy()
    cells = model.flex_elem.reshape(-1, 4)
    original_determinants = np.linalg.det(edge_matrices(initial, cells))
    pinned = model.flex_vertbodyid == 0
    expected_base = np.isclose(initial[:, 2], initial[:, 2].min(), atol=1e-12, rtol=0.)
    if (model.nflexvert != math.prod(grid) or not np.array_equal(pinned, expected_base) or
            int(pinned.sum()) != grid[0] * grid[1] or np.any(abs(original_determinants) < 1e-14) or
            not np.any(model.flex_stiffness)):
        raise RuntimeError("Invalid native tetrahedral mesh, material stiffness or anchored base")
    mesh = {"positionsM": initial.tolist(), "tetrahedra": cells.tolist(),
            "surfaceTriangles": model.flex_shell.reshape(-1, 3).tolist(), "fixedNodes": np.flatnonzero(pinned).tolist()}
    tip = model.geom("tip").id
    force = np.empty(6)
    selected = set(captures)
    curve, current_work, minimum_volume = [], 0., 1.
    with Path("indentation-field.jsonl").open("x", encoding="utf-8") as stream:
        for step in range(indices[-1] + 1):
            depth = float(np.interp(step, indices, depths))
            data.mocap_pos[0, 2] = center[2] - depth
            mujoco.mj_forward(model, data)
            volume_ratios = np.linalg.det(edge_matrices(data.flexvert_xpos, cells)) / original_determinants
            current_volume = float(volume_ratios.min())
            if not np.isfinite(volume_ratios).all() or current_volume <= 0:
                raise RuntimeError("An indentation tetrahedron inverted during native integration")
            minimum_volume = min(minimum_volume, current_volume)
            if step in selected:
                displacement = data.flexvert_xpos - initial
                reaction, contacts = tip_contacts(model, data, tip, force, mujoco, np)
                if step == 0 and contacts:
                    raise ValueError("The configured indenter must start without active contact")
                if curve:
                    previous = curve[-1]
                    current_work += .5 * (previous["verticalReactionN"] + reaction[2]) * (depth - previous["indentationM"])
                row = {"timeSeconds": step * model.opt.timestep, "indentationM": depth,
                       "verticalReactionN": float(reaction[2]), "lateralReactionN": float(np.linalg.norm(reaction[:2])),
                       "contactCount": len(contacts), "maximumDisplacementM": float(np.linalg.norm(displacement, axis=1).max()),
                       "fixedNodeDriftM": float(np.linalg.norm(displacement[pinned], axis=1).max()),
                       "minimumVolumeRatio": current_volume, "sampledIndenterWorkJ": float(current_work)}
                if row["fixedNodeDriftM"] > PIN_TOLERANCE_M:
                    raise RuntimeError("The fixed sample base moved in the native simulation")
                curve.append(row)
                field = {"timeSeconds": row["timeSeconds"], "indenterCenterM": data.mocap_pos[0].tolist(),
                         "displacementM": displacement.tolist(), "volumeRatio": volume_ratios.tolist(), "contacts": contacts}
                stream.write(json.dumps(field, allow_nan=False, separators=(",", ":")) + "\n")
            if step < indices[-1]:
                mujoco.mj_step(model, data)
                if (not np.isfinite(data.qpos).all() or not np.isfinite(data.qvel).all() or
                        not math.isclose(data.time, (step + 1) * model.opt.timestep, abs_tol=1e-12, rel_tol=1e-8)):
                    raise RuntimeError("Native indentation solver reset or produced a nonfinite state")
    return mesh, curve, minimum_volume


def write_json(name, record):
    Path(name).write_text(json.dumps(record, allow_nan=False, separators=(",", ":")) + "\n", encoding="utf-8")


def run_job(_backend, _device, request):
    import mujoco
    import numpy as np

    world = runpy.run_path(str(Path(__file__).with_name("physical_ai_world.py")))
    interface = runpy.run_path(str(Path(__file__).with_name("panai_interface_contract.py")))
    record, scalar, vector, unique = (world[key] for key in ("record", "scalar", "vector", "unique_object"))
    job = record(json.loads(request.read_bytes(), object_pairs_hook=unique),
                 ("schemaVersion", "sampleId", "sample", "indenter", "stepSeconds", "sampleEverySteps", "segments"),
                 ("interfaceContract",))
    if (type(job["schemaVersion"]) is not int or job["schemaVersion"] != 1 or
            not isinstance(job["sampleId"], str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", job["sampleId"])):
        raise ValueError("Expected version 1 and a stable elastic sample ID")
    scene, center, indices, depths, captures, grid = configuration(job, record, scalar, vector)
    exchange = interface["exchange"]
    contract = interface["contract"](
        "monolithic", job["stepSeconds"],
        [exchange("rigid-indenter", "elastic-sample", "position", "m", "world", "tool-center"),
         exchange("elastic-sample", "rigid-indenter", "force", "N", "world", "tool-contact")],
        {"fixedNodeDriftToleranceM": PIN_TOLERANCE_M, "minimumVolumeRatioExclusive": 0.}, "none")
    contract_path = Path("interface-contract.json")
    contract_sha = interface["publish"](contract_path, contract, job.get("interfaceContract"))
    model = mujoco.MjModel.from_xml_string(scene)
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    mesh, rows, minimum_volume = sample_fields(model, data, center, indices, depths, captures, grid, mujoco, np)
    base = {"sampleId": job["sampleId"], "mujocoVersion": mujoco.__version__}
    report = {"schema": "panai.soft-indentation-result.v1", **base, "vertices": model.nflexvert,
              "tetrahedra": model.nflexelem, "sampleCount": len(rows), "stopSeconds": rows[-1]["timeSeconds"],
              "peakVerticalReactionN": max(row["verticalReactionN"] for row in rows),
              "peakIndentationM": max(row["indentationM"] for row in rows),
              "minimumVolumeRatio": minimum_volume,
              "finalResidualDisplacementM": rows[-1]["maximumDisplacementM"],
              "finalContactCount": rows[-1]["contactCount"], "sampledIndenterWorkJ": rows[-1]["sampledIndenterWorkJ"],
              "interfaceContractSha256": contract_sha}
    write_json("indentation-mesh.json", {"schema": "panai.soft-indentation-mesh.v1", **base, **mesh})
    write_json("indentation-curve.json", {"schema": "panai.soft-indentation-curve.v1", **base, "samples": rows})
    write_json("indentation-summary.json", report)
    Path("indentation-model.xml").write_text(scene.strip() + "\n", encoding="utf-8")
    with Path("indentation-curve.csv").open("x", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    return {**report, "files": [request.name, "indentation-model.xml", "indentation-mesh.json",
                                 "indentation-field.jsonl", "indentation-curve.csv", "indentation-curve.json",
                                 "indentation-summary.json", contract_path.name]}
