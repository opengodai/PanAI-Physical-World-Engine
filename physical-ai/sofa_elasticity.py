"""Advance a fixed-base tetrahedral specimen with the native SOFA solver."""

import json
import math
from pathlib import Path
import re
import runpy


def run_job(_backend, _device, request):
    import numpy as np
    import Sofa.Core
    import Sofa.Simulation
    import SofaRuntime

    world = runpy.run_path(str(Path(__file__).with_name("physical_ai_world.py")))
    record, scalar, vector = (world[key] for key in ("record", "scalar", "vector"))
    job = json.loads(request.read_bytes(), object_pairs_hook=world["unique_object"])
    record(job, ("schemaVersion", "sampleId", "positionsM", "tetrahedra", "fixedNodes",
                 "loadNodes", "totalForceN", "youngPa", "poisson", "densityKgM3",
                 "stepSeconds", "steps"))
    sample = job["sampleId"]
    if type(job["schemaVersion"]) is not int or job["schemaVersion"] != 1 or not isinstance(
            sample, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", sample):
        raise ValueError("Expected SOFA elasticity schema version 1 and a world sample ID")

    points = job["positionsM"]
    if not isinstance(points, list) or not 4 <= len(points) <= 300:
        raise ValueError("Provide 4 to 300 reference positions")
    rest = np.array([vector(point, -100., 100.) for point in points])

    def indices(values, minimum, maximum):
        if (not isinstance(values, list) or not minimum <= len(values) <= maximum or
                any(type(i) is not int or not 0 <= i < len(rest) for i in values) or
                len(set(values)) != len(values)):
            raise ValueError("Invalid or repeated mesh node indices")
        return values

    raw_cells = job["tetrahedra"]
    if not isinstance(raw_cells, list) or not 1 <= len(raw_cells) <= 1800:
        raise ValueError("Provide 1 to 1800 tetrahedral cells")
    cells = np.array([indices(cell, 4, 4) for cell in raw_cells])
    if len(np.unique(np.sort(cells, axis=1), axis=0)) != len(cells) or len(np.unique(cells)) != len(rest):
        raise ValueError("Tetrahedra must be unique and cover all reference nodes")
    fixed = indices(job["fixedNodes"], 3, len(rest) - 1)
    loaded = indices(job["loadNodes"], 1, len(rest) - len(fixed))
    if set(fixed) & set(loaded) or np.linalg.matrix_rank(rest[fixed] - rest[fixed[0]], tol=1e-8) < 2:
        raise ValueError("Anchor three noncollinear nodes and apply load on free nodes")

    def volumes(positions):
        tet = positions[cells]
        return np.linalg.det(tet[:, 1:] - tet[:, :1]) / 6

    original = volumes(rest)
    if np.any(original <= 1e-14):
        raise ValueError("Provide positively oriented, nondegenerate tetrahedra")
    material = scalar(job["youngPa"], 100., 1e10)
    poisson = scalar(job["poisson"], 0., .49)
    mass = scalar(job["densityKgM3"], 10., 20000.) * float(original.sum())
    force = vector(job["totalForceN"], -100000., 100000.)
    dt = scalar(job["stepSeconds"], .0001, .05)
    steps = job["steps"]
    if type(steps) is not int or not 1 <= steps <= 600 or (steps + 1) * len(rest) > 100000:
        raise ValueError("The case exceeds the recorded node-step limit")

    for plugin in ("AnimationLoop", "Constraint.Projective", "LinearSolver.Direct", "Mass",
                   "MechanicalLoad", "ODESolver.Backward", "SolidMechanics.FEM.Elastic",
                   "StateContainer", "Topology.Container.Dynamic"):
        SofaRuntime.importPlugin("Sofa.Component." + plugin)
    root = Sofa.Core.Node("ElasticSpecimen")
    root.gravity = [0., 0., 0.]
    root.dt = dt
    root.addObject("DefaultAnimationLoop")
    root.addObject("EulerImplicitSolver")
    root.addObject("SparseLDLSolver", template="CompressedRowSparseMatrixd")
    root.addObject("TetrahedronSetTopologyContainer", tetrahedra=cells.tolist())
    state = root.addObject("MechanicalObject", template="Vec3", position=rest.tolist())
    root.addObject("UniformMass", totalMass=mass)
    root.addObject("TetrahedronFEMForceField", method="small", youngModulus=material, poissonRatio=poisson)
    root.addObject("FixedProjectiveConstraint", indices=fixed)
    root.addObject("ConstantForceField", indices=loaded, totalForce=list(force))
    Sofa.Simulation.init(root)

    series = "elasticity-field.jsonl"
    minimum_ratio = 1.
    peak = 0.
    with Path(series).open("x", encoding="utf-8") as stream:
        for step in range(steps + 1):
            positions = np.asarray(state.position.value)
            elapsed = step * dt
            if positions.shape != rest.shape or not np.all(np.isfinite(positions)) or not math.isclose(
                    float(root.time.value), elapsed, rel_tol=1e-8, abs_tol=1e-10):
                raise RuntimeError("SOFA did not return the requested native mesh state and clock")
            shift = positions - rest
            ratio = volumes(positions) / original
            if (np.max(np.abs(shift[fixed])) > 1e-9 or not np.all(np.isfinite(ratio)) or np.any(ratio <= 0)):
                raise RuntimeError("SOFA returned anchor drift or a degenerate tetrahedral cell")
            peak = max(peak, float(np.max(np.linalg.norm(shift, axis=1))))
            minimum_ratio = min(minimum_ratio, float(ratio.min()))
            stream.write(json.dumps({"timeSeconds": elapsed, "displacementM": shift.tolist(),
                                     "volumeRatio": ratio.tolist()}, separators=(",", ":"), allow_nan=False) + "\n")
            if step < steps:
                Sofa.Simulation.animate(root, dt)
    if any(force) and peak <= 1e-12:
        raise RuntimeError("SOFA did not respond to the applied load")

    mesh = "elasticity-mesh.json"
    Path(mesh).write_text(json.dumps({"schema": "panai.sofa-elasticity-mesh.v1", "sampleId": sample,
                                    "positionsM": points, "tetrahedra": raw_cells, "fixedNodes": fixed},
                                   allow_nan=False), encoding="utf-8")
    return {"sampleId": sample, "steps": steps, "stepSeconds": dt, "peakDisplacementM": peak,
            "minimumVolumeRatio": minimum_ratio, "files": [request.name, mesh, series]}
