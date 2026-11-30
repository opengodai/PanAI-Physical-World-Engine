"""Fixed-step FIFO charging with shared station power and a closed energy ledger."""

from collections import deque
import csv
from datetime import datetime
import json
import math
from pathlib import Path
import re
import runpy


validation = runpy.run_path(str(Path(__file__).with_name("physical_ai_world.py")))
record, scalar, unique_object = (validation[name] for name in ("record", "scalar", "unique_object"))


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
        raise ValueError("Expected a stable station or vehicle identifier")
    return value


def bounded_integer(value, minimum, maximum):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(f"Expected an integer from {minimum} through {maximum}")
    return value


def sessions_from(items):
    if not isinstance(items, list) or len(items) > 64:
        raise ValueError("Provide at most 64 charging sessions")
    sessions = {}
    for item in items:
        record(item, ("vehicleId", "arrivalMs", "requestedBatteryWh", "maxInputW"))
        name = identifier(item["vehicleId"])
        if name in sessions:
            raise ValueError(f"Vehicle {name} has multiple sessions")
        arrival = item["arrivalMs"]
        if arrival is not None:
            bounded_integer(arrival, 0, 604800000)
        requested = scalar(item["requestedBatteryWh"], 0, 1e6)
        sessions[name] = {**item, "requestedBatteryWh": requested, "limitW": scalar(item["maxInputW"], 1, 1e6),
                          "remainingWh": requested, "inputWh": 0., "startedMs": None, "endedMs": None}
    return sessions


def fair_power(limits, station_limit):
    """Divide power equally until a session hits its own rate limit."""
    assigned = {}
    remaining = station_limit
    ordered = sorted(limits, key=limits.get)
    for index, name in enumerate(ordered):
        power = min(limits[name], max(0., remaining) / (len(ordered) - index))
        assigned[name] = power
        remaining -= power
    return assigned


def charge(sessions, step, limits_by_tick, connectors, plug_limit, efficiency):
    observed = deque(sorted((session["arrivalMs"], name) for name, session in sessions.items()
                            if session["arrivalMs"] is not None and session["remainingWh"] > 0))
    waiting = deque()
    active = {}
    intervals = []
    peak_queue = 0
    elapsed_ms = step * 1000
    with Path("charging-power.csv").open("x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(("startSeconds", "durationSeconds", "inputsW", "occupiedConnectors", "waitingVehicles"))
        for tick, feeder_limit in enumerate(limits_by_tick):
            now = tick * elapsed_ms
            while observed and observed[0][0] <= now:
                _, name = observed.popleft()
                waiting.append(name)
            while waiting and len(active) < connectors:
                name = waiting.popleft()
                session = sessions[name]
                session["startedMs"] = now
                active[name] = session
            peak_queue = max(peak_queue, len(waiting))
            limits = {name: min(session["limitW"], plug_limit, session["remainingWh"] * 3600 / (efficiency * step))
                      for name, session in active.items()}
            assigned = fair_power(limits, feeder_limit)
            power = math.fsum(assigned.values())
            if power > feeder_limit + 1e-6:
                raise ValueError("Charging allocation exceeded the station power limit")
            writer.writerow((tick * step, step, power, len(active), len(waiting)))
            intervals.append([tick * step, step, power])
            for name, watts in assigned.items():
                session = active[name]
                supplied = watts * step / 3600
                session["inputWh"] += supplied
                session["remainingWh"] = max(0., session["remainingWh"] - supplied * efficiency)
                if session["remainingWh"] <= 1e-9:
                    session["endedMs"] = now + elapsed_ms
                    del active[name]
    return intervals, peak_queue


def session_outcomes(sessions, horizon_ms):
    outcomes = []
    for name, data in sessions.items():
        arrival, start, done = (data[key] for key in ("arrivalMs", "startedMs", "endedMs"))
        requested = data["requestedBatteryWh"]
        if arrival is None:
            status = "unconfirmed-arrival"
        elif arrival >= horizon_ms:
            status = "after-horizon"
        elif requested == 0:
            status = "no-recharge-needed"
        elif start is None:
            status = "waiting"
        else:
            status = "complete" if done is not None else "charging"
        wait_ms = start - arrival if start is not None else (horizon_ms - arrival if status == "waiting" else None)
        outcomes.append({"vehicleId": name, "status": status, "arrivalMs": arrival, "startedMs": start, "endedMs": done,
                         "waitMs": wait_ms, "requestedBatteryWh": requested, "inputWh": data["inputWh"],
                         "deliveredBatteryWh": requested - data["remainingWh"], "remainingBatteryWh": data["remainingWh"]})
    return outcomes


def run_job(backend, device, request):
    job = json.loads(request.read_bytes(), object_pairs_hook=unique_object)
    record(job, ("schemaVersion", "stationId", "startAt", "stepSeconds", "steps", "connectors",
                 "connectorPowerW", "stationPowerW", "efficiency"), ("sessions", "availableGridW"))
    if type(job["schemaVersion"]) is not int or job["schemaVersion"] != 1:
        raise ValueError("Expected charging-station schema version 1")
    station = identifier(job["stationId"])
    start = job["startAt"]
    if not isinstance(start, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", start):
        raise ValueError("Station startAt must be a UTC timestamp with whole seconds")
    datetime.fromisoformat(start)
    step = bounded_integer(job["stepSeconds"], 1, 3600)
    count = bounded_integer(job["steps"], 1, 256)
    horizon = step * count
    connectors = bounded_integer(job["connectors"], 1, 32)
    plug_limit = scalar(job["connectorPowerW"], 1, 1e6)
    feeder_limit = scalar(job["stationPowerW"], 1, 1e7)
    efficiency = scalar(job["efficiency"], .01, 1)
    supplied = job.get("availableGridW", [feeder_limit] * count)
    if not isinstance(supplied, list) or len(supplied) != count:
        raise ValueError("Supply replay requires one power cap per station step")
    limits = [min(feeder_limit, scalar(value, 0, 1e7)) for value in supplied]
    sessions = sessions_from(job.get("sessions", []))
    intervals, peak_queue = charge(sessions, step, limits, connectors, plug_limit, efficiency)
    outcomes = session_outcomes(sessions, horizon * 1000)
    input_wh = math.fsum(row[2] * step / 3600 for row in intervals)
    delivered_wh = math.fsum(row["deliveredBatteryWh"] for row in outcomes)
    if (not math.isclose(input_wh, math.fsum(row["inputWh"] for row in outcomes), rel_tol=1e-9, abs_tol=1e-7) or
            not math.isclose(input_wh * efficiency, delivered_wh, rel_tol=1e-9, abs_tol=1e-7)):
        raise ValueError("Charging station input and vehicle energy do not close")
    load = {"schema": "panai.electrical-load.v1", "sourceKind": "ev-charging", "sourceId": station,
            "startAt": start, "horizonSeconds": horizon, "energyWh": input_wh, "intervals": intervals}
    summary = {"schema": "panai.ev-charging-result.v1", "stationId": station, "startAt": start,
               "horizonSeconds": horizon, "peakInputW": max(row[2] for row in intervals),
               "peakWaitingVehicles": peak_queue, "inputWh": input_wh, "deliveredBatteryWh": delivered_wh,
               "unservedBatteryWh": math.fsum(row["remainingBatteryWh"] for row in outcomes),
               "sessions": outcomes}
    if "availableGridW" in job:
        budget = math.fsum(limits) * step / 3600
        summary.update(supplyBudgetWh=budget, unusedSupplyWh=max(0., budget - input_wh))
    Path("charging-electrical-load.json").write_text(json.dumps(load, allow_nan=False), encoding="utf-8")
    Path("charging-summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False), encoding="utf-8")
    return {**summary, "files": [request.name, "charging-summary.json", "charging-power.csv", "charging-electrical-load.json"]}
