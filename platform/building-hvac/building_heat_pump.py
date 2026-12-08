"""Hourly air-source heat-pump replay with manufacturer-style performance maps."""

from bisect import bisect_right
from collections import defaultdict
import csv
from datetime import datetime, timedelta, timezone
import json
import math
from pathlib import Path
import re


def record(value, required, optional=()):
    if not isinstance(value, dict) or not set(required) <= value.keys() <= set(required) | set(optional):
        raise ValueError(f"Expected fields {', '.join(required)} with optional fields {', '.join(optional)}")
    return value


def scalar(value, low, high):
    if type(value) not in (int, float) or not low <= value <= high:
        raise ValueError(f"Expected a number in [{low}, {high}]")
    return float(value)


METRICS = ("demandHeatingWh", "demandCoolingWh", "deliveredHeatingWh", "deliveredCoolingWh",
           "unservedHeatingWh", "unservedCoolingWh", "heatingElectricWh", "coolingElectricWh", "standbyElectricWh",
           "operatingElectricWh", "totalElectricWh")


def performance_curve(points):
    if not isinstance(points, list) or not 2 <= len(points) <= 48:
        raise ValueError("Heat pump performance requires 2 to 48 outdoor temperature points per mode")
    curve = []
    for point in points:
        record(point, ("outdoorC", "capacityW", "cop"))
        temperature = scalar(point["outdoorC"], -80, 80)
        if curve and temperature <= curve[-1][0]:
            raise ValueError("Heat pump performance temperatures must strictly increase")
        curve.append((temperature, scalar(point["capacityW"], .1, 1e7), scalar(point["cop"], 1, 20)))
    return tuple(zip(*curve))


def heat_pump_config(config, zones, weather, day_names):
    record(config, ("equipment", "zones"), ("electricalWindow", "powerLimits"))
    equipment = config["equipment"]
    assignments = config["zones"]
    if (not isinstance(equipment, dict) or not 1 <= len(equipment) <= 32 or not isinstance(assignments, dict) or
            assignments.keys() != zones.keys() or any(not isinstance(name, str) or name not in equipment for name in assignments.values())):
        raise ValueError("Heat pump equipment must be assigned to every selected IFC space")
    devices = {}
    for key, device in equipment.items():
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", key):
            raise ValueError("Invalid heat pump equipment ID")
        record(device, ("heating", "cooling", "minimumPartLoadRatio", "cyclingDegradation", "standbyW"))
        devices[key] = (performance_curve(device["heating"]), performance_curve(device["cooling"]),
                        scalar(device["minimumPartLoadRatio"], .01, 1),
                        scalar(device["cyclingDegradation"], 0, .8), scalar(device["standbyW"], 0, 1e5))
    window = config.get("electricalWindow")
    if "electricalWindow" not in config:
        if "powerLimits" in config:
            raise ValueError("Heat pump power limits require an electrical window")
        return {uid: devices[key] for uid, key in assignments.items()}, None
    if weather:
        record(window, ("startHour", "hours"))
        utc = datetime(weather["calendarYear"], 1, 1, tzinfo=timezone(timedelta(minutes=weather["utcOffsetMinutes"])))
        environment, limit = "ANNUAL", weather["hours"]
    else:
        record(window, ("designDay", "startAt", "startHour", "hours"))
        environment = window["designDay"]
        if not isinstance(environment, str) or environment.upper() not in day_names:
            raise ValueError("The electrical window must select a declared design day")
        base = window["startAt"]
        if not isinstance(base, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", base):
            raise ValueError("Design day startAt must be a UTC timestamp with whole seconds")
        utc = datetime.fromisoformat(base)
        environment, limit = environment.upper(), 24
    start, hours = window["startHour"], window["hours"]
    if type(start) is not int or type(hours) is not int or start < 0 or not 1 <= hours <= 128 or start + hours > limit:
        raise ValueError("Electrical window is outside its source period or exceeds 128 hours")
    start_at = (utc + timedelta(hours=start)).astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    limits = power_schedule(config["powerLimits"], hours) if "powerLimits" in config else None
    return {uid: devices[key] for uid, key in assignments.items()}, (environment, start, hours, start_at, limits)


def power_schedule(value, hours):
    if not isinstance(value, list) or not 1 <= len(value) <= hours:
        raise ValueError("Heat pump power limits require hourly blocks in the electrical window")
    limits = []
    for period in value:
        record(period, ("hours", "capW"))
        count = period["hours"]
        if type(count) is not int or not 1 <= count <= hours - len(limits):
            raise ValueError("A heat pump limit block extends beyond the electrical window")
        limits.extend([scalar(period["capW"], 0., 1e7)] * count)
    if len(limits) != hours:
        raise ValueError("Heat pump limits must cover every selected hour")
    return limits


def performance_at(curve, temperature):
    temperatures, capacities, cops = curve
    if not temperatures[0] <= temperature <= temperatures[-1]:
        return 0., 1.
    right = bisect_right(temperatures, temperature)
    if right == len(temperatures):
        return capacities[-1], cops[-1]
    left = right - 1
    fraction = (temperature - temperatures[left]) / (temperatures[right] - temperatures[left])
    return (capacities[left] + fraction * (capacities[right] - capacities[left]),
            cops[left] + fraction * (cops[right] - cops[left]))


def heat_pump_hour(device, temperature, heating_wh, cooling_wh, operating_wh):
    heat_curve, cool_curve, minimum_load, degradation, standby = device
    modes = [performance_at(curve, temperature) for curve in (heat_curve, cool_curve)]
    demands = (heating_wh, cooling_wh)
    requested = [demand / capacity if capacity else 0. for demand, (capacity, _) in zip(demands, modes)]
    duty = math.fsum(requested)
    allocation = max(1., duty)
    # Reversible equipment shares the hour; both modes run at the same normalized modulation.
    enabled = min(1., duty / minimum_load)
    part_load_factor = 1 - degradation * (1 - enabled)
    delivered, electric = [], []
    for (capacity, cop), demand in zip(modes, demands):
        served = demand / allocation if capacity else 0.
        delivered.append(served)
        electric.append(served / (cop * part_load_factor))
    standby_energy = standby * (1. - enabled)
    return (*demands, *delivered, *(want - gave for want, gave in zip(demands, delivered)),
            *electric, standby_energy, operating_wh, math.fsum((*electric, standby_energy, operating_wh)))


def limit_heat_pump_bus(entries, cap):
    compressor = math.fsum(row[6] + row[7] for row in entries)
    standby = math.fsum(row[8] for row in entries)
    compressor_scale = min(1., cap / compressor) if compressor else 1.
    remaining = max(0., cap - compressor * compressor_scale)
    standby_scale = min(1., remaining / standby) if standby else 1.
    bounded = []
    for row in entries:
        delivered = (row[2] * compressor_scale, row[3] * compressor_scale)
        electricity = (row[6] * compressor_scale, row[7] * compressor_scale, row[8] * standby_scale)
        bounded.append((*row[:2], *delivered, row[0] - delivered[0], row[1] - delivered[1],
                        *electricity, row[9], math.fsum((*electricity, row[9]))))
    supplied = math.fsum(value for row in bounded for value in row[6:9])
    if supplied > cap and not math.isclose(supplied, cap, rel_tol=1e-12, abs_tol=1e-9):
        raise RuntimeError("Heat pump hourly electrical cap did not close")
    return bounded


def write_heat_pump_results(devices, window, building, weather, hourly, expected_hours, clock_fields):
    totals = defaultdict(lambda: [0.] * len(METRICS))
    peaks = defaultdict(float)
    elapsed = defaultdict(int)
    electrical = []
    decision = []
    limits = window[4] if window else None
    with Path("building-hourly-heat-pump.csv").open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow((*clock_fields, "spaceGlobalId", "outdoorC", *METRICS))
        for environment, timestamp, zone_loads in hourly:
            hour_index = elapsed[environment]
            selected = window and environment == window[0] and window[1] <= hour_index < window[1] + window[2]
            outputs = [heat_pump_hour(devices[uid], temperature, heating, cooling, operating)
                       for uid, temperature, heating, cooling, operating in zone_loads]
            if selected and limits is not None:
                cap = limits[hour_index - window[1]]
                outputs = limit_heat_pump_bus(outputs, cap)
                decision.append({"capW": cap, "heatPumpElectricWh": math.fsum(value for row in outputs for value in row[6:9]),
                                 "unservedHeatingWh": math.fsum(row[4] for row in outputs),
                                 "deliveredHeatingWh": math.fsum(row[2] for row in outputs)})
            for (uid, temperature, _, _, _), result in zip(zone_loads, outputs, strict=True):
                writer.writerow((*timestamp, uid, temperature, *result))
                for i, value in enumerate(result):
                    totals[environment][i] += value
            watts = math.fsum(row[-1] for row in outputs)
            peaks[environment] = max(peaks[environment], watts)
            if selected:
                electrical.append([(hour_index - window[1]) * 3600, 3600, watts])
            elapsed[environment] += 1
    if sum(elapsed.values()) != expected_hours:
        raise ValueError("Heat pump output does not match the building load clock")
    summary = []
    for environment, totals_wh in totals.items():
        period = {"calendarYear": weather["calendarYear"]} if weather else {"designDay": environment}
        summary.append({**period, **dict(zip(METRICS, totals_wh)), "peakHourlyElectricW": peaks[environment]})
    files = ["building-hourly-heat-pump.csv"]
    if window:
        if len(electrical) != window[2]:
            raise ValueError("The heat pump result does not cover its requested electrical window")
        load = {"schema": "panai.electrical-load.v1", "sourceKind": "building-heat-pump", "sourceId": building,
                "startAt": window[3], "horizonSeconds": len(electrical) * 3600,
                "energyWh": math.fsum(row[2] for row in electrical), "intervals": electrical}
        Path("building-electrical-load.json").write_text(json.dumps(load, allow_nan=False), encoding="utf-8")
        files.append("building-electrical-load.json")
    if limits is not None:
        values = {"unserved-heating": math.fsum(row["unservedHeatingWh"] for row in decision),
                  "delivered-heating": math.fsum(row["deliveredHeatingWh"] for row in decision),
                  "heat-pump-electricity": math.fsum(row["heatPumpElectricWh"] for row in decision),
                  "heat-pump-peak": max(row["heatPumpElectricWh"] for row in decision)}
        report = {"schema": "panai.decision-metrics.v1", "startAt": window[3], "horizonSeconds": len(decision) * 3600,
                  "targets": {building: values}}
        for filename, value in (("building-decision.json", report), ("building-dispatch-hours.json", decision)):
            Path(filename).write_text(json.dumps(value, allow_nan=False), encoding="utf-8")
            files.append(filename)
    return summary, files
