"""Live-saw tapered circular logs and reconcile the outputs with mill intake mass."""

import csv
from datetime import datetime
from functools import lru_cache
import json
import math
from pathlib import Path
import re
import runpy


validation = runpy.run_path(str(Path(__file__).with_name("physical_ai_world.py")))
record, scalar, unique_object = (validation[key] for key in ("record", "scalar", "unique_object"))
PRODUCTS = ("lumber", "slabsAndEdgings", "sawdust")


def integer(value, lower, upper):
    if type(value) is not int or not lower <= value <= upper:
        raise ValueError(f"Expected an integer in [{lower}, {upper}]")
    return value


def identity(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
        raise ValueError("Sawmill needs stable facility and batch IDs")
    return value


def strip_area(radius, lower, upper, half_width):
    """Area of a circular cross section clipped to a horizontal band and centered width."""
    lower, upper = max(-radius, lower), min(radius, upper)
    if upper <= lower or half_width <= 0:
        return 0.

    def primitive(y):
        return y * math.sqrt(max(0., radius ** 2 - y ** 2)) + radius ** 2 * math.asin(y / radius)

    if half_width >= radius:
        return primitive(upper) - primitive(lower)
    full_width_end = math.sqrt(radius ** 2 - half_width ** 2)
    inner_lower, inner_upper = max(lower, -full_width_end), min(upper, full_width_end)
    whole_chord = primitive(upper) - primitive(lower)
    if inner_upper <= inner_lower:
        return whole_chord
    return whole_chord - (primitive(inner_upper) - primitive(inner_lower)) + 2 * half_width * (inner_upper - inner_lower)


def live_boards(radius, thickness, kerf, min_width, width_step, offset):
    boards = []
    pitch = thickness + kerf
    count = math.ceil(radius / pitch) + 1
    for index in range(-count, count + 1):
        center = index * pitch + offset
        extreme = abs(center) + thickness / 2
        if extreme >= radius:
            continue
        available = 2 * math.sqrt(radius ** 2 - extreme ** 2)
        rounded = math.floor(available / width_step) * width_step
        if rounded >= min_width:
            boards.append((index, center, rounded))
    return boards


@lru_cache(maxsize=128)
def saw_log(small_diameter, large_diameter, length, thickness, kerf, min_width, width_step, choices):
    small, large = small_diameter / 2, large_diameter / 2
    pitch = thickness + kerf
    offset_order = sorted(range(-(choices // 2), choices // 2 + 1), key=lambda i: (abs(i), i))
    trials = [(rank * pitch / choices, live_boards(small, thickness, kerf, min_width, width_step,
                                                 rank * pitch / choices)) for rank in offset_order]
    offset, boards = max(trials, key=lambda trial: math.fsum(row[2] for row in trial[1]))
    volume = math.pi * length * (small ** 2 + small * large + large ** 2) / 3
    lumber = math.fsum(row[2] * thickness * length for row in boards)
    gap_indices = sorted({gap for index, _, _ in boards for gap in (index, index + 1)})

    def kerf_area(radius):
        blade = [(index - .5) * pitch + offset for index in gap_indices]
        primary = math.fsum(strip_area(radius, center - kerf / 2, center + kerf / 2, radius) for center in blade)
        edging = math.fsum(
            strip_area(radius, center - thickness / 2, center + thickness / 2, width / 2 + kerf)
            - strip_area(radius, center - thickness / 2, center + thickness / 2, width / 2)
            for _, center, width in boards)
        return primary + edging

    # Simpson integration along the taper. The cylinder case reduces to the exact strip area times length.
    panels = 32
    loss = length / (panels * 3) * math.fsum(
        (1 if index in (0, panels) else 4 if index % 2 else 2) * kerf_area(small + (large - small) * index / panels)
        for index in range(panels + 1))
    side = volume - lumber - loss
    if loss < -1e-10 or side < -1e-10:
        raise RuntimeError("Sawn geometry does not conserve original log volume")
    return volume, (lumber, max(0., side), max(0., loss)), offset, tuple(row[2] for row in boards)


def allocate_grams(total, volumes):
    full_volume = math.fsum(volumes)
    quotas = [total * value / full_volume for value in volumes]
    assigned = [math.floor(value) for value in quotas]
    remainders = sorted(range(len(volumes)), key=lambda index: quotas[index] - assigned[index], reverse=True)
    for index in remainders[:total - sum(assigned)]:
        assigned[index] += 1
    if sum(assigned) != total:
        raise RuntimeError("Sawmill mass allocation did not reconcile")
    return assigned


def run_job(_backend, _device, request):
    job = record(json.loads(request.read_bytes(), object_pairs_hook=unique_object),
                 ("schemaVersion", "facilityId", "receivingStationId", "startAt", "intakeCutoffSeconds",
                  "patterns", "lots", "intake"))
    integer(job["schemaVersion"], 1, 1)
    facility, station = identity(job["facilityId"]), identity(job["receivingStationId"])
    utc = job["startAt"]
    if not isinstance(utc, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", utc):
        raise ValueError("Sawmill requires a whole-second UTC clock")
    datetime.fromisoformat(utc)
    cutoff = integer(job["intakeCutoffSeconds"], 1, 31536000) * 1000
    patterns = job["patterns"]
    if not isinstance(patterns, list) or not 1 <= len(patterns) <= 16:
        raise ValueError("Provide 1 to 16 saw patterns")
    specs = {}
    for pattern in patterns:
        record(pattern, ("id", "boardThicknessMm", "kerfMm", "minBoardWidthMm", "widthIncrementMm"), ("offsetSamples",))
        pattern_id = identity(pattern["id"])
        choices = integer(pattern.get("offsetSamples", 33), 1, 65)
        if pattern_id in specs or choices % 2 == 0:
            raise ValueError("Use unique pattern IDs and an odd offset sample count")
        specs[pattern_id] = tuple(scalar(pattern[key], lo, hi) / 1000 for key, lo, hi in (
            ("boardThicknessMm", 5, 300), ("kerfMm", .1, 25), ("minBoardWidthMm", 5, 1000),
            ("widthIncrementMm", .1, 100))) + (choices,)
    lots = job["lots"]
    if not isinstance(lots, list) or not 1 <= len(lots) <= 256:
        raise ValueError("Provide 1 to 256 log lot specifications")
    models = {}
    for lot in lots:
        record(lot, ("jobId", "patternId", "logCount", "smallEndDiameterM", "largeEndDiameterM", "logLengthM"))
        name, pattern = identity(lot["jobId"]), identity(lot["patternId"])
        if name in models or pattern not in specs:
            raise ValueError("Provide unique lot IDs and a defined sawing pattern")
        small = scalar(lot["smallEndDiameterM"], .05, 2.5)
        large = scalar(lot["largeEndDiameterM"], small, 2.5)
        length = scalar(lot["logLengthM"], .3, 20)
        models[name] = integer(lot["logCount"], 1, 5000), (small, large, length, *specs[pattern]), pattern
    intake = job["intake"]
    if not isinstance(intake, list) or len(intake) > 256:
        raise ValueError("Expected bounded sawmill intake")
    seen, results = set(), []
    total_dry = total_water = 0
    totals = {key: {"volumeM3": 0., "dryWoodMassGrams": 0, "waterMassGrams": 0} for key in PRODUCTS}
    for condition in intake:
        record(condition, ("jobId", "readyMs", "massGrams", "woodDryMassGrams"))
        name = identity(condition["jobId"])
        if name in seen or name not in models:
            raise ValueError(f"Provide a unique log geometry for received batch {name}")
        seen.add(name)
        ready = integer(condition["readyMs"], 0, cutoff)
        wet = integer(condition["massGrams"], 1, 10**9)
        dry = integer(condition["woodDryMassGrams"], 1, wet)
        water = wet - dry
        count, args, pattern = models[name]
        log_volume, per_log, offset, widths = saw_log(*args)
        density = dry / (1000 * log_volume * count)
        if not 50 <= density <= 1500:
            raise ValueError(f"Received dry mass and log geometry disagree for {name}")
        volumes = [part * count for part in per_log]
        dry_split, water_split = (allocate_grams(amount, volumes) for amount in (dry, water))
        products = {}
        for key, volume, dry_grams, water_grams in zip(PRODUCTS, volumes, dry_split, water_split, strict=True):
            values = {"volumeM3": volume, "dryWoodMassGrams": dry_grams, "waterMassGrams": water_grams}
            products[key] = values
            for metric, value in values.items():
                totals[key][metric] += value
        total_dry += dry
        total_water += water
        results.append({"jobId": name, "readyMs": ready, "patternId": pattern, "logCount": count,
                        "boardThicknessMm": round(args[3] * 1000, 8),
                        "boardCount": count * len(widths), "boardWidthsMm": [round(width * 1000, 6) for width in widths],
                        "offsetMm": offset * 1000, "logVolumeM3": log_volume * count,
                        "dryDensityKgPerGreenM3": density, "products": products})
    report = {"schema": "panai.sawmill-recovery.v1", "facilityId": facility, "receivingStationId": station,
              "startAt": utc, "intakeCutoffSeconds": cutoff // 1000, "processedLots": len(results),
              "processedDryWoodMassGrams": total_dry, "processedWaterMassGrams": total_water,
              "unreceivedOrLateLotIds": sorted(models.keys() - seen), "products": totals}
    filename = "sawmill-recovery.json"
    Path(filename).write_text(json.dumps({**report, "lots": results}, allow_nan=False, separators=(",", ":")),
                              encoding="utf-8")
    with Path("sawmill-boards.csv").open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["jobId", "widthMm", "count"])
        for result in results:
            for width in sorted(set(result["boardWidthsMm"])):
                writer.writerow([result["jobId"], width, result["boardWidthsMm"].count(width) * result["logCount"]])
    return {**report, "files": [request.name, filename, "sawmill-boards.csv"]}
