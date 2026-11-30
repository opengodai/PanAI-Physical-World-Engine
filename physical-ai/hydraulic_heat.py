"""Evaluate CoolProp heat exchange over native EPANET outlet service intervals."""

from datetime import datetime, timedelta
import json
import math
from pathlib import Path
import re
import runpy


validation = runpy.run_path(str(Path(__file__).with_name("physical_ai_world.py")))
record, scalar, unique_object = (validation[key] for key in ("record", "scalar", "unique_object"))
exchanger = runpy.run_path(str(Path(__file__).with_name("physical_ai_heat_exchanger.py")))
Stream, solve = (exchanger[key] for key in ("Stream", "solve"))
PA_PER_METRE_OF_HYDRAULIC_WATER = 1000 * 9.80665


def identity(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
        raise ValueError("Process heat delivery requires named equipment and hydraulic outlets")
    return value


def utc(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", value):
        raise ValueError("Process heat delivery needs a whole-second UTC origin")
    return datetime.fromisoformat(value)


def interval(row, cursor, horizon):
    if not isinstance(row, list) or len(row) != 5:
        raise ValueError("Expected a complete process outlet interval")
    offset, duration, active, head, volume = row
    if (type(offset) is not int or offset != cursor or type(duration) is not int or
            not 1 <= duration <= horizon - cursor):
        raise ValueError("Process outlet intervals must be contiguous and time-ordered")
    active, head, volume = scalar(active, 0, duration), scalar(head, -1e4, 1e4), scalar(volume, 0, 1e10)
    if volume and not active:
        raise ValueError("Delivered process water requires positive hydraulic service time")
    return duration, active, head, volume


def exchange(water, other, side, specification):
    hot, cold = (water, other) if side == "hot" else (other, water)
    counterflow = specification["arrangement"] == "counterflow"
    watts, _, profile, _ = solve(hot, cold, specification, counterflow)
    _, hot_h, cold_h, hot_t, cold_t = profile
    cold_index = 0 if counterflow else -1
    hot_out = hot.state(hot_t[-1], hot_h[-1])
    cold_out = cold.state(cold_t[cold_index], cold_h[cold_index])
    lost = hot.flow * (hot.inlet_h - hot.enthalpy(hot_out["temperatureK"]))
    gained = cold.flow * (cold.enthalpy(cold_out["temperatureK"]) - cold.inlet_h)
    if any(not math.isclose(value, watts, rel_tol=2e-6, abs_tol=1e-4) for value in (lost, gained)):
        raise RuntimeError("Native exchanger outlets did not close the hydraulic process heat balance")
    return watts, lost - gained, hot_out, cold_out


def run_job(_backend, _device, request):
    from CoolProp.CoolProp import PropsSI

    job = record(json.loads(request.read_bytes(), object_pairs_hook=unique_object),
                 ("schemaVersion", "exchangerId", "hydraulicSide", "waterInletK", "referencePressurePa",
                  "minimumPressurePa", "minimumMassFlowKgS", "arrangement", "uaWPerK", "otherSide", "processFlow"))
    if type(job["schemaVersion"]) is not int or job["schemaVersion"] != 1:
        raise ValueError("Expected hydraulic process heat schema version 1")
    equipment = identity(job["exchangerId"])
    side = job["hydraulicSide"]
    if side not in ("hot", "cold") or job["arrangement"] not in ("counterflow", "parallel"):
        raise ValueError("Select the hydraulic inlet side and heat-exchanger arrangement")
    scalar(job["uaWPerK"], .01, 1e7)
    inlet = scalar(job["waterInletK"], 274, 650)
    pressure_reference = scalar(job["referencePressurePa"], 50000, 200000)
    pressure_limit = scalar(job["minimumPressurePa"], 50000, 1e7)
    flow_limit = scalar(job["minimumMassFlowKgS"], .001, 1000)
    other = Stream(job["otherSide"], PropsSI)
    flow = record(job["processFlow"], ("networkId", "junctionId", "startAt", "durationSeconds", "intervals"))
    upstream, junction = identity(flow["networkId"]), identity(flow["junctionId"])
    start = utc(flow["startAt"])
    duration, intervals = flow["durationSeconds"], flow["intervals"]
    if (type(duration) is not int or not 1 <= duration <= 366 * 86400 or
            not isinstance(intervals, list) or not 1 <= len(intervals) <= 512):
        raise ValueError("Hydraulic process heat supports up to 512 complete native intervals")
    rows, cache = [], {}
    cursor = 0
    for raw in intervals:
        seconds, active, head, volume = interval(raw, cursor, duration)
        pressure = pressure_reference + PA_PER_METRE_OF_HYDRAULIC_WATER * head
        row = {"offsetSeconds": cursor, "durationSeconds": seconds, "hydraulicServiceSeconds": active,
               "volumeM3": volume, "pressurePa": pressure, "serviceSeconds": 0., "massFlowKgS": None if volume else 0.,
               "usefulHeatJ": 0., "energyResidualJ": 0.}
        cursor += seconds
        if not volume:
            row["status"] = "no-flow"
        elif pressure < pressure_limit:
            row["status"] = "pressure-low"
        else:
            scalar(pressure, 50000, 1e7)
            density = float(PropsSI("Dmass", "P", pressure, "T", inlet, "Water"))
            mass_flow = density * volume / active
            row["massFlowKgS"] = mass_flow
            if mass_flow < flow_limit:
                row["status"] = "flow-low"
            else:
                key = pressure, mass_flow
                if key not in cache:
                    water = Stream({"fluid": "water", "inletK": inlet, "pressurePa": pressure,
                                    "massFlowKgS": mass_flow}, PropsSI)
                    cache[key] = exchange(water, other, side, job)
                watts, residual, hot_out, cold_out = cache[key]
                row.update(status="served", serviceSeconds=active, dutyW=watts, usefulHeatJ=watts * active,
                           energyResidualJ=residual * active, hotOutlet=hot_out, coldOutlet=cold_out)
        rows.append(row)
    if cursor != duration:
        raise ValueError("Process flow does not cover the requested duration")
    served = [row for row in rows if row["status"] == "served"]
    accepted_volume = math.fsum(row["volumeM3"] for row in served)
    raw_volume = math.fsum(row["volumeM3"] for row in rows)
    summary = {"schema": "panai.hydraulic-heat-result.v1", "exchangerId": equipment, "networkId": upstream,
               "junctionId": junction, "startAt": flow["startAt"],
               "endAt": (start + timedelta(seconds=duration)).isoformat().replace("+00:00", "Z"),
               "durationSeconds": duration, "acceptedVolumeM3": accepted_volume,
               "rejectedVolumeM3": raw_volume - accepted_volume, "hydraulicVolumeM3": raw_volume,
               "serviceSeconds": math.fsum(row["serviceSeconds"] for row in served),
               "usefulHeatJ": math.fsum(row["usefulHeatJ"] for row in served),
               "thermalEnergyBalanceErrorJ": math.fsum(row["energyResidualJ"] for row in served)}
    filename = "hydraulic-heat-result.json"
    Path(filename).write_text(json.dumps({**summary, "intervals": rows}, allow_nan=False, separators=(",", ":")),
                              encoding="utf-8")
    return {**summary, "files": [request.name, filename]}
