"""Evaluate bounded irrigation schedules against AquaCrop and available water."""
from decimal import Decimal
from itertools import product
import json
import math
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory

crop = runpy.run_path(str(Path(__file__).with_name("physical_ai_crop.py")))
record, scalar, unique_object, iso_day, simulate, weather_rows = (
    crop[key] for key in ("record", "scalar", "unique_object", "iso_day", "simulate", "weather_rows")
)
REQUIRED_CROP = ("schemaVersion", "fieldId", "crop", "soil", "plantingDate", "weather")
OPTIONAL_CROP = ("cropParameters", "paddy")


def load_plan(request):
    job = record(json.loads(request.read_bytes(), object_pairs_hook=unique_object),
                 (*REQUIRED_CROP, "irrigationAvailability", "grid", "constraints"), OPTIONAL_CROP)
    template = {name: job[name] for name in (*REQUIRED_CROP, *OPTIONAL_CROP) if name in job}
    weather = weather_rows(template["weather"])
    planting = iso_day(template["plantingDate"])
    end = weather[-1][-1]
    if not weather[0][-1] <= planting < end:
        raise ValueError("Planting must be inside the weather period")
    maximum = job["irrigationAvailability"]
    if not isinstance(maximum, list) or len(maximum) > 730:
        raise ValueError("Expected up to 730 dated irrigation limits")
    caps = {}
    for entry in maximum:
        record(entry, ("date", "depthMm"))
        day = iso_day(entry["date"])
        if day in caps:
            raise ValueError("Irrigation limits must have unique dates")
        caps[day] = scalar(entry["depthMm"], 0, 1e15)
    grid = job["grid"]
    if not isinstance(grid, dict) or not 1 <= len(grid) <= 12:
        raise ValueError("Choose 1 to 12 irrigation decision dates")
    choices = {}
    for key, values in grid.items():
        day = iso_day(key)
        if not planting <= day <= end or not isinstance(values, list) or not 1 <= len(values) <= 16:
            raise ValueError("Each decision date needs 1 to 16 depths within the planted horizon")
        options = {scalar(value, 0, 100) for value in values}
        if any(0 < value < .01 for value in options):
            raise ValueError("Positive depths must be at least 0.01 mm")
        choices[day] = sorted(options)
    if math.prod(map(len, choices.values())) > 64:
        raise ValueError("Irrigation search exceeds 64 candidate schedules")
    limits = record(job["constraints"], ("maximumSeasonIrrigationMm", "minimumDryYieldTonnesPerHa"))
    season = scalar(limits["maximumSeasonIrrigationMm"], 0, 1200)
    minimum_yield = scalar(limits["minimumDryYieldTonnesPerHa"], 0, 100)
    return template, caps, choices, season, minimum_yield


def candidate_metrics(template, irrigation, output):
    result = simulate({**template, "irrigation": irrigation}, output)
    seasons = result["harvests"]
    if len(seasons) > 1:
        raise ValueError("Irrigation search requires one harvested season per candidate")
    applied = result["appliedIrrigationMm"]
    if not math.isfinite(applied) or applied < 0 or applied > result["scheduleMm"] + 1e-7:
        raise RuntimeError("AquaCrop irrigation exceeds the submitted water schedule")
    return seasons[0] if seasons else None, applied, result["files"]


def save(path, data):
    with path.open("x", encoding="utf-8") as output:
        json.dump(data, output, ensure_ascii=False, allow_nan=False, indent=2)
        output.write("\n")


def run_job(_backend, _device, request):
    template, caps, choices, season, minimum_yield = load_plan(request)
    dates = sorted(choices)
    candidates = []
    best = None
    best_score = None
    for index, values in enumerate(product(*(choices[day] for day in dates)), 1):
        used = sum(Decimal(str(value)) for value in values)
        irrigation = [{"date": day.isoformat(), "depthMm": depth}
                      for day, depth in zip(dates, values, strict=True) if depth]
        violations = [{"date": day.isoformat(), "constraint": "daily-available-water",
                       "requestedMm": depth, "availableMm": caps.get(day, 0.)}
                      for day, depth in zip(dates, values, strict=True) if depth > caps.get(day, 0.) + 1e-8]
        if used > Decimal(str(season)):
            violations.append({"constraint": "season-water-limit", "requestedMm": float(used), "limitMm": season})
        entry = {"id": index, "status": "water-limit", "irrigation": irrigation,
                 "allocatedMm": float(used), "violations": violations}
        candidates.append(entry)
        if violations:
            continue
        with TemporaryDirectory(dir=Path.cwd()) as directory:
            harvest, applied, _ = candidate_metrics(template, irrigation, Path(directory))
        entry.update(appliedMm=applied, harvest=harvest)
        if harvest is None:
            entry["status"] = "not-harvested"
            continue
        yield_value = harvest["dryYieldTonnesPerHa"]
        if yield_value < minimum_yield:
            entry["status"] = "below-yield"
            entry["violations"].append({"constraint": "minimum-dry-yield", "yieldTonnesPerHa": yield_value,
                                        "minimumTonnesPerHa": minimum_yield})
            continue
        entry["status"] = "feasible"
        score = (used, -yield_value)
        if best_score is None or score < best_score:
            best, best_score = entry, score

    files = [request.name, "irrigation-study.json"]
    if best is not None:
        chosen = {**template, "irrigation": best["irrigation"]}
        save(Path("selected-crop.json"), chosen)
        harvest, applied, artifacts = candidate_metrics(template, best["irrigation"], Path.cwd())
        if harvest != best["harvest"] or applied != best["appliedMm"]:
            raise RuntimeError("Selected irrigation scenario did not reproduce its search result")
        files.extend(["selected-crop.json", *artifacts])
    study = {"schema": "panai.irrigation-study.v1", "fieldId": template["fieldId"],
             "objective": "minimize-allocated-irrigation", "status": "selected" if best is not None else "infeasible",
             "maximumSeasonIrrigationMm": season, "minimumDryYieldTonnesPerHa": minimum_yield,
             "selectedId": best["id"] if best is not None else None, "candidates": candidates}
    save(Path("irrigation-study.json"), study)
    return {"fieldId": template["fieldId"], "status": study["status"], "objective": study["objective"],
            "candidateCount": len(candidates), "feasibleCount": sum(item["status"] == "feasible" for item in candidates),
            "selected": best, "files": files}
