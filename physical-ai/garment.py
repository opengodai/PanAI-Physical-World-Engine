"""Multi-panel MuJoCo garment with matched mesh boundaries and native seam constraints."""

import json
import math
from pathlib import Path
import runpy
from xml.etree import ElementTree as xml


cloth = runpy.run_path(str(Path(__file__).with_name("physical_ai_cloth.py")))
record, scalar, unique_object, integer, identifier, vector, numbers, contacts = (
    cloth[key] for key in ("record", "scalar", "unique_object", "integer", "identifier", "vector", "numbers", "contacts"))


def panel_mesh(panel, np):
    record(panel, ("id", "verticesM", "triangles", "pinnedVertexIds", "material"))
    points, raw_triangles = panel["verticesM"], panel["triangles"]
    if (not isinstance(points, list) or not 3 <= len(points) <= 384 or not isinstance(raw_triangles, list)
            or not 1 <= len(raw_triangles) <= 768):
        raise ValueError("Provide bounded triangular garment pieces")
    vertices = np.asarray([vector(point, -10, 10) for point in points], dtype=float)
    triangles = []
    faces, edges = set(), {}
    adjacency = [set() for _ in points]
    for row in raw_triangles:
        if not isinstance(row, list) or len(row) != 3:
            raise ValueError("Garment mesh faces must be triangles")
        triangle = tuple(integer(index, 0, len(points) - 1) for index in row)
        face = frozenset(triangle)
        if len(face) != 3 or face in faces:
            raise ValueError("Each garment triangle needs three distinct vertices and must be unique")
        faces.add(face)
        for a, b in zip(triangle, (*triangle[1:], triangle[0]), strict=True):
            key = tuple(sorted((a, b)))
            uses = edges.setdefault(key, [])
            if len(uses) == 2 or (a, b) in uses:
                raise ValueError("Garment triangles require a consistently oriented manifold mesh")
            uses.append((a, b))
            adjacency[a].add(b)
            adjacency[b].add(a)
        triangles.append(triangle)
    seen = {0}
    pending = [0]
    while pending:
        neighbours = adjacency[pending.pop()] - seen
        seen.update(neighbours)
        pending.extend(neighbours)
    if len(seen) != len(points):
        raise ValueError("Each garment piece must be a connected mesh")
    tri = np.asarray(triangles, dtype=int)
    corners = vertices[tri]
    areas = .5 * np.linalg.norm(np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]), axis=1)
    if np.any(areas <= 1e-10):
        raise ValueError("Garment mesh includes a degenerate triangle")
    pins = panel["pinnedVertexIds"]
    if not isinstance(pins, list):
        raise ValueError("Provide explicit pinned vertex IDs")
    indices = {integer(index, 0, len(points) - 1) for index in pins}
    if len(indices) != len(pins) or len(indices) == len(points):
        raise ValueError("Pinned garment vertices must be distinct and leave a free vertex")
    return vertices, tri, indices, {key for key, uses in edges.items() if len(uses) == 1}, float(areas.sum())


def add_fixtures(world, fixtures, friction, np):
    if not isinstance(fixtures, list) or len(fixtures) > 32:
        raise ValueError("Garment contact supports up to 32 rigid fixture parts")
    names = {"floor"}
    for part in fixtures:
        record(part, ("id", "shape"), ("centerM", "halfSizeM", "quaternionWxyz", "fromM", "toM", "radiusM"))
        name = identifier(part["id"])
        if name in names:
            raise ValueError("Garment fixture IDs must be unique and may not use floor")
        names.add(name)
        shape = part["shape"]
        options = {"name": name, "type": shape, "friction": numbers([friction, .005, .0001])}
        if shape == "capsule":
            record(part, ("id", "shape", "fromM", "toM", "radiusM"))
            a, b = (vector(part[key], -10, 10) for key in ("fromM", "toM"))
            if math.dist(a, b) < .001:
                raise ValueError("Capsule fixtures need distinct endpoints")
            options.update(fromto=numbers(a + b), size=numbers([scalar(part["radiusM"], .001, 5)]))
        elif shape in ("ellipsoid", "box"):
            record(part, ("id", "shape", "centerM", "halfSizeM"), ("quaternionWxyz",))
            options.update(pos=numbers(vector(part["centerM"], -10, 10)),
                           size=numbers(vector(part["halfSizeM"], .001, 5)))
            if "quaternionWxyz" in part:
                raw = part["quaternionWxyz"]
                if not isinstance(raw, list) or len(raw) != 4:
                    raise ValueError("Provide a WXYZ unit quaternion for the garment fixture")
                q = [scalar(value, -1, 1) for value in raw]
                if not np.isclose(np.linalg.norm(q), 1., rtol=0, atol=1e-6):
                    raise ValueError("Garment fixture orientation must be a unit quaternion")
                options["quat"] = numbers(q)
        else:
            raise ValueError("Garment fixtures support capsule, ellipsoid and box")
        xml.SubElement(world, "geom", **options)


def build_spec(job, step, mujoco, np):
    root = xml.Element("mujoco", model="panai-garment")
    xml.SubElement(root, "option", integrator="discrete", timestep=numbers([step]), gravity="0 0 -9.80665")
    world = xml.SubElement(root, "worldbody")
    friction = scalar(job["friction"], 0, 5)
    allow_inter = job["interPanelContact"]
    if type(allow_inter) is not bool:
        raise ValueError("interPanelContact must be boolean")
    panels = job["panels"]
    if not isinstance(panels, list) or not 1 <= len(panels) <= 8:
        raise ValueError("Provide 1 to 8 garment pieces")
    meshes, offset = {}, 0
    for index, panel in enumerate(panels):
        vertices, triangles, pins, boundary, area = panel_mesh(panel, np)
        name = identifier(panel["id"])
        if name in meshes:
            raise ValueError("Garment piece IDs must be unique")
        material = record(panel["material"], ("arealDensityKgM2", "youngPa", "poisson", "thicknessM",
                                              "dampingSeconds", "contactRadiusM", "selfCollision"))
        density = scalar(material["arealDensityKgM2"], .005, 30)
        radius = scalar(material["contactRadiusM"], 1e-5, .03)
        if type(material["selfCollision"]) is not bool:
            raise ValueError("selfCollision must be boolean")
        native = f"piece{index}"
        flex = xml.SubElement(world, "flexcomp", name=native, type="direct", dim="2",
                              point=numbers(vertices.ravel()), element=" ".join(map(str, triangles.ravel())),
                              mass=numbers([area * density]), radius=numbers([radius]))
        xml.SubElement(flex, "elasticity", elastic2d="both",
                       young=numbers([scalar(material["youngPa"], 100, 1e10)]),
                       poisson=numbers([scalar(material["poisson"], 0, .49)]),
                       thickness=numbers([scalar(material["thicknessM"], 1e-5, .05)]),
                       damping=numbers([scalar(material["dampingSeconds"], 0, 10)]))
        xml.SubElement(flex, "contact", contype="2", conaffinity="3" if allow_inter else "1",
                       selfcollide="auto" if material["selfCollision"] else "none",
                       friction=numbers([friction, .005, .0001]))
        if pins:
            xml.SubElement(flex, "pin", id=" ".join(map(str, sorted(pins))))
        meshes[name] = {"native": native, "vertices": vertices, "triangles": triangles, "pins": pins,
                        "boundary": boundary, "area": area, "mass": area * density, "offset": offset, "radius": radius}
        offset += len(vertices)
    if offset > 576:
        raise ValueError("Garment previews support at most 576 vertices across all panels")
    add_fixtures(world, job.get("fixtures", []), friction, np)
    if "floorZM" in job:
        minimum = min(float(mesh["vertices"][:, 2].min()) - mesh["radius"] for mesh in meshes.values())
        floor = scalar(job["floorZM"], -15, minimum)
        xml.SubElement(world, "geom", name="floor", type="plane", size="1 1 .1", pos=numbers([0, 0, floor]),
                       friction=numbers([friction, .005, .0001]))
    return mujoco.MjSpec.from_string(xml.tostring(root, encoding="unicode")), meshes, offset


def build_seams(job, spec, meshes, step, mujoco, np):
    seams = job["seams"]
    if not isinstance(seams, list) or len(seams) > 24:
        raise ValueError("Provide up to 24 seam boundaries")
    output, reactions, claimed, pairs = {}, {}, set(), {}
    for seam in seams:
        record(seam, ("id", "panelA", "verticesA", "panelB", "verticesB", "maximumInitialGapM"))
        name = identifier(seam["id"])
        a, b = identifier(seam["panelA"]), identifier(seam["panelB"])
        if name in output or a not in meshes or b not in meshes:
            raise ValueError("Every seam needs a unique ID and two existing boundaries")
        chains = [seam["verticesA"], seam["verticesB"]]
        if (any(not isinstance(chain, list) for chain in chains) or
                not 2 <= len(chains[0]) == len(chains[1]) <= 192):
            raise ValueError("Seams need corresponding ordered boundary vertices")
        first, second = meshes[a], meshes[b]
        for panel_name, mesh, chain in zip((a, b), (first, second), chains, strict=True):
            chain[:] = [integer(value, 0, len(mesh["vertices"]) - 1) for value in chain]
            if len(set(chain)) != len(chain):
                raise ValueError("A seam may not repeat a vertex in either boundary chain")
            for start, end in zip(chain, chain[1:]):
                edge = tuple(sorted((start, end)))
                if edge not in mesh["boundary"] or (panel_name, edge) in claimed:
                    raise ValueError("Seam segments must use unused consecutive mesh boundary edges")
                claimed.add((panel_name, edge))
        limit = scalar(seam["maximumInitialGapM"], 0, .5)
        absolute, indices = [], []
        for i, j in zip(*chains, strict=True):
            if (a, i) == (b, j):  # A dart can terminate at an existing shared corner.
                continue
            if i in first["pins"] and j in second["pins"]:
                raise ValueError("Seam pairs need a movable endpoint")
            if float(np.linalg.norm(first["vertices"][i] - second["vertices"][j])) > limit + 1e-12:
                raise ValueError("A seam pair exceeds its allowed initial placement gap")
            pair = tuple(sorted(((a, i), (b, j))))
            absolute.append((first["offset"] + i, second["offset"] + j))
            if pair in pairs:  # Adjacent source stitches can share a corner pair.
                indices.append(pairs[pair])
                continue
            equality = len(pairs)
            pairs[pair] = equality
            indices.append(equality)
            sites = []
            for slot, mesh, index in ((0, first, i), (1, second, j)):
                label = f"stitch-{equality}-{slot}"
                pinned = index in mesh["pins"]
                body = spec.worldbody if pinned else spec.body(f"{mesh['native']}_{index}")
                body.add_site(name=label, pos=mesh["vertices"][index].tolist() if pinned else [0, 0, 0], size=[.001])
                sites.append(label)
            spec.add_equality(name=f"stitch-{equality}", type=mujoco.mjtEq.mjEQ_CONNECT,
                              objtype=mujoco.mjtObj.mjOBJ_SITE, name1=sites[0], name2=sites[1],
                              solref=[8 * step, 1])
        if not absolute:
            raise ValueError("Every seam needs at least one pair of distinct vertices")
        output[name] = absolute
        reactions[name] = indices
    return output, reactions, len(pairs)


def strain_reference(faces, vertices, np):
    points = vertices[faces]
    a, b = points[:, 1] - points[:, 0], points[:, 2] - points[:, 0]
    length = np.linalg.norm(a, axis=1)
    projection = np.sum(a * b, axis=1) / length
    height = np.linalg.norm(np.cross(a, b), axis=1) / length
    # Inverse of the reference edges in their orthonormal tangent basis.
    return np.stack((1 / length, -projection / (length * height),
                     np.zeros_like(length), 1 / height), axis=1).reshape(-1, 2, 2)


def face_strain(points, inverse, np):
    edges = np.stack((points[:, 1] - points[:, 0], points[:, 2] - points[:, 0]), axis=-1)
    stretch = np.linalg.svd(edges @ inverse, compute_uv=False)
    principal = (stretch ** 2 - 1.) / 2.
    values = np.column_stack((principal, stretch[:, 0] * stretch[:, 1]))
    if not np.isfinite(values).all():
        raise RuntimeError("Garment strain calculation produced nonfinite values")
    return values


def boundary_annotations(mapping, seams):
    annotations = {}

    def add(panel, nodes, field, value):
        for a, b in zip(nodes, nodes[1:]):
            edge = tuple(sorted((a, b)))
            row = annotations.setdefault(panel, {}).setdefault(edge, {})
            row.setdefault(field, []).append(value)

    if mapping is not None:
        for panel, boundaries in mapping["panelBoundaryVertices"].items():
            for edge_id, nodes in enumerate(boundaries):
                add(panel, nodes, "sourceEdgeIds", edge_id)
    for seam in seams:
        for side in ("A", "B"):
            add(seam["panel" + side], seam["vertices" + side], "seamIds", seam["id"])
    return annotations


def strain_extreme(face_id, value, current, mesh, annotations, time):
    face = mesh["triangles"][face_id].tolist()
    edges = [tuple(sorted((a, b))) for a, b in zip(face, [*face[1:], face[0]], strict=True)]
    return {"triangleIndex": face_id, "vertexIds": face, "timeSeconds": time, "value": float(value),
            "referenceCentroidM": mesh["vertices"][face].mean(axis=0).tolist(),
            "deformedCentroidM": current[face_id].mean(axis=0).tolist(),
            "sourceEdgeIds": sorted({item for edge in edges for item in annotations.get(edge, {}).get("sourceEdgeIds", [])}),
            "seamIds": sorted({item for edge in edges for item in annotations.get(edge, {}).get("seamIds", [])})}


def seam_location(indices, index, positions, time):
    pair = indices[index]
    return {"globalVertexIds": pair.tolist(), "midpointM": positions[pair].mean(axis=0).tolist(), "timeSeconds": time}


def design_evidence(job, rest, solver_version, sha):
    panels = rest["panels"]
    conditions = {key: job[key] for key in ("stepSeconds", "steps", "sampleEvery", "interPanelContact", "friction")}
    conditions.update({"solverVersion": solver_version, "floorZM": job.get("floorZM"),
                       "fixtures": sorted(job.get("fixtures", []), key=lambda item: item["id"]),
                       "pins": {key: sorted(panel["verticesM"][index] for index in panel["pinnedVertexIds"])
                                for key, panel in panels.items() if panel["pinnedVertexIds"]},
                       "selfCollisionPanels": sorted(panel["id"] for panel in job["panels"]
                                                     if panel["material"]["selfCollision"])})
    if "importedPattern" in rest:
        import shapely

        conditions.update({"meshSpacingM": rest["importedPattern"]["meshSpacingM"],
                           "mesher": [shapely.__version__, shapely.geos_version_string]})
    patterns = {key: sha([panel["verticesM"], panel["triangles"]]) for key, panel in panels.items()}
    materials = {panel["id"]: {key: value for key, value in panel["material"].items() if key != "selfCollision"}
                 for panel in job["panels"]}
    stitch_geometry = {}
    for seam in job["seams"]:
        sides = []
        for side in ("A", "B"):
            panel = seam["panel" + side]
            sides.append([panel, [panels[panel]["verticesM"][i] for i in seam["vertices" + side]]])
        stitch_geometry[seam["id"]] = sha(sides)
    return {"conditionsSha256": sha(conditions), "patterns": patterns, "materials": materials,
            "seams": stitch_geometry}


def run_job(_backend, _device, request):
    import mujoco
    import numpy as np

    job = json.loads(request.read_bytes(), object_pairs_hook=unique_object)
    common = ("schemaVersion", "garmentId", "stepSeconds", "steps", "sampleEvery", "interPanelContact", "friction")
    imports_pattern = isinstance(job, dict) and "garmentCode" in job
    record(job, (*common, "garmentCode") if imports_pattern else (*common, "panels", "seams"), ("floorZM", "fixtures"))
    if type(job["schemaVersion"]) is not int or job["schemaVersion"] != 1:
        raise ValueError("Expected garment schema version 1")
    name = identifier(job["garmentId"])
    step = scalar(job["stepSeconds"], .00001, .01)
    steps = integer(job["steps"], 1, 10000)
    stride = integer(job["sampleEvery"], 1, steps)
    mapping = None
    if imports_pattern:
        convert = runpy.run_path(str(Path(__file__).with_name("physical_ai_garment_pattern.py")))["convert"]
        job["panels"], job["seams"], mapping = convert(job["garmentCode"], np, record, scalar, integer, identifier)
    spec, meshes, count = build_spec(job, step, mujoco, np)
    if count * steps > 1500000 or count * (1 + math.ceil(steps / stride)) > 250000:
        raise ValueError("Garment run exceeds the vertex-step or saved vertex limit")
    seams, reactions, joints = build_seams(job, spec, meshes, step, mujoco, np)
    model = spec.compile()
    Path("garment-model.xml").write_text(spec.to_xml(), encoding="utf-8")
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    initial = data.flexvert_xpos.copy()
    expected = np.concatenate([mesh["vertices"] for mesh in meshes.values()])
    if model.nflexvert != count or model.neq != joints or not np.allclose(initial, expected, rtol=0., atol=1e-12):
        raise RuntimeError("Native garment mesh or seam placement does not match its declared topology")
    strain_frames = {key: strain_reference(mesh["triangles"], mesh["vertices"], np)
                     for key, mesh in meshes.items()}
    strain_summary = {key: {} for key in meshes}
    annotations = boundary_annotations(mapping, job["seams"])
    rest = {"schema": "panai.garment-mesh.v1", "garmentId": name,
            "panels": {key: {"offset": mesh["offset"], "verticesM": mesh["vertices"].tolist(),
                "triangles": mesh["triangles"].tolist(), "pinnedVertexIds": sorted(mesh["pins"]),
                "areaM2": mesh["area"], "massKg": mesh["mass"]} for key, mesh in meshes.items()},
            "seams": seams}
    if mapping is not None:
        rest["importedPattern"] = mapping
    if "fixtures" in job:
        rest["fixtures"] = job["fixtures"]
    sha = runpy.run_path(str(Path(__file__).with_name("physical_ai_garment_revision.py")))["canonical_sha"]
    design = design_evidence(job, rest, mujoco.__version__, sha)
    Path("garment-rest-mesh.json").write_text(json.dumps(rest, allow_nan=False, separators=(",", ":")), encoding="utf-8")
    pair_indices = {key: np.asarray(pairs) for key, pairs in seams.items()}
    summary_seams = {key: {"pairs": len(pairs), "initialGapM": 0., "finalGapM": 0.,
                           "peakSampledReactionN": 0.} for key, pairs in seams.items()}
    for seam in job["seams"]:
        key = seam["id"]
        summary_seams[key]["boundaries"] = (mapping["stitches"][key] if mapping is not None else
                                            {side: seam[side] for side in ("panelA", "panelB")})
    clocks = list(range(0, steps, stride)) + [steps]
    previous = fixture_frames = inter_frames = 0
    fixture_summary = {part["id"]: {"contactFrames": 0, "peakSampledNormalForceN": 0.}
                       for part in job.get("fixtures", [])}
    if "floorZM" in job:
        fixture_summary["floor"] = {"contactFrames": 0, "peakSampledNormalForceN": 0.}
    pinned = [mesh["offset"] + pin for mesh in meshes.values() for pin in mesh["pins"]]
    pin_drift = 0.
    equality_type = int(mujoco.mjtConstraint.mjCNSTR_EQUALITY)
    with Path("garment-state.jsonl").open("x", encoding="utf-8") as handle:
        for index in clocks:
            if index:
                mujoco.mj_step(model, data, nstep=index - previous)
                mujoco.mj_forward(model, data)
            previous = index
            positions = data.flexvert_xpos
            if not np.isfinite(positions).all() or not math.isclose(data.time, index * step, rel_tol=1e-9, abs_tol=1e-12):
                raise RuntimeError("Garment simulation reset or produced invalid vertices")
            if pinned:
                pin_drift = max(pin_drift, float(np.linalg.norm(positions[pinned] - initial[pinned], axis=1).max()))
            fixtures, _ = contacts(mujoco, model, data, np)
            inter = sum(bool(item.flex[0] >= 0 and item.flex[1] >= 0 and item.flex[0] != item.flex[1])
                        for item in data.contact[:data.ncon])
            fixture_frames += bool(fixtures)
            for part_id, load in fixtures.items():
                row = fixture_summary[part_id]
                row["contactFrames"] += 1
                row["peakSampledNormalForceN"] = max(row["peakSampledNormalForceN"], load["normalForceN"])
            inter_frames += inter > 0
            constraint = data.efc_type == equality_type
            forces, force_ids = data.efc_force[constraint], data.efc_id[constraint]
            if (len(forces) != 3 * joints or np.any(force_ids < 0) or np.any(force_ids >= joints) or
                    np.any(np.bincount(force_ids, minlength=joints) != 3) or not np.isfinite(forces).all()):
                raise RuntimeError("Native garment seam did not return all connection force components")
            magnitudes = np.sqrt(np.bincount(force_ids, weights=forces ** 2, minlength=joints))
            by_seam = {}
            for key, positions_at_seam in pair_indices.items():
                gaps = np.linalg.norm(positions[positions_at_seam[:, 0]] - positions[positions_at_seam[:, 1]], axis=1)
                loads = magnitudes[reactions[key]]
                gap_index, load_index = int(gaps.argmax()), int(loads.argmax())
                gap, reaction = float(gaps[gap_index]), float(loads[load_index])
                by_seam[key] = {"maximumGapM": gap, "maximumPairReactionN": reaction}
                row = summary_seams[key]
                if index == 0:
                    row["initialGapM"] = gap
                row["finalGapM"] = gap
                if index == steps:
                    row["finalGapLocation"] = seam_location(positions_at_seam, gap_index, positions, index * step)
                if index == 0 or reaction > row["peakSampledReactionN"]:
                    row["peakSampledReactionN"] = reaction
                    row["peakReactionLocation"] = seam_location(positions_at_seam, load_index, positions, index * step)
            frame = {"timeSeconds": index * step, "verticesM": positions.tolist(), "seams": by_seam,
                     "fixtureContacts": fixtures, "interPanelContacts": inter}
            field = {}
            for key, mesh in meshes.items():
                corners = positions[mesh["triangles"] + mesh["offset"]]
                strains = face_strain(corners, strain_frames[key], np)
                extremes = strain_summary[key]
                for col, metric, sign in ((0, "peakMaximumPrincipal", 1), (1, "peakMinimumPrincipal", -1)):
                    face_id = int(np.argmax(sign * strains[:, col]))
                    value = strains[face_id, col]
                    if metric not in extremes or sign * value > sign * extremes[metric]["value"]:
                        extremes[metric] = strain_extreme(face_id, value, corners, mesh,
                                                          annotations.get(key, {}), frame["timeSeconds"])
                field[key] = strains.tolist()
            frame["membraneStrain"] = field
            handle.write(json.dumps(frame, allow_nan=False, separators=(",", ":")) + "\n")
    for key, summary in strain_summary.items():
        summary["finalTriangles"] = field[key]
    strain_filename = "garment-strain.json"
    strain_result = {"schema": "panai.garment-strain.v1", "garmentId": name,
                     "measure": "green-lagrange", "columns": ["maximumPrincipal", "minimumPrincipal", "areaRatio"],
                     "meshFile": "garment-rest-mesh.json", "historyFile": "garment-state.jsonl",
                     "sampleCount": len(clocks), "stopSeconds": steps * step, "panels": strain_summary}
    Path(strain_filename).write_text(json.dumps(strain_result, allow_nan=False, separators=(",", ":")), encoding="utf-8")
    with Path("garment-final.obj").open("x", encoding="utf-8") as handle:
        for vertex in positions:
            handle.write("v " + numbers(vertex) + "\n")
        for key, mesh in meshes.items():
            handle.write("g " + key + "\n")
            for face in mesh["triangles"]:
                handle.write("f " + " ".join(str(int(i) + mesh["offset"] + 1) for i in face) + "\n")
    report = {"schema": "panai.garment-result.v1", "garmentId": name, "solverVersion": mujoco.__version__,
              "panels": len(meshes), "vertices": count, "massKg": math.fsum(mesh["mass"] for mesh in meshes.values()),
              "sampleCount": len(clocks), "stopSeconds": steps * step, "seams": summary_seams,
              "sampleIntervalSeconds": stride * step,
              "design": design,
              "strainPeaks": {key: {metric: row[metric] for metric in ("peakMaximumPrincipal", "peakMinimumPrincipal")}
                              for key, row in strain_summary.items()},
              "maximumSampledPinDriftM": pin_drift, "fixtureContactFrames": fixture_frames,
              "interPanelContactFrames": inter_frames, "fixtures": fixture_summary}
    filename = "garment-summary.json"
    Path(filename).write_text(json.dumps(report, allow_nan=False, separators=(",", ":")), encoding="utf-8")
    return {**report, "files": [request.name, "garment-model.xml", "garment-rest-mesh.json",
                                "garment-state.jsonl", "garment-final.obj", strain_filename, filename]}
