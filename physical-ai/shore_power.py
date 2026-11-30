"""Berth hotel loads and power allocation on a shared UTC clock."""

import csv
import json
import math
from pathlib import Path
import runpy
from typing import NamedTuple


grid = runpy.run_path(str(Path(__file__).with_name("physical_ai_power_grid.py")))
identifier, interval_clock, record, scalar, unique_object = (
    grid[name] for name in ("identifier", "interval_clock", "record", "scalar", "unique_object"))
MS_PER_HOUR = 3600000


class Call(NamedTuple):
    berth_start: int | None
    berth_end: int
    shore_start: int
    shore_end: int
    demand_kw: float
    shore_kw: float
    backup_capacity_kw: float


def integer(value, upper):
    if type(value) is not int or not 0 <= value <= upper:
        raise ValueError("Shore power needs bounded integer times")
    return value


def port_calls(service, equipment, horizon):
    record(service, ("maneuverMs", "calls"))
    maneuver = integer(service["maneuverMs"], horizon)
    service = service["calls"]
    if (not isinstance(service, list) or not 1 <= len(service) <= 512 or
            not isinstance(equipment, dict) or len(equipment) != len(service)):
        raise ValueError("Provide equipment for every berth service call")
    calls = {}
    for row in service:
        record(row, ("jobId", "arrivalMs", "startedMs", "finishedMs"))
        name = identifier(row["jobId"])
        if name in calls or name not in equipment:
            raise ValueError("Each shore-power call needs one distinct vessel configuration")
        spec = record(equipment[name], ("hotelLoadKW", "maxShoreKW", "onboardCapacityKW",
                                        "connectionSeconds", "disconnectionSeconds"))
        demand = scalar(spec["hotelLoadKW"], 0, 1e6)
        shore = min(demand, scalar(spec["maxShoreKW"], 0, 1e6))
        backup = scalar(spec["onboardCapacityKW"], 0, 1e6)
        connect = integer(spec["connectionSeconds"], horizon // 1000) * 1000
        disconnect = integer(spec["disconnectionSeconds"], horizon // 1000) * 1000
        arrival = integer(row["arrivalMs"], horizon)
        begin, finished = row["startedMs"], row["finishedMs"]
        if begin is None:
            if finished is not None:
                raise ValueError("A shore-power call cannot finish before it berths")
            calls[name] = Call(None, 0, 0, 0, demand, shore, backup)
            continue
        integer(begin, horizon)
        end = horizon if finished is None else integer(finished, horizon)
        if not arrival <= begin <= end or (finished is not None and begin == end):
            raise ValueError("Invalid berth service times for shore power")
        shore_start = min(end, begin + maneuver + connect)
        shore_end = max(shore_start, end - disconnect) if finished is not None else end
        calls[name] = Call(begin, end, shore_start, shore_end, demand, shore, backup)
    return calls


def simulate(calls, step_ms, steps, caps, path):
    horizon = steps * step_ms
    borders = set(range(0, horizon + 1, step_ms))
    for call in calls.values():
        if call.berth_start is not None:
            borders.update((call.berth_start, call.berth_end, call.shore_start, call.shore_end))
    times = sorted(borders)
    peaks, energy = [0.] * steps, [0.] * steps
    totals = {name: {"hotelKWh": 0., "shoreKWh": 0., "onboardKWh": 0., "unservedKWh": 0.} for name in calls}
    with path.open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("startOffsetMs", "durationMs", "jobId", "hotelKW", "shoreRequestedKW",
                         "shoreUsedKW", "onboardKW", "unservedKW"))
        for start, end in zip(times, times[1:]):
            slot = start // step_ms
            hours = (end - start) / MS_PER_HOUR
            active = [(name, call, call.shore_kw if call.shore_start <= start < call.shore_end else 0.)
                      for name, call in calls.items() if call.berth_start is not None and call.berth_start <= start < call.berth_end]
            requested = math.fsum(power for _, _, power in active)
            if requested > 1e6:
                raise ValueError("Aggregate shore power exceeds the grid profile contract")
            available = caps[slot] if caps is not None else requested
            share = min(1., available / requested) if requested else 0.
            peaks[slot] = max(peaks[slot], requested * 1000)
            for name, call, power in active:
                used = power * share
                onboard = min(call.backup_capacity_kw, call.demand_kw - used)
                unserved = max(0., call.demand_kw - used - onboard)
                result = totals[name]
                result["hotelKWh"] += call.demand_kw * hours
                result["shoreKWh"] += used * hours
                result["onboardKWh"] += onboard * hours
                result["unservedKWh"] += unserved * hours
                energy[slot] += used * hours
                writer.writerow((start, end - start, name, call.demand_kw, power, used, onboard, unserved))
    return totals, peaks, energy


def run_job(_backend, _device, request):
    job = record(json.loads(request.read_bytes(), object_pairs_hook=unique_object),
                 ("schemaVersion", "facilityId", "stationId", "startAt", "stepSeconds", "steps", "vessels", "service"),
                 ("availableGridW",))
    if type(job["schemaVersion"]) is not int or job["schemaVersion"] != 1:
        raise ValueError("Expected shore-power schema version 1")
    facility, station = identifier(job["facilityId"]), identifier(job["stationId"])
    stamps, hours = interval_clock(job)
    steps, step_seconds = len(stamps), job["stepSeconds"]
    step_ms = step_seconds * 1000
    calls = port_calls(job["service"], job["vessels"], steps * step_ms)
    caps = None
    if "availableGridW" in job:
        values = job["availableGridW"]
        if not isinstance(values, list) or len(values) != steps:
            raise ValueError("Shore supply must cover every electrical interval")
        caps = [scalar(value, 0, 1e9) / 1000 for value in values]
    timeline = "shore-power-timeline.csv"
    totals, peaks, energy = simulate(calls, step_ms, steps, caps, Path(timeline))
    overall = {key: math.fsum(row[key] for row in totals.values()) for key in
               ("hotelKWh", "shoreKWh", "onboardKWh", "unservedKWh")}
    supplied = math.fsum(overall[key] for key in ("shoreKWh", "onboardKWh", "unservedKWh"))
    residual = overall["hotelKWh"] - supplied
    if (not math.isclose(overall["hotelKWh"], supplied, rel_tol=1e-12, abs_tol=1e-7) or
            not math.isclose(math.fsum(energy), overall["shoreKWh"], rel_tol=1e-12, abs_tol=1e-8)):
        raise ValueError("Shore power energy did not balance")
    summary = {"schema": "panai.shore-power-result.v1", "facilityId": facility, "stationId": station,
               "startAt": job["startAt"], "stepSeconds": step_seconds, "steps": steps,
               "vessels": [{"jobId": name, "berthStartedMs": calls[name].berth_start, **totals[name]} for name in calls],
               "energyResidualKWh": residual, **overall}
    load = {"schema": "panai.electrical-load.v1", "sourceKind": "shore-power", "sourceId": facility,
            "startAt": job["startAt"], "horizonSeconds": steps * step_seconds}
    observed = {**load, "energyWh": math.fsum(energy) * 1000,
                "intervals": [[index * step_seconds, step_seconds, value / hours * 1000] for index, value in enumerate(energy)]}
    report, mean_file = "shore-power-summary.json", "shore-power-load.json"
    Path(report).write_text(json.dumps(summary, allow_nan=False, separators=(",", ":")), encoding="utf-8")
    Path(mean_file).write_text(json.dumps(observed, allow_nan=False, separators=(",", ":")), encoding="utf-8")
    files = [request.name, timeline, report, mean_file]
    if caps is None:
        reservation_file = "shore-power-reservation.json"
        reserve = {**load, "sourceKind": "shore-power-reservation", "energyWh": math.fsum(peaks) * hours,
                   "intervals": [[index * step_seconds, step_seconds, power] for index, power in enumerate(peaks)]}
        Path(reservation_file).write_text(json.dumps(reserve, allow_nan=False, separators=(",", ":")), encoding="utf-8")
        files.append(reservation_file)
    return {**summary, "files": files}
