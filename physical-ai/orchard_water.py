"""Daily orchard root-zone moisture and separate soil evaporation and transpiration."""

import csv
from datetime import date, timedelta
import json
import math
from pathlib import Path
import re
import runpy


validation = runpy.run_path(str(Path(__file__).with_name("physical_ai_world.py")))
record, scalar, unique_object = (validation[key] for key in ("record", "scalar", "unique_object"))


def calendar_date(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d\d-\d\d", value):
        raise ValueError("Root zone dates must use YYYY-MM-DD")
    return date.fromisoformat(value)


def coefficients(spec):
    if isinstance(spec, list) and len(spec) == 2:
        return scalar(spec[0], 0, 2), scalar(spec[1], 0, 2)
    record(spec, ("basalCropCoefficient", "soilEvaporationCoefficient"))
    return scalar(spec["basalCropCoefficient"], 0, 2), scalar(spec["soilEvaporationCoefficient"], 0, 2)


def balance_day(day, storage, rain, reference, gross, taw, raw, runoff_fraction, efficiency, kcb, ke):
    runoff = rain * runoff_fraction
    application_loss = gross * (1 - efficiency)
    wetted = storage + rain - runoff + gross - application_loss
    # Apply daily water inputs before evaluating available transpiration and removing end-of-day drainage.
    depletion = max(0., taw - wetted)
    ks = 1. if depletion <= raw else max(0., (taw - depletion) / (taw - raw))
    potential = kcb * reference
    evaporation = min(ke * reference, wetted)
    transpiration = min(potential * ks, wetted - evaporation)
    remaining = wetted - evaporation - transpiration
    drainage = max(0., remaining - taw)
    final = remaining - drainage
    error = storage + rain + gross - runoff - application_loss - evaporation - transpiration - drainage - final
    return {"date": day, "rainMm": rain, "referenceEtMm": reference, "irrigationMm": gross,
            "basalCropCoefficient": kcb, "soilEvaporationCoefficient": ke,
            "runoffMm": runoff, "applicationLossMm": application_loss,
            "soilEvaporationMm": evaporation, "potentialTranspirationMm": potential,
            "transpirationMm": transpiration, "transpirationDeficitMm": potential - transpiration,
            "deepDrainageMm": drainage, "stressCoefficient": ks, "endDepletionMm": taw - final,
            "storageMm": final, "waterBalanceErrorMm": error}


def planned_day(solve, limit, readily_available):
    baseline = solve(0.)
    if baseline["endDepletionMm"] <= readily_available or not limit:
        return baseline
    capped = solve(limit)
    if capped["endDepletionMm"] >= baseline["endDepletionMm"]:
        return baseline
    if capped["endDepletionMm"] >= readily_available:
        return capped
    lower, upper = 0., limit
    while upper - lower > 1e-6:
        candidate = (lower + upper) / 2
        if solve(candidate)["endDepletionMm"] > readily_available:
            lower = candidate
        else:
            upper = candidate
    return solve(upper)


def run_job(_backend, _device, request):
    job = record(json.loads(request.read_bytes(), object_pairs_hook=unique_object),
                 ("schemaVersion", "orchardId", "areaM2", "startDate", "days", "rootZone",
                  "initialDepletionMm", "coefficients", "weather"),
                 ("irrigation", "irrigationPlan"))
    if type(job["schemaVersion"]) is not int or job["schemaVersion"] != 1:
        raise ValueError("Expected orchard root-zone schema version 1")
    orchard = job["orchardId"]
    if not isinstance(orchard, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", orchard):
        raise ValueError("Root-zone balance requires a stable orchard ID")
    area = scalar(job["areaM2"], .01, 1e9)
    start, days = calendar_date(job["startDate"]), job["days"]
    if type(days) is not int or not 1 <= days <= 730:
        raise ValueError("Orchard simulation needs 1 to 730 complete UTC days")
    dates = [(start + timedelta(days=index)).isoformat() for index in range(days)]
    zone = record(job["rootZone"], ("depthM", "fieldCapacity", "wiltingPoint", "depletionFraction",
                                    "rainRunoffFraction", "irrigationEfficiency"))
    capacity = scalar(zone["fieldCapacity"], .01, .85)
    wilting = scalar(zone["wiltingPoint"], 0, capacity)
    if capacity <= wilting:
        raise ValueError("Field capacity must exceed the wilting point")
    taw = 1000 * (capacity - wilting) * scalar(zone["depthM"], .05, 10)
    raw = taw * scalar(zone["depletionFraction"], .01, .99)
    runoff_fraction = scalar(zone["rainRunoffFraction"], 0, 1)
    efficiency = scalar(zone["irrigationEfficiency"], 0, 1)
    initial = taw - scalar(job["initialDepletionMm"], 0, taw)
    specs = job["coefficients"]
    if isinstance(specs, list) and len(specs) != days:
        raise ValueError("Daily crop coefficients must span the complete orchard window")
    daily_coefficients = ([coefficients(item) for item in specs] if isinstance(specs, list)
                          else [coefficients(specs)] * days)
    weather = job["weather"]
    if not isinstance(weather, list) or len(weather) != days:
        raise ValueError("Daily rain and reference ET must cover the complete orchard window")
    irrigation = job.get("irrigation", [])
    if not isinstance(irrigation, list) or len(irrigation) > days:
        raise ValueError("Provide at most one orchard irrigation delivery per day")
    depths = {}
    for row in irrigation:
        record(row, ("date", "depthMm"))
        day = row["date"]
        if not isinstance(day, str) or day not in dates or day in depths:
            raise ValueError("Orchard irrigation must use unique dates inside the window")
        depths[day] = scalar(row["depthMm"], 0, 10000)
    planning = "irrigationPlan" in job
    if planning:
        if depths:
            raise ValueError("Irrigation planning requires a template without actual delivery")
        rules = record(job["irrigationPlan"], ("maximumDailyGrossMm", "maximumTotalGrossMm"))
        daily_limit = scalar(rules["maximumDailyGrossMm"], 0, 10000)
        left = scalar(rules["maximumTotalGrossMm"], 0, 10000 * days)
        season_limit = left
    storage = initial
    rows = []
    for day, climate, (kcb, ke) in zip(dates, weather, daily_coefficients, strict=True):
        record(climate, ("date", "rainMm", "referenceEtMm"))
        if climate["date"] != day:
            raise ValueError("Root-zone weather dates must be consecutive and ordered")
        rain = scalar(climate["rainMm"], 0, 1000)
        reference = scalar(climate["referenceEtMm"], 0, 30)

        def solve(gross):
            return balance_day(day, storage, rain, reference, gross, taw, raw, runoff_fraction, efficiency, kcb, ke)

        if planning:
            row = planned_day(solve, min(left, daily_limit), raw)
            left = max(0., left - row["irrigationMm"])
        else:
            row = solve(depths.get(day, 0.))
        storage = row["storageMm"]
        rows.append(row)
    summed = ("rainMm", "irrigationMm", "runoffMm", "applicationLossMm", "soilEvaporationMm",
              "transpirationMm", "transpirationDeficitMm", "deepDrainageMm", "waterBalanceErrorMm")
    totals = {key: math.fsum(row[key] for row in rows) for key in summed}
    if abs(totals["waterBalanceErrorMm"]) > 1e-7:
        raise RuntimeError("Orchard daily water budget did not close")
    result = {"schema": "panai.orchard-root-zone.v1", "orchardId": orchard, "dayBoundary": "UTC",
              "areaM2": area, "firstDate": dates[0], "lastDate": dates[-1], "totalAvailableWaterMm": taw,
              "readilyAvailableWaterMm": raw, "initialStorageMm": initial, "finalStorageMm": storage,
              "finalDepletionMm": taw - storage,
              "stressDays": sum(row["transpirationDeficitMm"] > 1e-9 for row in rows), "totals": totals}
    filename = "orchard-root-zone.json"
    csv_name = "orchard-root-zone.csv"
    with Path(csv_name).open("x", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    files = [request.name, filename, csv_name]
    if planning:
        plan_name = "orchard-irrigation-plan.json"
        plan = {"schema": "panai.orchard-irrigation-plan.v1", "orchardId": orchard, "dayBoundary": "UTC",
                "areaM2": area, "firstDate": dates[0],
                "daily": [{"date": row["date"], "volumeM3": row["irrigationMm"] * area / 1000} for row in rows]}
        Path(plan_name).write_text(json.dumps(plan, allow_nan=False, separators=(",", ":")), encoding="utf-8")
        files.append(plan_name)
        result["irrigationPlan"] = {"maximumTotalGrossMm": season_limit, "remainingGrossMm": left,
                                    "daysAboveReadilyAvailableDepletion": sum(
                                        row["endDepletionMm"] > raw + 1e-6 for row in rows)}
    Path(filename).write_text(json.dumps({**result, "daily": rows}, allow_nan=False, separators=(",", ":")),
                              encoding="utf-8")
    return {**result, "files": files}
