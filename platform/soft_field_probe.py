"""Read reference-coordinate displacement from archived native tetrahedral fields."""

import csv
import hashlib
import json
import math
from pathlib import Path
import re
import sys
import tempfile


MESH_LIMIT = 262144
FIELD_LIMIT = 128 * 1024 * 1024
FRAME_LIMIT = 1024 * 1024
MAX_QUERIES = 200000


def vector(value):
    if not isinstance(value, list) or len(value) != 3 or any(
            type(item) not in (int, float) or not math.isfinite(item) or abs(item) > 1e6 for item in value):
        raise ValueError("Expected a finite three-dimensional position or displacement")
    return tuple(value)


def subtract(a, b):
    return tuple(x - y for x, y in zip(a, b, strict=True))


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def dot(a, b):
    return math.fsum(x * y for x, y in zip(a, b, strict=True))


def locate_points(mesh, requested):
    positions = mesh["positionsM"]
    cells = mesh["tetrahedra"]
    if not isinstance(positions, list) or not 4 <= len(positions) <= 300 or not isinstance(
            cells, list) or not 1 <= len(cells) <= 1800:
        raise ValueError("Invalid archived tetrahedral mesh size")
    positions = [vector(point) for point in positions]
    bases = []
    for cell in cells:
        if (not isinstance(cell, list) or len(cell) != 4 or
                any(type(i) is not int or not 0 <= i < len(positions) for i in cell) or len(set(cell)) != 4):
            raise ValueError("Invalid archived tetrahedron connectivity")
        origin = positions[cell[0]]
        a, b, c = (subtract(positions[i], origin) for i in cell[1:])
        products = (cross(b, c), cross(c, a), cross(a, b))
        det = dot(a, products[0])
        if not math.isfinite(det) or abs(det) < 1e-14:
            raise ValueError("Degenerate archived tetrahedron")
        bases.append((origin, products, det))
    points = []
    for item in requested:
        name, point = item["assetId"], vector(item["positionM"])
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", name):
            raise ValueError("Invalid world asset ID")
        chosen, margin, weights = None, -math.inf, []
        for index, (origin, products, det) in enumerate(bases):
            offset = subtract(point, origin)
            local = [dot(offset, product) / det for product in products]
            trial = [1. - math.fsum(local), *local]
            smallest = min(trial)
            if smallest >= -1e-10 and smallest > margin:
                chosen, margin, weights = index, smallest, trial
        if chosen is None:
            raise ValueError(f"World point {name} is outside the reference tetrahedral mesh")
        weights = [min(1., max(0., weight)) for weight in weights]
        total = math.fsum(weights)
        points.append({"assetId": name, "referencePositionM": point, "tetrahedron": chosen,
                       "nodeIds": cells[chosen], "barycentricWeights": [weight / total for weight in weights]})
    return points


def stream_fields(path, digest):
    checksum = hashlib.sha256()
    total = 0
    with path.open("rb") as stream:
        for index in range(10002):
            raw = stream.readline(FRAME_LIMIT + 1)
            if not raw:
                break
            total += len(raw)
            if len(raw) > FRAME_LIMIT or total > FIELD_LIMIT or index >= 10001:
                raise ValueError("Archived displacement field exceeds the replay limits")
            checksum.update(raw)
            yield index, raw
    if checksum.hexdigest() != digest:
        raise ValueError("Archived displacement field failed SHA-256 verification")


def query(mesh_file, field_file, request, destination):
    if mesh_file.stat().st_size > MESH_LIMIT or field_file.stat().st_size > FIELD_LIMIT:
        raise ValueError("Archived soft field exceeds the size limit")
    raw_mesh = mesh_file.read_bytes()
    source = request["sourceSha256"]
    if hashlib.sha256(raw_mesh).hexdigest() != source[mesh_file.name]:
        raise ValueError("Archived tetrahedral mesh failed SHA-256 verification")
    mesh = json.loads(raw_mesh)
    schema = request.get("meshSchema", "panai.soft-indentation-mesh.v1")
    if mesh["schema"] != schema or mesh["sampleId"] != request["sampleId"]:
        raise ValueError("The archived mesh must belong to the bound soft sample")
    points = locate_points(mesh, request["points"])
    window = request.get("frameWindow")
    first, count = (0, None) if window is None else (window["firstFrame"], window["frameCount"])
    peaks = dict.fromkeys((point["assetId"] for point in points), 0.)
    previous = -1.
    source_count = found = 0
    with tempfile.TemporaryDirectory(prefix=".soft-probe-", dir=destination.parent) as temp:
        stage = Path(temp) / "result"
        stage.mkdir()
        with (stage / "samples.csv").open("x", newline="", encoding="utf-8") as table, (
                stage / "sample-series.jsonl").open("x", encoding="utf-8") as series:
            writer = csv.writer(table)
            writer.writerow(("assetId", "frame", "timeSeconds", "displacementXM", "displacementYM",
                             "displacementZM", "displacementMagnitudeM", "deformedXM", "deformedYM",
                             "deformedZM", "cellVolumeRatio"))
            for index, raw in stream_fields(field_file, source[field_file.name]):
                source_count += 1
                if index < first or count is not None and index >= first + count:
                    continue
                if (found + 1) * len(points) > MAX_QUERIES:
                    raise ValueError("Select a smaller probe frame window")
                frame = json.loads(raw)
                elapsed = frame["timeSeconds"]
                if type(elapsed) not in (int, float) or not math.isfinite(elapsed) or elapsed <= previous:
                    raise ValueError("Archived displacement times must be finite and increase")
                shifts, ratios = frame["displacementM"], frame["volumeRatio"]
                if len(shifts) != len(mesh["positionsM"]) or len(ratios) != len(mesh["tetrahedra"]):
                    raise ValueError("Archived displacement does not match its tetrahedral mesh")
                if found == 0:
                    start_time = elapsed
                previous = elapsed
                values = {}
                for point in points:
                    name, weights = point["assetId"], point["barycentricWeights"]
                    columns = zip(*(vector(shifts[i]) for i in point["nodeIds"]), strict=True)
                    displacement = [dot(weights, column) for column in columns]
                    magnitude = math.hypot(*displacement)
                    deformed = [x + dx for x, dx in zip(point["referencePositionM"], displacement, strict=True)]
                    ratio = ratios[point["tetrahedron"]]
                    if type(ratio) not in (int, float) or not math.isfinite(ratio) or ratio <= 0:
                        raise ValueError("Archived tetrahedral volume ratio must be positive and finite")
                    writer.writerow((name, index, elapsed, *displacement, magnitude, *deformed, ratio))
                    values[name] = {"displacementM": displacement, "deformedPositionM": deformed, "cellVolumeRatio": ratio}
                    peaks[name] = max(peaks[name], magnitude)
                series.write(json.dumps({"sourceFrame": index, "timeSeconds": elapsed, "points": values},
                                        allow_nan=False, separators=(",", ":")) + "\n")
                found += 1
        if found == 0 or (count is not None and found != count):
            raise ValueError("Probe frame window exceeds the archived displacement field")
        summary = {"schema": "panai.soft-field-probe.v1", "field": "displacement", "sampleId": mesh["sampleId"],
                   "worldRevision": request["worldRevision"], "meshOrigin": request["meshOrigin"],
                   "sourceSha256": source, "sourceFrameCount": source_count, "firstFrame": first, "frameCount": found,
                   "startSeconds": start_time, "stopSeconds": previous, "peakDisplacementM": peaks}
        for filename, value in (("result.json", summary),
                                ("field-samples.json", {**summary, "points": points, "seriesFile": "sample-series.jsonl"})):
            (stage / filename).write_text(json.dumps(value, allow_nan=False, indent=2) + "\n", encoding="utf-8")
        stage.rename(destination)


if __name__ == "__main__":
    try:
        query(Path(sys.argv[1]), Path(sys.argv[2]), json.load(sys.stdin), Path(sys.argv[3]))
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"Soft field probe: {error}", file=sys.stderr)
        raise SystemExit(65) from None
