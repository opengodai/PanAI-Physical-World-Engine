"""Find the smallest feasible parallel count for a prescribed electrical load."""
from ast import literal_eval
import json
import math
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory

battery = runpy.run_path(str(Path(__file__).with_name("physical_ai_battery.py")))
record, scalar, integer, unique_object, load_plan, simulate = (
    battery[key] for key in ("record", "scalar", "integer", "unique_object", "load_plan", "simulate")
)
PACK_FIELDS = tuple(key for key in battery["PACK_FIELDS"] if key != "parallelCells")
VOLTAGE_EVENTS = {"Minimum voltage [V]", "Maximum voltage [V]", "PanAI bus undervoltage"}


def voltage_initial_event(error):
    names, separator, _ = str(error).removeprefix("Events ").partition(" are non-positive at initial conditions")
    if not separator:
        return False
    try:
        result = literal_eval(names)
    except (SyntaxError, ValueError):
        return False
    return isinstance(result, list) and bool(result) and all(name in VOLTAGE_EVENTS for name in result)


def save(path, content):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(content, stream, allow_nan=False, indent=2)
        stream.write("\n")


def run_job(_backend, _device, request):
    job = record(json.loads(request.read_bytes(), object_pairs_hook=unique_object),
                 ("schemaVersion", *PACK_FIELDS, "sampleSeconds", "periods", "parallelCandidates",
                  "minimumPackVoltageV"))
    config = {key: job[key] for key in ("schemaVersion", *PACK_FIELDS, "sampleSeconds", "periods")}
    allowed = job["parallelCandidates"]
    if not isinstance(allowed, list) or not 1 <= len(allowed) <= 16:
        raise ValueError("Choose 1 to 16 parallel-count candidates")
    candidates = sorted({integer(value, 1, 256) for value in allowed})
    schedule = load_plan({**config,"parallelCells":256})
    series = config["seriesCells"]
    minimum = scalar(job["minimumPackVoltageV"], 2.5*series, 4.2*series)
    samples = sum(count+1 for _,_,count in schedule)
    if samples * (len(candidates)+1) > 100000:
        raise ValueError("Battery sizing exceeds 100000 requested solver samples")
    max_watts = max(abs(watts) for _,watts,_ in schedule)
    from os import environ
    environ["PYBAMM_DISABLE_TELEMETRY"] = "true"
    from pybamm import SolverError

    tested = []
    selected = None
    for parallel in candidates:
        entry = {"parallelCells": parallel, "totalCells": series*parallel}
        tested.append(entry)
        if max_watts > 25 * series * parallel:
            entry["status"] = "outside-cell-model-power"
            continue
        spec = {**config, "parallelCells": parallel}
        with TemporaryDirectory(dir=Path.cwd()) as folder:
            try:
                result = simulate(spec, schedule, Path(folder), undervoltage=minimum/series)
            except SolverError as error:
                if not voltage_initial_event(error):
                    raise
                entry["status"] = "voltage-limit-at-step-start"
                continue
        entry.update(minimumVoltageV=result["minimumVoltageV"], stopSeconds=result["stopSeconds"],
                     servedDischargeWh=result["servedDischargeWh"], unservedDischargeWh=result["unservedDischargeWh"],
                     unacceptedChargeWh=result["unacceptedChargeWh"], termination=result["termination"])
        if (result["termination"] != "final time" or result["minimumVoltageV"] < minimum-1e-6 or
                not math.isclose(result["stopSeconds"], result["requestedSeconds"], rel_tol=0, abs_tol=1e-6)):
            entry["status"] = "voltage-limit"
            continue
        entry["status"] = "feasible"
        if selected is None:
            selected = entry

    files = [request.name, "battery-sizing.json"]
    if selected is not None:
        chosen = {**config, "parallelCells": selected["parallelCells"], "minimumPackVoltageV": minimum}
        save(Path("selected-battery.json"), chosen)
        result = simulate(chosen, schedule, Path.cwd(), undervoltage=minimum/series)
        if any(result[name] != selected[name] for name in ("termination", "stopSeconds", "minimumVoltageV")):
            raise RuntimeError("Selected battery did not reproduce its sizing results")
        files.extend(["selected-battery.json", *result["files"]])
    report = {"schema": "panai.battery-sizing.v1", "batteryId": config["batteryId"],
              "minimumPackVoltageV": minimum, "seriesCells": series,
              "status": "selected" if selected else "infeasible", "selected": selected, "candidates": tested}
    save(Path("battery-sizing.json"), report)
    return {"batteryId": config["batteryId"], "status": report["status"], "selected": selected,
            "candidateCount": len(tested), "feasibleCount": sum(row["status"]=="feasible" for row in tested),
            "files": files}
