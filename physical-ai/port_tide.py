"""Port water level from a tide harmonic model referred to a specified chart datum."""

import csv
from datetime import datetime, timedelta
import json
import math
from pathlib import Path
import re
import runpy


validation = runpy.run_path(str(Path(__file__).with_name("physical_ai_sumo.py")))
record, scalar, integer, unique_object = (validation[key] for key in ("record", "scalar", "integer", "unique_object"))


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
        raise ValueError("Expected a stable facility, constituent or chart datum ID")
    return value


def run_job(_backend, _device, request):
    job = record(json.loads(request.read_bytes(), object_pairs_hook=unique_object),
                 ("schemaVersion", "facilityId", "datum", "startAt", "horizonSeconds", "sampleSeconds",
                  "meanLevelM", "constituents"), ("surgeM",))
    integer(job["schemaVersion"], 1, 1)
    facility, datum = identifier(job["facilityId"]), identifier(job["datum"])
    start = job["startAt"]
    if not isinstance(start, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", start):
        raise ValueError("Port tide requires a whole-second UTC start")
    horizon, step = integer(job["horizonSeconds"], 1, 604800), integer(job["sampleSeconds"], 1, 3600)
    datetime.fromisoformat(start) + timedelta(seconds=horizon)
    if math.ceil(horizon / step) > 1024:
        raise ValueError("Port tide supports at most 1024 sampled water-level intervals")
    mean = scalar(job["meanLevelM"], -20, 30) + scalar(job.get("surgeM", 0), -10, 20)
    rows = job["constituents"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= 64:
        raise ValueError("Provide 1 to 64 tide harmonics")
    names, terms = set(), []
    for item in rows:
        record(item, ("id", "amplitudeM", "periodSeconds", "phaseAtStartDeg"))
        name = identifier(item["id"])
        if name in names:
            raise ValueError("Tide constituent IDs must be unique")
        names.add(name)
        terms.append((scalar(item["amplitudeM"], 0, 20), math.tau / scalar(item["periodSeconds"], 60, 31536000),
                      math.radians(scalar(item["phaseAtStartDeg"], 0, 360))))
    offsets = [*range(0, horizon, step), horizon]
    samples = [[time * 1000, mean + math.fsum(amplitude * math.cos(rate * time + phase)
                                             for amplitude, rate, phase in terms)] for time in offsets]
    curvature = math.fsum(amplitude * rate**2 for amplitude, rate, _ in terms)
    summary = {"schema": "panai.port-water-level.v1", "facilityId": facility, "datum": datum, "startAt": start,
               "horizonMs": horizon * 1000, "maxCurvatureMPerS2": curvature, "samples": samples}
    report, timeline = "port-water-level.json", "port-water-level.csv"
    Path(report).write_text(json.dumps(summary, allow_nan=False, separators=(",", ":")), encoding="utf-8")
    with Path(timeline).open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("elapsedMs", "waterLevelAboveDatumM"))
        writer.writerows(samples)
    return {"facilityId": facility, "datum": datum, "horizonSeconds": horizon, "sampleCount": len(samples),
            "maximumInterpolationErrorM": curvature * min(step, horizon)**2 / 8,
            "files": [request.name, report, timeline]}
