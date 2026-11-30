"""Compare discrete water-control designs with the same physical world."""
from itertools import product
import json
import math
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory


runtime = runpy.run_path(str(Path(__file__).with_name("physical_ai_water_world.py")))
record, scalar, integer, unique_object, simulate = (
    runtime[key] for key in ("record", "scalar", "integer", "unique_object", "simulate")
)
CONTROLS = {
    "boostBelowMgL": 50, "returnAboveMgL": 50,
    "normalDemandM3PerHour": 1e6, "boostDemandM3PerHour": 1e6,
}
UNITS = {
    "energyKWh": "kWh", "deliveredM3": "m3", "finalTankLevelM": "m",
    "finalPondOxygenMgL": "mg/L", "minimumPondOxygenMgL": "mg/L",
}


def candidates(grid, baseline, steps):
    record(grid, (), CONTROLS)
    if not grid:
        raise ValueError("Provide at least one control parameter to search")
    names = list(CONTROLS)
    choices = []
    for name in names:
        options = grid.get(name, [baseline[name]])
        if not isinstance(options, list) or not 1 <= len(options) <= 16:
            raise ValueError("Each search parameter requires 1 to 16 values")
        choices.append(sorted({scalar(value, 0, CONTROLS[name]) for value in options}))
    count = math.prod(map(len, choices))
    if count > 64:
        raise ValueError("The search grid exceeds 64 combinations")
    seed = tuple(baseline[name] for name in names)
    ordered = [seed, *(combination for combination in product(*choices) if combination != seed)]
    if (len(ordered) + 1) * steps > 100_000:
        raise ValueError("The search exceeds 100000 total simulation steps")
    return [dict(zip(names, values)) for values in ordered]


def bounds(value):
    record(value, (), UNITS)
    result = {}
    for key, rule in value.items():
        record(rule, (), ("min", "max"))
        if not rule:
            raise ValueError("An output constraint needs a minimum or maximum")
        checks = {name: scalar(limit, 0, 1e15) for name, limit in rule.items()}
        if checks.get("min", 0) > checks.get("max", 1e15):
            raise ValueError("Constraint minimum exceeds maximum")
        result[key] = checks
    return result


def constraint_errors(values, checks):
    failures = []
    for name, rule in checks.items():
        value = values[name]
        if "min" in rule and value < rule["min"]:
            failures.append({"metric": name, "value": value, "min": rule["min"]})
        if "max" in rule and value > rule["max"]:
            failures.append({"metric": name, "value": value, "max": rule["max"]})
    return failures


def save_json(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, allow_nan=False, indent=2)
        stream.write("\n")


def run_job(_backend, _device, request):
    job = record(json.loads(request.read_bytes(), object_pairs_hook=unique_object),
                 ("schemaVersion", "world", "grid", "objective", "constraints"))
    integer(job["schemaVersion"], 1, 1)
    metric = job["objective"]
    if not isinstance(metric, str) or metric not in ("energyKWh", "deliveredM3"):
        raise ValueError("Choose energyKWh or deliveredM3 as the minimization objective")
    world = record(job["world"], ("schemaVersion", "tank", "pond", "controller", "stepSeconds", "periods"))
    baseline = {name: scalar(value, 0, CONTROLS[name])
                for name, value in record(world["controller"], CONTROLS).items()}
    periods = world["periods"]
    if not isinstance(periods, list) or not 1 <= len(periods) <= 256:
        raise ValueError("Expected 1 to 256 world periods")
    windows = sum(integer(record(period, ("steps", "tankInflowM3PerHour", "pondDemandGPerHour"),
                                 ("valveOpenFraction",))["steps"], 1, 10000) for period in periods)
    if windows > 10000:
        raise ValueError("World exceeds 10000 simulation steps")
    options = candidates(job["grid"], baseline, windows)
    constraints = bounds(job["constraints"])
    report = []
    best = None
    for index, controller in enumerate(options):
        entry = {"id": index, "controller": controller}
        report.append(entry)
        invalid = (controller["returnAboveMgL"] <= controller["boostBelowMgL"] or
                   controller["boostDemandM3PerHour"] <= controller["normalDemandM3PerHour"])
        if index and invalid:
            entry.update(status="invalid", reason="Feedback needs distinct ordered thresholds and demand rates")
            continue
        with TemporaryDirectory(dir=Path.cwd()) as temp:
            result = simulate({**world, "controller": controller}, Path(temp))
        values = {name: result[name] for name in UNITS}
        failures = constraint_errors(values, constraints)
        entry.update(status="infeasible" if failures else "feasible", metrics=values,
                     violations=failures, modelSha256=result["modelSha256"])
        if not failures and (best is None or values[metric] < best["metrics"][metric]):
            best = entry

    files = [request.name, "study.json"]
    if best is not None:
        selected = {**world, "controller": best["controller"]}
        save_json(Path("selected-world.json"), selected)
        result = simulate(selected, Path.cwd())
        if any(result[name] != value for name, value in best["metrics"].items()):
            raise RuntimeError("Selected design did not reproduce the search metrics")
        files.extend(["selected-world.json", *result["files"]])
    status = "selected" if best is not None else "infeasible"
    save_json(Path("study.json"), {"schemaVersion": 1, "method": "bounded-grid", "status": status,
                                  "objective": metric, "units": UNITS, "constraints": constraints,
                                  "selectedId": best["id"] if best is not None else None, "candidates": report})
    return {"status": status, "objective": metric, "candidateCount": len(report),
            "feasibleCount": sum(item["status"] == "feasible" for item in report),
            "baseline": report[0], "selected": best, "files": files}
