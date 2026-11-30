"""Horizontal photovoltaic array with temperature correction and inverter clipping."""

import csv
from datetime import datetime
import json
import math
from pathlib import Path
import re
import runpy


grid = runpy.run_path(str(Path(__file__).with_name("physical_ai_power_grid.py")))
identifier, interval_clock, record, scalar, unique_object = (
    grid[key] for key in ("identifier", "interval_clock", "record", "scalar", "unique_object"))


def weather_series(weather, start, horizon):
    record(weather, ("frameId", "siteId", "startAt", "sampleClock", "samples"))
    identifier(weather["frameId"])
    identifier(weather["siteId"])
    origin = weather["startAt"]
    if not isinstance(origin, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", origin):
        raise ValueError("Solar weather requires a whole-second UTC origin")
    clock = record(weather["sampleClock"], ("firstOffsetMs", "stepMs", "count"))
    first, step, count = (clock[key] for key in ("firstOffsetMs", "stepMs", "count"))
    if (any(type(value) is not int for value in (first, step, count)) or
            not 0 <= first <= 604800000 or not 1 <= step <= 86400000 or not 2 <= count <= 256):
        raise ValueError("Invalid solar weather sample clock")
    shift = int((datetime.fromisoformat(origin) - start).total_seconds()) * 1000
    offsets = [(shift + first + index * step) / 1000 for index in range(count)]
    if offsets[0] > 0 or offsets[-1] < horizon:
        raise ValueError("Solar weather must span the full electrical schedule")
    samples = weather["samples"]
    if not isinstance(samples, list) or len(samples) != count:
        raise ValueError("Solar weather count differs from the source clock")
    temperatures, shortwave = [], []
    for row in samples:
        if not isinstance(row, list) or len(row) != 3:
            raise ValueError("Solar weather needs temperature, RH and shortwave vector samples")
        temperatures.append(scalar(row[0], 235, 350))
        scalar(row[1], 0, 1)
        shortwave.append(scalar(row[2], 0, 2000))
    return offsets, temperatures, shortwave


def run_job(_backend, _device, request):
    import numpy as np
    from scipy.integrate import quad

    job = record(json.loads(request.read_bytes(), object_pairs_hook=unique_object),
                 ("schemaVersion", "pvId", "startAt", "stepSeconds", "steps", "array", "weather"))
    if type(job["schemaVersion"]) is not int or job["schemaVersion"] != 1:
        raise ValueError("Expected solar PV schema version 1")
    pv_id = identifier(job["pvId"])
    stamps, hours = interval_clock(job)
    step = job["stepSeconds"]
    config = record(job["array"], ("dcNameplateKW", "inverterCapacityKW", "dcTemperatureCoefficientPerK",
                                   "cellHeatingKPerKWm2", "inverterEfficiency"))
    dc_kw = scalar(config["dcNameplateKW"], .001, 1e6)
    capacity = scalar(config["inverterCapacityKW"], .001, 1e6)
    coefficient = scalar(config["dcTemperatureCoefficientPerK"], -.02, 0)
    heating = scalar(config["cellHeatingKPerKWm2"], 0, 80)
    efficiency = scalar(config["inverterEfficiency"], .01, 1)
    weather = job["weather"]
    offsets, temperatures, shortwave = weather_series(weather, stamps[0], step * len(stamps))

    def unconstrained(seconds):
        irradiance = np.interp(seconds, offsets, shortwave) / 1000
        cell = np.interp(seconds, offsets, temperatures) + heating * irradiance
        return dc_kw * irradiance * max(0., 1. + coefficient * (cell - 298.15)) * efficiency

    def delivered(seconds):
        return min(capacity, unconstrained(seconds))

    intervals, potential = [], []
    timeline = "solar-pv-timeline.csv"
    with Path(timeline).open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("startOffsetSeconds", "durationSeconds", "uncappedAcKW", "availableAcKW", "inverterClippedKW"))
        for index, _ in enumerate(stamps):
            start, end = index * step, (index + 1) * step
            breakpoints = [offset for offset in offsets if start < offset < end]
            uncapped, uc_error = quad(unconstrained, start, end, points=breakpoints, limit=512, epsabs=1e-7)
            capped, ac_error = quad(delivered, start, end, points=breakpoints, limit=512, epsabs=1e-7)
            if (not math.isfinite(capped + uncapped) or
                    uc_error > max(1e-6, abs(uncapped) * 1e-7) or ac_error > max(1e-6, abs(capped) * 1e-7)):
                raise ValueError("Solar integration failed to converge")
            available_kw = min(capacity, capped / step)
            uncapped_kw = max(available_kw, uncapped / step)
            intervals.append([start, step, available_kw])
            potential.append(uncapped_kw * hours)
            writer.writerow((start, step, uncapped_kw, available_kw, uncapped_kw - available_kw))
    energy = math.fsum(row[2] for row in intervals) * hours
    uncapped_energy = math.fsum(potential)
    summary = {"schema": "panai.pv-generation.v1", "pvId": pv_id, "frameId": weather["frameId"],
               "siteId": weather["siteId"], "startAt": job["startAt"], "stepSeconds": step,
               "inverterCapacityKW": capacity, "availableKWh": energy, "uncappedAcKWh": uncapped_energy,
               "inverterClippedKWh": max(0., uncapped_energy - energy), "intervals": intervals}
    filename = "solar-pv-generation.json"
    Path(filename).write_text(json.dumps(summary, allow_nan=False, separators=(",", ":")), encoding="utf-8")
    return {**summary, "files": [request.name, timeline, filename]}
