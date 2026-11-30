"""Well-mixed heat, water and CO₂ balance for an edible mushroom facility."""

import csv
from datetime import datetime, timedelta
import json
import math
from pathlib import Path
import re
import runpy


common = runpy.run_path(str(Path(__file__).with_name("physical_ai_world.py")))
record, scalar, unique = (common[key] for key in ("record", "scalar", "unique_object"))
barn = runpy.run_path(str(Path(__file__).with_name("physical_ai_barn_climate.py")))
advance = barn["advance"]
CP_AIR, LATENT_J_KG, DRY_AIR_KG_PER_MOL, CO2_GRAM_PER_MOL = (
    barn[key] for key in ("CP_AIR", "LATENT_J_KG", "DRY_AIR_KG_PER_MOL", "CO2_GRAM_PER_MOL"))
EDIBLE_SPECIES = ("oyster-mushroom", "wood-ear")


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
        raise ValueError("Facility and batch IDs must be stable ASCII identifiers")
    return value


def integer(value, lower, upper):
    if type(value) is not int or not lower <= value <= upper:
        raise ValueError(f"Expected an integer in [{lower}, {upper}]")
    return value


def integrate(initial, outdoor, conductance, source, capacity, seconds):
    x = conductance * seconds / capacity
    if x < 1e-4:
        change = (source + conductance * (outdoor - initial)) * seconds / capacity
        return (initial + change * (1 - x / 2 + x ** 2 / 6 - x ** 3 / 24),
                initial + change * (.5 - x / 6 + x ** 2 / 24 - x ** 3 / 120))
    return (advance(initial, outdoor, conductance, source, capacity, seconds),
            initial + (outdoor - initial + source / conductance) * (1. + math.expm1(-x) / x))


def condensation(temp, ratio, dry_air, capacity, saturated):
    saturation = saturated(temp)
    if ratio <= saturation:
        return temp, ratio, 0., 0.
    low, high = temp, min(65., temp + (ratio - saturation) * dry_air * LATENT_J_KG / capacity)
    for _ in range(48):
        mid = (low + high) / 2
        water = (ratio - saturated(mid)) * dry_air
        if capacity * (mid - temp) > water * LATENT_J_KG:
            high = mid
        else:
            low = mid
    adjusted = (low + high) / 2
    humidity = saturated(adjusted)
    water = (ratio - humidity) * dry_air
    release = water * LATENT_J_KG
    if water < 0 or not math.isclose(capacity * (adjusted - temp), release, abs_tol=1e-3, rel_tol=1e-8):
        raise ValueError("Condensation exceeds the room balance range")
    return adjusted, humidity, water, release


def batch_loads(raw, intervals):
    if not isinstance(raw, list) or len(raw) > 64:
        raise ValueError("Provide at most 64 independent edible batch load declarations")
    loads = []
    ids = set()
    for row in raw:
        record(row, ("id", "speciesId", "firstInterval", "endInterval",
                     "sensibleHeatW", "waterVaporKgHour", "co2KgHour"))
        name = identifier(row["id"])
        if name in ids or row["speciesId"] not in EDIBLE_SPECIES:
            raise ValueError("Provide unique batch IDs and supported edible species")
        ids.add(name)
        first = integer(row["firstInterval"], 0, intervals - 1)
        last = integer(row["endInterval"], first + 1, intervals)
        loads.append((name, first, last, scalar(row["sensibleHeatW"], 0, 1e7),
                      scalar(row["waterVaporKgHour"], 0, 1e4) / 3600,
                      scalar(row["co2KgHour"], 0, 1e4) * 1000 / (3600 * CO2_GRAM_PER_MOL)))
    return loads


def build_inputs(job, humid):
    envelope = record(job["envelope"], ("dryAirKg", "heatCapacityJK", "conductanceWK", "pressurePa"))
    air = scalar(envelope["dryAirKg"], 1, 1e7)
    capacity = scalar(envelope["heatCapacityJK"], air * CP_AIR, 1e13)
    walls = scalar(envelope["conductanceWK"], 0, 1e8)
    pressure = scalar(envelope["pressurePa"], 50000, 110000)

    def humidity(temp, relative):
        return humid("W", "T", temp + 273.15, "P", pressure, "R", relative)

    initial = record(job["initial"], ("temperatureC", "co2Ppm"), ("relativeHumidity", "humidityRatio"))
    if ("relativeHumidity" in initial) == ("humidityRatio" in initial):
        raise ValueError("Specify exactly one initial moisture representation")
    temp = scalar(initial["temperatureC"], -40, 65)
    vapor = (humidity(temp, scalar(initial["relativeHumidity"], 0, 1)) if "relativeHumidity" in initial else
             scalar(initial["humidityRatio"], 0., humidity(temp, 1.) + 1e-12))
    co2 = scalar(initial["co2Ppm"], 0, 100000)
    fan = record(job["fan"], ("dryAirDensityKgM3", "pressureRisePa", "efficiency"))
    watts_per_flow = scalar(fan["pressureRisePa"], .01, 10000) / (
        scalar(fan["dryAirDensityKgM3"], .4, 2.) * scalar(fan["efficiency"], .01, 1.))
    return air, capacity, walls, pressure, humidity, (temp, vapor, co2), watts_per_flow


def solve(job, humid):
    air, capacity, walls, pressure, humidity, state, watts_per_flow = build_inputs(job, humid)
    intervals = job["intervals"]
    if not isinstance(intervals, list) or not 1 <= len(intervals) <= 8760:
        raise ValueError("Provide 1 to 8760 room intervals")
    step = integer(job["stepSeconds"], 10, 3600)
    loads = batch_loads(job["batches"], len(intervals))
    allocation = job.get("availableFanW")
    if "availableFanW" in job:
        if not isinstance(allocation, list) or len(allocation) != len(intervals):
            raise ValueError("The fan supply must cover every interval")
        allocation = [scalar(value, 0, 1e9) for value in allocation]
    air_mol = air / DRY_AIR_KG_PER_MOL
    rows, load = [], []
    for index, period in enumerate(intervals):
        record(period, ("outdoorTemperatureC", "outdoorRelativeHumidity", "outdoorCO2Ppm", "fanDryAirKgS"),
               ("naturalDryAirKgS", "fanPowerLimitW", "sensibleEquipmentW", "solarGainW"))
        outside = scalar(period["outdoorTemperatureC"], -40, 65)
        outside_water = humidity(outside, scalar(period["outdoorRelativeHumidity"], 0, 1))
        outside_co2 = scalar(period["outdoorCO2Ppm"], 0, 100000)
        fan_flow = scalar(period["fanDryAirKgS"], 0, 1e4)
        demand = fan_flow * watts_per_flow
        actual_power = min(demand, scalar(period.get("fanPowerLimitW", demand), 0, 1e11))
        if allocation is not None:
            actual_power = min(actual_power, allocation[index])
        flow = scalar(period.get("naturalDryAirKgS", 0), 0, 1e4) + actual_power / watts_per_flow
        active = [row for row in loads if row[1] <= index < row[2]]
        equipment = math.fsum(row[3] for row in active) + scalar(period.get("sensibleEquipmentW", 0), -1e8, 1e8)
        solar = scalar(period.get("solarGainW", 0), 0., 2e8)
        heat = equipment + solar
        water = math.fsum(row[4] for row in active)
        co2 = math.fsum(row[5] for row in active)
        t0, w0, c0 = state
        conductance = walls + CP_AIR * flow
        flow_mol = flow / DRY_AIR_KG_PER_MOL
        predicted_t, mean_t = integrate(t0, outside, conductance, heat, capacity, step)
        scalar(predicted_t, -40, 65)
        predicted_w, mean_w = integrate(w0, outside_water, flow, water, air, step)
        end_co2, mean_co2 = integrate(c0, outside_co2, flow_mol, co2 * 1e6, air_mol, step)
        scalar(end_co2, 0, 100000)
        temp, ratio, condensed, latent = condensation(predicted_t, predicted_w, air, capacity, lambda t: humidity(t, 1.))
        relative = 1. if condensed else humid("R", "T", temp + 273.15, "P", pressure, "W", ratio)
        sensible_exchange = conductance * (outside - mean_t) * step
        water_exchange = flow * (outside_water - mean_w) * step
        co2_exchange = flow_mol * (outside_co2 - mean_co2) * step / 1e6
        stored_heat, net_heat = capacity * (temp - t0), heat * step + sensible_exchange + latent
        stored_water, net_water = air * (ratio - w0), water * step + water_exchange - condensed
        stored_co2, net_co2 = air_mol * (end_co2 - c0) / 1e6, co2 * step + co2_exchange
        if not all(math.isclose(stored, net, abs_tol=absolute, rel_tol=1e-8) for stored, net, absolute in (
                (stored_heat, net_heat, .02), (stored_water, net_water, 1e-8), (stored_co2, net_co2, 1e-8))):
            raise RuntimeError("Room heat, water or CO2 balance does not close")
        rows.append({"timeSeconds": (index + 1) * step, "temperatureC": temp, "relativeHumidity": relative,
                     "humidityRatio": ratio, "co2Ppm": end_co2, "batchIds": [row[0] for row in active],
                     "batchAndEquipmentHeatJ": equipment * step, "solarHeatJ": solar * step,
                     "ventilationAndWallHeatJ": sensible_exchange,
                     "condensationHeatJ": latent, "condensedKg": condensed, "sourceWaterKg": water * step,
                     "ventilatedWaterKg": water_exchange, "sourceCO2Mol": co2 * step,
                     "ventilatedCO2Mol": co2_exchange, "heatResidualJ": stored_heat - net_heat,
                     "waterResidualKg": stored_water - net_water, "co2ResidualMol": stored_co2 - net_co2, "fanDemandW": demand,
                     "fanUsedW": actual_power, "totalDryAirFlowKgS": flow})
        load.append([index * step, step, actual_power])
        state = temp, ratio, end_co2
    return rows, load


def json_file(name, value):
    Path(name).write_text(json.dumps(value, allow_nan=False, separators=(",", ":")) + "\n", encoding="utf-8")


def run_job(_backend, _device, request):
    from CoolProp.CoolProp import HAPropsSI

    job = record(json.loads(request.read_bytes(), object_pairs_hook=unique),
                 ("schemaVersion", "facilityId", "startAt", "stepSeconds", "envelope", "initial", "fan", "batches", "intervals"),
                 ("availableFanW",))
    integer(job["schemaVersion"], 1, 1)
    facility = identifier(job["facilityId"])
    start = job["startAt"]
    if not isinstance(start, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", start):
        raise ValueError("Room climate requires a whole-second UTC start")
    started = datetime.fromisoformat(start)
    rows, load = solve(job, HAPropsSI)
    duration = rows[-1]["timeSeconds"]
    finished = (started + timedelta(seconds=duration)).isoformat().replace("+00:00", "Z")
    watt_hours = math.fsum(watts * step / 3600 for _, step, watts in load)
    data = {"schema": "panai.electrical-load.v1", "sourceKind": "mushroom-room-ventilation", "sourceId": facility,
            "startAt": start, "horizonSeconds": duration, "energyWh": watt_hours, "intervals": load}
    report = {"schema": "panai.mushroom-room-result.v1", "facilityId": facility, "startAt": start,
              "stopSeconds": duration, "intervalCount": len(rows), "finalTemperatureC": rows[-1]["temperatureC"],
              "finalRelativeHumidity": rows[-1]["relativeHumidity"], "finalCO2Ppm": rows[-1]["co2Ppm"],
              "finalHumidityRatio": rows[-1]["humidityRatio"], "nextStartAt": finished,
              "condensedKg": math.fsum(row["condensedKg"] for row in rows), "ventilationEnergyWh": watt_hours,
              "unservedFanWh": math.fsum((row["fanDemandW"] - row["fanUsedW"]) * job["stepSeconds"] / 3600 for row in rows),
              "maximumHeatResidualJ": max(abs(row["heatResidualJ"]) for row in rows),
              "maximumWaterResidualKg": max(abs(row["waterResidualKg"]) for row in rows),
              "maximumCO2ResidualMol": max(abs(row["co2ResidualMol"]) for row in rows)}
    if "availableFanW" in job:
        allocated = math.fsum(job["availableFanW"]) * job["stepSeconds"] / 3600
        report["gridSupply"] = {"allocatedWh": allocated, "usedWh": watt_hours,
                                "unusedWh": max(0., allocated - watt_hours),
                                "curtailedSeconds": job["stepSeconds"] * sum(
                                    row["fanUsedW"] + 1e-9 < row["fanDemandW"] for row in rows)}
    csv_path = "mushroom-room.csv"
    with Path(csv_path).open("x", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows({**row, "batchIds": " ".join(row["batchIds"])} for row in rows)
    json_file("mushroom-room-summary.json", report)
    json_file("mushroom-room-ventilation-load.json", data)
    storage = {name: job["envelope"][name] for name in ("dryAirKg", "heatCapacityJK", "pressurePa")}
    state = {"schema": "panai.mushroom-room-state.v1", "facilityId": facility, "nextStartAt": finished, **storage,
             "temperatureC": rows[-1]["temperatureC"], "humidityRatio": rows[-1]["humidityRatio"],
             "co2Ppm": rows[-1]["co2Ppm"]}
    json_file("mushroom-room-state.json", state)
    json_file("mushroom-room-condensate.json", {
        "schema": "panai.mushroom-condensate.v1", "facilityId": facility, "startAt": start,
        "stepSeconds": job["stepSeconds"], "intervalKg": [row["condensedKg"] for row in rows],
        "totalKg": report["condensedKg"], "availability": "interval-end"})
    return {**report, "files": [request.name, csv_path, "mushroom-room-summary.json",
                                 "mushroom-room-ventilation-load.json", "mushroom-room-state.json",
                                 "mushroom-room-condensate.json"]}
