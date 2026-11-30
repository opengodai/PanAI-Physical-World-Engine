"""Single-zone barn heat and moisture balance with cohort-dependent internal gains."""
import csv
from datetime import datetime, timedelta
import json
import math
from pathlib import Path
import re
import runpy


validation = runpy.run_path(str(Path(__file__).with_name("physical_ai_world.py")))
record, scalar, unique_object = (validation[k] for k in ("record", "scalar", "unique_object"))
CP_AIR = 1006.
LATENT_J_KG = 2.45e6
DRY_AIR_KG_PER_MOL = .02896546
CO2_GRAM_PER_MOL = 44.0095


def advance(initial, outside, conductance, source, capacity, seconds):
    if conductance == 0.:
        return initial + source * seconds / capacity
    change = -math.expm1(-conductance * seconds / capacity)
    return initial + (outside - initial + source / conductance) * change


def run_job(_backend, _device, request):
    from CoolProp.CoolProp import HAPropsSI

    job = record(json.loads(request.read_bytes(), object_pairs_hook=unique_object),
                 ("schemaVersion", "barnId", "stepSeconds", "envelope", "initial", "weather",
                  "animalLoad", "occupancy", "limits"), ("ventilationPower", "gridSupply", "airQuality", "startAt"))
    step = job["stepSeconds"]
    if type(job["schemaVersion"]) is not int or job["schemaVersion"] != 1:
        raise ValueError("Expected barn climate schema version 1")
    if type(step) is not int or not 60 <= step <= 3600 or 86400 % step:
        raise ValueError("Barn step must divide the day and last 60 to 3600 seconds")
    weather = job["weather"]
    if not isinstance(weather, list) or not 1 <= len(weather) <= 256:
        raise ValueError("Provide up to 256 consecutive weather intervals")
    gain = record(job["animalLoad"], ("groupId", "sensibleWPerKg", "moistureKgPerKgHour"))
    sensible_factor = scalar(gain["sensibleWPerKg"], 0, 100)
    moisture_factor = scalar(gain["moistureKgPerKgHour"], 0, .1) / 3600
    occupancy = record(job["occupancy"], ("groupId", "speciesId", "firstDay", "days"), ("dayStartSeconds",))
    phase = occupancy.get("dayStartSeconds", 0)
    if type(phase) is not int or not 0 <= phase < 86400 or phase % step:
        raise ValueError("Barn occupancy offset must align to the climate time step")
    if occupancy["groupId"] != gain["groupId"] or not isinstance(occupancy["days"], list) or (
            len(occupancy["days"]) != math.ceil((phase + len(weather) * step) / 86400)):
        raise ValueError("Barn occupancy must cover the entire clock for the declared group")
    envelope = record(job["envelope"], ("dryAirKg", "heatCapacityJK", "conductanceWK", "pressurePa"))
    air = scalar(envelope["dryAirKg"], 1, 1e7)
    capacity = scalar(envelope["heatCapacityJK"], air * CP_AIR, 1e13)
    walls = scalar(envelope["conductanceWK"], 0, 1e8)
    pressure = scalar(envelope["pressurePa"], 50000, 110000)
    initial = record(job["initial"], ("temperatureC",), ("relativeHumidity", "humidityRatio", "co2Ppm"))
    if ("relativeHumidity" in initial) == ("humidityRatio" in initial):
        raise ValueError("Barn initial state requires exactly one moisture representation")
    temp = scalar(initial["temperatureC"], -60, 80)

    def humidity(temperature, relative):
        return HAPropsSI("W", "T", temperature + 273.15, "P", pressure, "R", relative)

    vapor = (humidity(temp, scalar(initial["relativeHumidity"], 0, 1)) if "relativeHumidity" in initial else
             scalar(initial["humidityRatio"], 0, humidity(temp, 1) + 1e-12))
    limits = record(job["limits"], ("maximumTemperatureC", "maximumRelativeHumidity"))
    max_temp = scalar(limits["maximumTemperatureC"], -40, 65)
    max_relative = scalar(limits["maximumRelativeHumidity"], 0, 1)
    if type(occupancy["firstDay"]) is not int or not 1 <= occupancy["firstDay"] <= 3650:
        raise ValueError("Barn occupancy needs a positive cohort day")
    fan_factor, start_at, intervals = 0., job.get("startAt"), []
    if "ventilationPower" in job:
        power = record(job["ventilationPower"], ("startAt", "dryAirDensityKgM3", "pressureRisePa", "efficiency"))
        if start_at is not None and start_at != power["startAt"]:
            raise ValueError("Barn and ventilation power must use the same UTC start")
        start_at = power["startAt"]
        fan_factor = scalar(power["pressureRisePa"], 0, 1e4) / (
            scalar(power["efficiency"], .01, 1) * scalar(power["dryAirDensityKgM3"], .4, 2))
    if start_at is not None or "ventilationPower" in job or "startAt" in job:
        if not isinstance(start_at, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", start_at):
            raise ValueError("Barn clock requires a whole-second UTC start")
        finish_at = (datetime.fromisoformat(start_at) + timedelta(seconds=step * len(weather))).isoformat(
            timespec="seconds").replace("+00:00", "Z")
    supplies, fan_model = None, None
    if "gridSupply" in job:
        supply = record(job["gridSupply"], ("availableW", "fanModel"))
        fan_model = supply["fanModel"]
        if "ventilationPower" not in job or fan_model not in ("constant-pressure", "fan-affinity"):
            raise ValueError("Barn supply requires fan power and a supported fan model")
        if not isinstance(supply["availableW"], list) or len(supply["availableW"]) != len(weather):
            raise ValueError("Barn fan allocation must cover every weather interval")
        supplies = [scalar(value, 0, 1e9) for value in supply["availableW"]]
    peak_temp = peak_rh = -math.inf
    condensed_total = 0.
    exceed_temp = exceed_rh = 0
    curtailed, demanded_wh, planned_air_kg, used_air_kg = 0, 0., 0., 0.
    co2, co2_peak, co2_exceeded = None, 0., 0
    if "airQuality" in job:
        quality = record(job["airQuality"], ("animalCO2GramPerKgHour", "maximumCO2Ppm"), ("initialCO2Ppm",))
        if ("co2Ppm" in initial) == ("initialCO2Ppm" in quality):
            raise ValueError("Provide the barn CO2 initial state once")
        co2 = scalar(initial.get("co2Ppm", quality.get("initialCO2Ppm")), 0, 100000)
        emission = scalar(quality["animalCO2GramPerKgHour"], 0, 100) * 1e6 / (CO2_GRAM_PER_MOL * 3600)
        co2_limit = scalar(quality["maximumCO2Ppm"], 0, 100000)
    elif "co2Ppm" in initial:
        raise ValueError("Barn CO2 initial state requires air-quality inputs")
    with Path("barn-climate.csv").open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        header = ("elapsedSeconds", "cohortDay", "headCount", "biomassKg", "animalHeatW",
                         "animalVaporKgHour", "temperatureC", "relativeHumidity", "humidityRatio",
                         "condensedKg", "freshAirKgPerSecond", "plannedFanAirKgPerSecond",
                         "usedFanAirKgPerSecond", "fanDemandW", "fanUsedW")
        writer.writerow(header + (("co2Ppm",) if co2 is not None else ()))
        for index, condition in enumerate(weather):
            record(condition, ("outdoorC", "outdoorRH", "airChangesPerHour", "solarW"),
                   ("naturalAirChangesPerHour", "outdoorCO2Ppm"))
            outside = scalar(condition["outdoorC"], -40, 65)
            ambient = humidity(outside, scalar(condition["outdoorRH"], 0, 1))
            planned_flow = air * scalar(condition["airChangesPerHour"], 0, 200) / 3600
            natural_flow = air * scalar(condition.get("naturalAirChangesPerHour", 0), 0, 200) / 3600
            wanted = scalar(planned_flow * fan_factor, 0, 1e9)
            used = wanted
            actual_flow = planned_flow
            if supplies is not None and supplies[index] < wanted:
                used = supplies[index]
                ratio = used / wanted
                actual_flow *= math.cbrt(ratio) if fan_model == "fan-affinity" else ratio
                curtailed += step
            flow = natural_flow + actual_flow
            demanded_wh += wanted * step / 3600
            planned_air_kg += planned_flow * step
            used_air_kg += actual_flow * step
            if "ventilationPower" in job:
                intervals.append([index * step, step, used])
            solar = scalar(condition["solarW"], 0, 1e8)
            day = (phase + index * step) // 86400
            count, biomass = occupancy["days"][day]
            if type(count) is not int or not 0 <= count <= 1000000:
                raise ValueError("Invalid barn occupancy count")
            biomass = scalar(biomass, 0, 3e9)
            if bool(count) != bool(biomass):
                raise ValueError("Barn head count and biomass disagree")
            heat, moisture = biomass * sensible_factor, biomass * moisture_factor
            if co2 is not None:
                outdoor_co2 = scalar(condition.get("outdoorCO2Ppm"), 0, 100000)
                co2 = advance(co2, outdoor_co2, flow / DRY_AIR_KG_PER_MOL,
                              emission * biomass, air / DRY_AIR_KG_PER_MOL, step)
                scalar(co2, 0, 100000)
                co2_peak = max(co2_peak, co2)
                co2_exceeded += step if co2 > co2_limit else 0
            new_temp = advance(temp, outside, walls + CP_AIR * flow, heat + solar, capacity, step)
            new_vapor = advance(vapor, ambient, flow, moisture, air, step)
            scalar(new_temp, -60, 80)
            saturation = humidity(new_temp, 1)
            condensed = 0.
            if new_vapor > saturation:
                # Final-bin condensation preserves sensible energy plus released latent heat.
                low, high = new_temp, min(80., new_temp + (new_vapor - saturation) * air * LATENT_J_KG / capacity)
                for _ in range(40):
                    mid = (low + high) / 2
                    residual = capacity * (mid - new_temp) - air * (new_vapor - humidity(mid, 1)) * LATENT_J_KG
                    if residual > 0:
                        high = mid
                    else:
                        low = mid
                temp = (low + high) / 2
                vapor = humidity(temp, 1)
                condensed = (new_vapor - vapor) * air
                if not math.isclose(capacity * (temp - new_temp), condensed * LATENT_J_KG, rel_tol=1e-8, abs_tol=1e-3):
                    raise ValueError("Barn condensation exceeded the heat and moisture solver range")
                relative = 1.
            else:
                temp, vapor = new_temp, new_vapor
                relative = HAPropsSI("R", "T", temp + 273.15, "P", pressure, "W", vapor)
            peak_temp = max(peak_temp, temp)
            peak_rh = max(peak_rh, relative)
            condensed_total += condensed
            exceed_temp += step if temp > max_temp else 0
            exceed_rh += step if relative > max_relative else 0
            row = ((index + 1) * step, occupancy["firstDay"] + day, count, biomass, heat, moisture * 3600,
                   temp, relative, vapor, condensed, flow, planned_flow, actual_flow, wanted, used)
            writer.writerow(row + ((co2,) if co2 is not None else ()))
    summary = {"schema": "panai.barn-climate-result.v1", "barnId": job["barnId"], "groupId": gain["groupId"],
               "speciesId": occupancy["speciesId"], "stepSeconds": step, "steps": len(weather),
               "peakTemperatureC": peak_temp, "peakRelativeHumidity": peak_rh, "temperatureExceededSeconds": exceed_temp,
               "humidityExceededSeconds": exceed_rh, "condensedKg": condensed_total,
               "finalTemperatureC": temp, "finalRelativeHumidity": relative}
    files = [request.name, "barn-climate.csv", "barn-climate-summary.json"]
    if start_at:
        state = {"schema": "panai.barn-state.v1", "barnId": job["barnId"], "nextStartAt": finish_at,
                 "dryAirKg": air, "pressurePa": pressure, "heatCapacityJK": capacity,
                 "temperatureC": temp, "humidityRatio": vapor, "co2Ppm": co2}
        Path("barn-state.json").write_text(json.dumps(state, allow_nan=False), encoding="utf-8")
        files.append("barn-state.json")
    if co2 is not None:
        summary["airQuality"] = {"peakCO2Ppm": co2_peak, "finalCO2Ppm": co2,
                                 "co2ExceededSeconds": co2_exceeded, "maximumCO2Ppm": co2_limit}
    if intervals:
        energy = math.fsum(row[2] for row in intervals) * step / 3600
        load = {"schema": "panai.electrical-load.v1", "sourceKind": "barn-ventilation", "sourceId": job["barnId"],
                "startAt": start_at, "horizonSeconds": len(weather) * step, "energyWh": energy, "intervals": intervals}
        Path("barn-ventilation-load.json").write_text(json.dumps(load, allow_nan=False), encoding="utf-8")
        summary["ventilationEnergyWh"] = energy
        files.append("barn-ventilation-load.json")
        if supplies is not None:
            summary["gridSupply"] = {"fanModel": fan_model, "curtailedSeconds": curtailed,
                "demandWh": demanded_wh, "usedWh": energy, "availableWh": math.fsum(supplies) * step / 3600,
                "plannedFanAirKg": planned_air_kg, "deliveredFanAirKg": used_air_kg}
    Path("barn-climate-summary.json").write_text(json.dumps(summary, allow_nan=False), encoding="utf-8")
    return {**summary, "files": files}
