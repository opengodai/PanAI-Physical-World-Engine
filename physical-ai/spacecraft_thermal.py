"""Lumped spacecraft thermal response to archived orbital illumination."""

import csv
import json
import math
from pathlib import Path
import re
import runpy


_common = runpy.run_path(str(Path(__file__).with_name("physical_ai_world.py")))
record, scalar, unique_object = (_common[key] for key in ("record", "scalar", "unique_object"))
STEFAN_BOLTZMANN = 5.670374419e-8


def integer(value, lower, upper):
    if type(value) is not int or not lower <= value <= upper:
        raise ValueError(f"Expected an integer in [{lower}, {upper}]")
    return value


def geometry(body):
    record(body, ("heatCapacityJK", "initialTemperatureK", "absorbingAreaM2", "solarAbsorptivity",
                  "radiatingAreaM2", "infraredEmissivity", "sinkTemperatureK", "internalHeatW"),
           ("otherEnvironmentHeatW",))
    capacity = scalar(body["heatCapacityJK"], 1., 1e10)
    temp = scalar(body["initialTemperatureK"], 3., 2000.)
    absorptive = scalar(body["absorbingAreaM2"], 0., 1e5) * scalar(body["solarAbsorptivity"], 0., 1.)
    coefficient = (STEFAN_BOLTZMANN * scalar(body["radiatingAreaM2"], .0001, 1e5)
                   * scalar(body["infraredEmissivity"], .001, 1.))
    sink = scalar(body["sinkTemperatureK"], 0., 2000.)
    internal = scalar(body["internalHeatW"], 0., 1e8)
    external = scalar(body.get("otherEnvironmentHeatW", 0.), 0., 1e8)
    return capacity, temp, absorptive, coefficient, sink, internal, external


def irradiation(value):
    record(value, ("periodSeconds", "lastDurationSeconds", "irradianceWPerM2"), ("startAt", "endAt"))
    period = integer(value["periodSeconds"], 1, 3600)
    last = integer(value["lastDurationSeconds"], 1, period)
    samples = value["irradianceWPerM2"]
    if (not isinstance(samples, list) or not 1 <= len(samples) <= 2600 or
            (len(samples) - 1) * period + last > 86400):
        raise ValueError("Thermal forcing is limited to 2600 intervals and one day")
    return [(last if i == len(samples) - 1 else period, scalar(sample, 0., 5000.))
            for i, sample in enumerate(samples)]


def thermostat_clock(config, initial):
    record(config, ("startAtOrBelowK", "stopAtOrAboveK", "ratedElectricalPowerW", "thermalEfficiency"), ("initialOn",))
    lower = scalar(config["startAtOrBelowK"], 3., 1999.9)
    upper = scalar(config["stopAtOrAboveK"], lower + .1, 2000.)
    rated = scalar(config["ratedElectricalPowerW"], .001, 1e8)
    efficiency = scalar(config["thermalEfficiency"], .001, 1.)
    preset = config.get("initialOn", False)
    if type(preset) is not bool:
        raise ValueError("Thermostat initialOn must be a boolean")
    return lower, upper, rated, efficiency, initial <= lower or (initial < upper and preset)


def solve(body, forcing, solve_ivp, thermostat=None, cutoff=math.inf):
    capacity, initial, absorbing, coefficient, sink, internal, external = geometry(body)
    temp, elapsed, solar_j, net_j, heater_j = initial, 0, 0., 0., 0.
    lower, upper, rated, efficiency, on = (thermostat_clock(thermostat, initial) if thermostat is not None
                                           else (0., 0., 0., 0., False))
    initial_on, events, cutoff_temperature = on, [], initial if cutoff == 0 else None
    demand_j = 0.
    source_j = math.fsum(irradiance * duration * absorbing for duration, irradiance in forcing)
    rows = [{"timeSeconds": 0, "temperatureK": initial, "irradianceWPerM2": None,
             "absorbedSolarJ": 0., "netRadiatedJ": 0., "heaterOn": on, "heaterElectricalJ": 0.,
             "heaterRequestedJ": 0., "heaterPowerAvailable": cutoff > 0.,
             "heatBalanceResidualJ": 0.}]
    for duration, irradiance in forcing:
        absorbed = absorbing * irradiance

        def derivative(_time, state):
            emission = coefficient * (state[0] ** 4 - sink ** 4)
            return ((absorbed + internal + external + power * efficiency - emission) / capacity, emission)

        def threshold(_time, state):
            return state[0] - (upper if on else lower)

        # Restart at flux edges and at detected thermostat events.
        end = elapsed + duration
        cursor = elapsed
        while cursor < end:
            requested = rated if on else 0.
            power = requested if cursor < cutoff else 0.
            edge = min(end, cutoff) if cursor < cutoff else end
            threshold.terminal, threshold.direction = True, 1 if on else -1
            result = solve_ivp(derivative, (cursor, edge), (temp, 0.), method="LSODA",
                               events=threshold if thermostat is not None else None, rtol=2e-9, atol=(1e-8, 1e-6))
            if not result.success or any(not 0. < t <= 2500. for t in result.y[0]):
                raise ValueError("Spacecraft thermal integration exceeded its physical range")
            completed = float(result.t[-1])
            temp, emitted = map(float, result.y[:, -1])
            net_j = math.fsum((net_j, emitted))
            heater_j = math.fsum((heater_j, power * (completed - cursor)))
            demand_j = math.fsum((demand_j, requested * (completed - cursor)))
            cursor = completed
            if cursor == cutoff:
                cutoff_temperature = temp
            if result.status == 1:
                on = not on
                events.append({"timeSeconds": cursor, "heaterOn": on, "temperatureK": temp})
                if len(events) > 2000:
                    raise ValueError("Thermostat exceeded the supported event count")
        elapsed = end
        solar_j = math.fsum((solar_j, absorbed * duration))
        residual = capacity * (temp - initial) - (solar_j + (internal + external) * elapsed + heater_j * efficiency - net_j)
        if not math.isclose(residual, 0., abs_tol=max(.002, (solar_j+abs(net_j))*2e-8)):
            raise RuntimeError("Spacecraft thermal energy balance did not close")
        rows.append({"timeSeconds": elapsed, "temperatureK": temp, "irradianceWPerM2": irradiance,
                     "absorbedSolarJ": solar_j, "netRadiatedJ": net_j, "heaterOn": on,
                     "heaterElectricalJ": heater_j, "heaterRequestedJ": demand_j,
                     "heaterPowerAvailable": elapsed < cutoff, "heatBalanceResidualJ": residual})
    if not math.isclose(solar_j, source_j, rel_tol=1e-11, abs_tol=1e-8):
        raise RuntimeError("Spacecraft absorbed solar energy did not match the forcing")
    return rows, {"storedHeatJ": capacity * (temp - initial), "internalHeatJ": internal * elapsed,
                  "otherEnvironmentHeatJ": external * elapsed, "heaterHeatJ": heater_j * efficiency}, initial_on, events, cutoff_temperature


def write_json(filename, value):
    Path(filename).write_text(json.dumps(value, allow_nan=False, indent=2) + "\n", encoding="utf-8")


def heater_load(asset, config, initial_on, events, duration, electrical_j):
    intervals = []
    start, active = 0., initial_on
    for event in [*events, {"timeSeconds": duration, "heaterOn": False}]:
        end = event["timeSeconds"]
        if end > start:
            intervals.append([start, end - start, config["ratedElectricalPowerW"] if active else 0.])
        start, active = end, event["heaterOn"]
    if not math.isclose(math.fsum(seconds * watts for _, seconds, watts in intervals),
                        electrical_j, rel_tol=1e-11, abs_tol=1e-7):
        raise RuntimeError("Heater energy and published electrical intervals disagree")
    return {"schema": "panai.spacecraft-heater-load.v1", "satelliteId": asset, "durationSeconds": duration,
            "heaterWh": electrical_j / 3600, "intervals": intervals}


def run_job(_backend, _device, request):
    from scipy.integrate import solve_ivp

    job = record(json.loads(request.read_bytes(), object_pairs_hook=unique_object),
                 ("schemaVersion", "satelliteId", "body", "forcing"), ("thermostat", "powerCutoff"))
    integer(job["schemaVersion"], 1, 1)
    asset = job["satelliteId"]
    if not isinstance(asset, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", asset):
        raise ValueError("Expected a stable satellite asset ID")
    forcing = irradiation(job["forcing"])
    if "thermostat" in job and not isinstance(job["thermostat"], dict):
        raise ValueError("Provide a thermostat configuration object")
    power = job.get("powerCutoff")
    limit = math.inf
    if "powerCutoff" in job:
        record(power, ("suppliedUntilSeconds", "termination", "expectedHeaterWh"))
        if "thermostat" not in job:
            raise ValueError("Power cutoff replay requires the original thermostat")
        limit = scalar(power["suppliedUntilSeconds"], 0., sum(seconds for seconds, _ in forcing))
    states, totals, initial_on, events, cutoff_temp = solve(job["body"], forcing, solve_ivp, job.get("thermostat"), limit)
    last = states[-1]
    temperatures = [row["temperatureK"] for row in states + events]
    if cutoff_temp is not None:
        temperatures.append(cutoff_temp)
    report = {"schema": "panai.spacecraft-thermal.v1", "satelliteId": asset,
              "model": "lumped-heat-capacity-and-radiation", "intervalCount": len(forcing),
              "stopSeconds": last["timeSeconds"], "initialTemperatureK": states[0]["temperatureK"],
              "finalTemperatureK": last["temperatureK"], "minimumTemperatureK": min(temperatures),
              "maximumTemperatureK": max(temperatures),
              "absorbedSolarJ": last["absorbedSolarJ"], "netRadiatedJ": last["netRadiatedJ"], **totals,
              "maximumHeatBalanceResidualJ": max(abs(row["heatBalanceResidualJ"]) for row in states)}
    for key in ("startAt", "endAt"):
        if key in job["forcing"]:
            report[key] = job["forcing"][key]
    with Path("spacecraft-thermal.csv").open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(last))
        writer.writeheader()
        writer.writerows(states)
    files = [request.name, "spacecraft-thermal.csv", "spacecraft-thermal-summary.json"]
    if "thermostat" in job:
        electrical = heater_load(asset, job["thermostat"], initial_on, events,
                                 last["timeSeconds"], last["heaterRequestedJ"])
        delivered = last["heaterElectricalJ"] / 3600
        report["thermostat"] = {"initialOn": initial_on, "finalOn": last["heaterOn"],
                                "eventCount": len(events), "heaterWh": delivered,
                                "requestedHeaterWh": electrical["heaterWh"],
                                "unservedHeaterWh": max(0., electrical["heaterWh"] - delivered)}
        write_json("spacecraft-thermostat-events.json", {"satelliteId": asset, "events": events})
        files.append("spacecraft-thermostat-events.json")
        if power is None:
            write_json("spacecraft-heater-load.json", electrical)
            files.append("spacecraft-heater-load.json")
        else:
            if not math.isclose(delivered, scalar(power["expectedHeaterWh"], 0., 1e12), rel_tol=1e-8, abs_tol=1e-6):
                raise RuntimeError("Replayed heater energy before cutoff differs from the archived delivery")
            report["powerCutoff"] = {**power, "temperatureK": cutoff_temp}
    write_json("spacecraft-thermal-summary.json", report)
    return {**report, "files": files}
