"""Wind turbine generation from a sampled vector field and a manufacturer power curve."""

from bisect import bisect_right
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


def weather_segments(weather, start, horizon):
    record(weather, ("frameId", "siteId", "startAt", "sampleClock", "heightM", "samples"))
    identifier(weather["frameId"])
    identifier(weather["siteId"])
    origin = weather["startAt"]
    if not isinstance(origin, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", origin):
        raise ValueError("Wind weather requires a whole-second UTC origin")
    clock = record(weather["sampleClock"], ("firstOffsetMs", "stepMs", "count"))
    first, step, count = (clock[key] for key in ("firstOffsetMs", "stepMs", "count"))
    if (any(type(value) is not int for value in (first, step, count)) or
            not 0 <= first <= 604800000 or not 1 <= step <= 86400000 or not 2 <= count <= 256):
        raise ValueError("Invalid wind weather sample clock")
    shift = int((datetime.fromisoformat(origin) - start).total_seconds()) * 1000
    begin = shift + first
    if begin > 0 or begin + (count - 1) * step < horizon:
        raise ValueError("Wind weather must span the complete electrical schedule")
    rows = weather["samples"]
    if not isinstance(rows, list) or len(rows) != count:
        raise ValueError("Wind weather does not match the sampling clock")
    for index, row in enumerate(rows):
        if not isinstance(row, list) or len(row) != 4:
            raise ValueError("Wind sample requires temperature K, east and north m/s, and pressure Pa")
        temp = scalar(row[0], 235, 350)
        speed = math.hypot(scalar(row[1], -100, 100), scalar(row[2], -100, 100))
        density = scalar(row[3], 40000, 115000) / (287.05 * temp)
        if index < count - 1:
            yield begin + index * step, begin + (index + 1) * step, speed, density


def power_curve(points, rating):
    if not isinstance(points, list) or not 2 <= len(points) <= 64:
        raise ValueError("Wind turbine power curve requires 2 to 64 points")
    speeds, powers = [], []
    for row in points:
        if not isinstance(row, list) or len(row) != 2:
            raise ValueError("Wind power curve points require m/s and kW")
        speeds.append(scalar(row[0], 0, 80))
        powers.append(scalar(row[1], 0, rating))
    if powers[0] != 0 or any(a >= b for a, b in zip(speeds, speeds[1:])):
        raise ValueError("Wind curve must start at zero power with strictly increasing speeds")
    return speeds, powers


def interpolate_curve(speed, speeds, powers):
    index = bisect_right(speeds, speed)
    if index == 0 or index == len(speeds):
        return powers[max(0, index - 1)]
    left = index - 1
    fraction = (speed - speeds[left]) / (speeds[index] - speeds[left])
    return powers[left] + fraction * (powers[index] - powers[left])


def run_job(_backend, _device, request):
    job = record(json.loads(request.read_bytes(), object_pairs_hook=unique_object),
                 ("schemaVersion", "windId", "startAt", "stepSeconds", "steps", "turbine", "weather"))
    if type(job["schemaVersion"]) is not int or job["schemaVersion"] != 1:
        raise ValueError("Expected wind power schema version 1")
    wind_id = identifier(job["windId"])
    stamps, hours = interval_clock(job)
    step = job["stepSeconds"]
    interval_ms = step * 1000
    horizon = interval_ms * len(stamps)
    weather = job["weather"]
    turbine = record(job["turbine"], ("capacityKW", "hubHeightM", "shearExponent", "powerCurve",
                                     "cutOutMps", "restartMps"),
                     ("referenceDensityKgM3", "initialHighWindShutdown"))
    rating = scalar(turbine["capacityKW"], .001, 1e6)
    hub = scalar(turbine["hubHeightM"], .5, 500)
    height = scalar(weather["heightM"], .5, 500)
    shear = (hub / height) ** scalar(turbine["shearExponent"], 0, .6)
    reference = scalar(turbine.get("referenceDensityKgM3", 1.225), .3, 2)
    cutoff = scalar(turbine["cutOutMps"], .1, 80)
    restart = scalar(turbine["restartMps"], 0, cutoff)
    stopped = turbine.get("initialHighWindShutdown", False)
    if cutoff == restart or type(stopped) is not bool:
        raise ValueError("Wind turbine restart threshold must be below its high-wind cutoff")
    speeds, powers = power_curve(turbine["powerCurve"], rating)
    energies = [0.] * len(stamps)
    stop_ms = 0
    events = []
    timeline = "wind-power-timeline.csv"
    with Path(timeline).open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("startOffsetMs", "durationMs", "hubWindMps", "densityKgM3", "equivalentWindMps",
                         "highWindShutdown", "availableKW"))
        for start, end, observed, density in weather_segments(weather, stamps[0], horizon):
            if start >= horizon:
                break
            speed = observed * shear
            previous = stopped
            stopped = speed > restart if stopped else speed >= cutoff
            if start >= 0 and previous != stopped:
                events.append({"offsetMs": start, "state": "shutdown" if stopped else "restart"})
            equivalent = speed * (density / reference) ** (1 / 3)
            power = 0. if stopped else interpolate_curve(equivalent, speeds, powers)
            begin, finish = max(0, start), min(end, horizon)
            if finish <= begin:
                continue
            stop_ms += finish - begin if stopped else 0
            writer.writerow((begin, finish - begin, speed, density, equivalent, stopped, power))
            while begin < finish:
                slot = begin // interval_ms
                end_of_slot = min(finish, (slot + 1) * interval_ms)
                energies[slot] += (end_of_slot - begin) * power
                begin = end_of_slot
    intervals = [[index * step, step, min(rating, energy / interval_ms)] for index, energy in enumerate(energies)]
    summary = {"schema": "panai.wind-generation.v1", "windId": wind_id, "frameId": weather["frameId"],
               "siteId": weather["siteId"], "startAt": job["startAt"], "stepSeconds": step, "capacityKW": rating,
               "availableKWh": math.fsum(row[2] for row in intervals) * hours, "intervals": intervals,
               "highWindShutdownSeconds": stop_ms / 1000, "events": events}
    filename = "wind-power-generation.json"
    Path(filename).write_text(json.dumps(summary, allow_nan=False, separators=(",", ":")), encoding="utf-8")
    return {**summary, "files": [request.name, timeline, filename]}
