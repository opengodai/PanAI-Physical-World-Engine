"""Interpolate a shared stratigraphic sequence from vertical boreholes."""

import csv
import json
from pathlib import Path
import re
import runpy

import numpy as np


validation = runpy.run_path(str(Path(__file__).with_name("physical_ai_world.py")))
record, scalar, unique_object = (validation[name] for name in ("record", "scalar", "unique_object"))


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
        raise ValueError("Expected a stable borehole, layer or geological model ID")
    return value


def run_job(backend, device, request):
    from scipy.interpolate import LinearNDInterpolator
    from scipy.spatial import Delaunay, QhullError

    job = json.loads(request.read_bytes(), object_pairs_hook=unique_object)
    record(job, ("schemaVersion", "geologyId", "grid", "layerIds", "boreholes"))
    if type(job["schemaVersion"]) is not int or job["schemaVersion"] != 1:
        raise ValueError("Expected geology schema version 1")
    model = identifier(job["geologyId"])
    grid = record(job["grid"], ("rows", "columns", "dxM", "dyM"))
    rows, cols = grid["rows"], grid["columns"]
    if (type(rows) is not int or type(cols) is not int or not 1 <= rows <= 128 or not 2 <= cols <= 128):
        raise ValueError("Geology grid dimensions fall outside the supported limits")
    dx, dy = (scalar(grid[key], .05, 5000) for key in ("dxM", "dyM"))
    layers = job["layerIds"]
    if not isinstance(layers, list) or not 1 <= len(layers) <= 24 or rows * cols * len(layers) > 1500:
        raise ValueError("Provide 1 to 24 layers and at most 1500 cells for transfer")
    layers = [identifier(layer) for layer in layers]
    if len(set(layers)) != len(layers):
        raise ValueError("Layer identifiers must be distinct and ordered from top to bottom")
    boreholes = job["boreholes"]
    if not isinstance(boreholes, list) or not 3 <= len(boreholes) <= 512:
        raise ValueError("Provide 3 to 512 vertical boreholes")
    positions, names, elevations = set(), set(), {}
    for hole in boreholes:
        record(hole, ("id", "xM", "yM", "collarM", "baseDepthsM"))
        uid = identifier(hole["id"])
        x, y = (scalar(hole[key], -1e7, 1e7) for key in ("xM", "yM"))
        if uid in names or (x, y) in positions:
            raise ValueError("Borehole IDs and plan positions must be distinct")
        names.add(uid)
        positions.add((x, y))
        collar = scalar(hole["collarM"], -12000, 9000)
        depths = record(hole["baseDepthsM"], tuple(layers))
        sequence = [0., *(scalar(depths[layer], .01, 24000) for layer in layers)]
        if any(not .01 - 1e-9 <= b - a <= 1000 + 1e-9 for a, b in zip(sequence, sequence[1:])):
            raise ValueError(f"Borehole {uid} has crossing or out-of-range layer contacts")
        elevations[(x, y)] = [collar - depth for depth in sequence]
    ordered = sorted(elevations)
    try:
        interpolate = LinearNDInterpolator(Delaunay(np.asarray(ordered)), np.asarray([elevations[key] for key in ordered]))
    except QhullError as error:
        raise ValueError("Borehole positions must define a two-dimensional triangulation") from error
    if not np.isfinite(interpolate([(0, 0), (cols * dx, 0), (0, rows * dy), (cols * dx, rows * dy)])).all():
        raise ValueError("The groundwater grid extends outside the borehole convex hull")
    xy = [((col + .5) * dx, (rows - row - .5) * dy) for row in range(rows) for col in range(cols)]
    surfaces = np.round(interpolate(xy).T, 6)
    thickness = -np.diff(surfaces, axis=0)
    if not np.isfinite(surfaces).all() or np.any(thickness < .01 - 1e-9) or np.any(thickness > 1000 + 1e-9):
        raise ValueError("Interpolated layers cross or exceed their supported thickness")
    with Path("geology-contacts.csv").open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("row", "column", "xM", "yM", "layerId", "topM", "bottomM", "thicknessM"))
        for index, (x, y) in enumerate(xy):
            row, col = divmod(index, cols)
            for k, layer in enumerate(layers):
                writer.writerow((row, col, x, y, layer, surfaces[k, index], surfaces[k + 1, index], thickness[k, index]))
    grid_state = {"schema": "panai.geology-grid.v1", "geologyId": model, "grid": grid, "layerIds": layers,
                  "topM": surfaces[0].tolist(), "bottomsM": surfaces[1:].tolist()}
    Path("geology-grid.json").write_text(json.dumps(grid_state, allow_nan=False, separators=(",", ":")), encoding="utf-8")
    return {"geologyId": model, "method": "borehole-linear-triangulation", "boreholeCount": len(names),
            "cellCount": int(thickness.size), "layerIds": layers, "minimumThicknessM": float(thickness.min()),
            "maximumThicknessM": float(thickness.max()), "files": [request.name, "geology-contacts.csv", "geology-grid.json"]}
