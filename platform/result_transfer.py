"""Typed transformations between native solver results and job inputs."""
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
import math
import re


def record(value, fields, optional=()):
    if not isinstance(value, dict) or not set(fields) <= value.keys() <= set(fields) | set(optional):
        raise ValueError(f"Expected fields {', '.join(fields)}")
    return value


def integer(value, lower, upper):
    if type(value) is not int or not lower <= value <= upper:
        raise ValueError("Invalid integer in result transfer")
    return value


def decimal(value, lower, upper):
    if type(value) not in (int, float) or not lower <= value <= upper:
        raise ValueError("Invalid quantity in result transfer")
    return Decimal(str(value))


def fixed_grams(kilograms):
    return int((kilograms * 1000).to_integral_value(rounding=ROUND_HALF_UP))


def immesh_to_gazebo_config(parameters, target):
    record(parameters, ())
    record(target, ("schemaVersion", "assetId", "modelId", "frameId", "meshFrameId", "meshToWorld", "scene"))
    return ()


def immesh_to_gazebo_transfer(source, target, parameters):
    immesh_to_gazebo_config(parameters, target)
    record(source, ("schema", "assetId", "frameId", "engine", "vertices", "triangles", "meshFile"))
    if (source["schema"] != "panai.immesh-mesh.v1" or source["engine"] != "ImMesh"
            or source["assetId"] != target["assetId"] or source["frameId"] != target["meshFrameId"]
            or source["meshFile"] != "immesh-mesh.ply"):
        raise ValueError("The archived ImMesh mesh does not match the requested asset and mesh frame")
    integer(source["vertices"], 3, 500_000)
    integer(source["triangles"], 1, 2_000_000)
    return dict(target), {"meshFrameId": source["frameId"], "vertices": source["vertices"],
                          "triangles": source["triangles"]}


def gazebo_mesh_to_gaussian_config(parameters, target):
    record(parameters, ())
    record(target, ("schemaVersion", "assetId", "modelId", "frameId", "sourceFile", "sourceSha256",
                    "gaussianToWorld", "camera"))
    return ()


def gazebo_mesh_to_gaussian_transfer(source, target, parameters):
    gazebo_mesh_to_gaussian_config(parameters, target)
    if (source.get("schema") != "panai.gazebo-static-mesh.v1" or source.get("assetId") != target["assetId"]
            or source.get("frameId") != target["frameId"] or source.get("sourceMeshFile") != "collision-source.ply"):
        raise ValueError("The Gazebo scene and Gaussian camera must refer to the same world frame and asset")
    transform = record(source.get("meshToWorld"), ("positionM", "orientationXyzw"))
    return {**target, "rigidObservation": {"meshToWorld": transform}}, {"frameId": source["frameId"]}


def cosmos_world_config(parameters, target):
    record(parameters, ())
    record(target, ("schemaVersion", "prompt"), ("seed", "numFrames"))
    if (type(target["schemaVersion"]) is not int or target["schemaVersion"] != 1 or
            not isinstance(target["prompt"], str) or not 1 <= len(target["prompt"].strip()) <= 2000):
        raise ValueError("Cosmos 3 world generation requires a typed prompt template")
    integer(target.get("seed", 42), 0, 2**32 - 1)
    if type(target.get("numFrames", 9)) is not int or target.get("numFrames", 9) not in (5, 9, 13, 17):
        raise ValueError("A world-conditioned Cosmos 3 job requires 5, 9, 13, or 17 frames")
    return ()


def cosmos_world_transfer(source, target, parameters):
    cosmos_world_config(parameters, target)
    record(source, ("schema", "timeSeconds", "bodies"))
    if (source["schema"] != "panai.rigid-world-final-state.v1" or not isinstance(source["bodies"], list)
            or not 1 <= len(source["bodies"]) <= 16):
        raise ValueError("Cosmos 3 requires a native rigid final-state artifact")
    when = float(decimal(source["timeSeconds"], 0, 1e12))
    for body in source["bodies"]:
        record(body, ("id", "sizeM", "positionM", "orientationXyzw"))
    return {**target, "worldCondition": source}, {"sourceTimeSeconds": when, "bodyCount": len(source["bodies"]),
                                                  "conditionSchema": source["schema"]}


def fmi_resume_config(parameters, target):
    record(parameters, ())
    models = target.get("models") if isinstance(target, dict) else None
    if not isinstance(models, dict) or not 2 <= len(models) <= 8 or "resume" in target:
        raise ValueError("FMI continuation needs a network template without embedded state")
    return tuple(sorted(models))


def fmi_resume_transfer(source, target, parameters):
    models = fmi_resume_config(parameters, target)
    record(source, ("schema", "networkSha256", "elapsedSeconds", "lastStepSeconds", "states"))
    if (source["schema"] != "panai.fmi-network-checkpoint.v1" or
            not isinstance(source["states"], dict) or tuple(sorted(source["states"])) != models or
            not isinstance(source["networkSha256"], str) or not re.fullmatch(r"[0-9a-f]{64}", source["networkSha256"])):
        raise ValueError("FMI continuation must restore the original network and every instance state")
    offset = float(decimal(source["elapsedSeconds"], 0, 1e12))
    return {**target, "resume": source}, {"networkSha256": source["networkSha256"], "startSeconds": offset}


def cross_solver_resume_config(parameters, target):
    record(parameters, ())
    if (not isinstance(target, dict) or not isinstance(target.get("tank"), dict)
            or "initial" in target["tank"] or "resume" in target):
        raise ValueError("Cross-solver continuation replaces the tank and controller initial states")
    return ()


def cross_solver_resume_transfer(source, target, parameters):
    cross_solver_resume_config(parameters, target)
    record(source, ("schema", "modelSha256", "elapsedSeconds", "participants"))
    if (source["schema"] != "panai.cross-solver-checkpoint.v1" or
            not isinstance(source["modelSha256"], str) or not re.fullmatch(r"[0-9a-f]{64}", source["modelSha256"])):
        raise ValueError("Expected an immutable cross-solver checkpoint")
    record(source["participants"], ("tank", "controller"))
    elapsed = integer(source["elapsedSeconds"], 0, 10**12)
    return {**target, "resume": source}, {"modelSha256": source["modelSha256"], "startSeconds": elapsed}


def coupled_world_resume_config(parameters, target):
    record(parameters, ())
    participants = target.get("participants") if isinstance(target, dict) else None
    if not isinstance(participants, dict) or not 2 <= len(participants) <= 8 or "resume" in target:
        raise ValueError("Coupled-world continuation requires a topology without embedded state")
    return tuple(participants)


def coupled_world_resume_transfer(source, target, parameters):
    participants = coupled_world_resume_config(parameters, target)
    record(source, ("schema", "modelSha256", "elapsedSeconds", "participants"))
    if (source["schema"] != "panai.coupled-world-checkpoint.v1" or
            not isinstance(source["modelSha256"], str) or not re.fullmatch(r"[0-9a-f]{64}", source["modelSha256"])):
        raise ValueError("Expected an immutable coupled-world checkpoint")
    record(source["participants"], participants)
    elapsed = integer(source["elapsedSeconds"], 0, 10**12)
    return {**target, "resume": source}, {"modelSha256": source["modelSha256"], "startSeconds": elapsed}


def facility_recipe(target, recipe):
    if not isinstance(target, dict) or target.get("jobs", []) != []:
        raise ValueError("Result transfer requires a facility template without manually scheduled jobs")
    stations = target.get("stations")
    if not isinstance(stations, list) or not all(isinstance(item, dict) and isinstance(item.get("id"), str)
                                                 for item in stations):
        raise ValueError("Expected facility template stations")
    station_ids = {item["id"] for item in stations}
    horizon = integer(target.get("horizonSeconds"), 1, 31536000)
    if not isinstance(recipe, list) or not 1 <= len(recipe) <= 64:
        raise ValueError("Harvest transfer needs a recipe of 1 to 64 operations")
    for operation in recipe:
        record(operation, ("station", "durationSeconds"))
        if not isinstance(operation["station"], str) or operation["station"] not in station_ids:
            raise ValueError("Recipe refers to an unknown facility station")
        integer(operation["durationSeconds"], 1, 31536000)
    return horizon


def harvest_config(parameters, target):
    value = record(parameters, ("seasonIndex", "areaHa", "batchCapacityKg", "arrivalSeconds", "recipe"))
    recipe = value["recipe"]
    horizon = facility_recipe(target, recipe)
    return (integer(value["seasonIndex"], 0, 730), decimal(value["areaHa"], 0.000001, 1e6),
            fixed_grams(decimal(value["batchCapacityKg"], 0.001, 1e6)),
            integer(value["arrivalSeconds"], 0, horizon), recipe)


def harvest_batches(source, target, parameters):
    season_index, area, capacity, arrival, recipe = harvest_config(parameters, target)
    record(source, ("schema", "fieldId", "seasons"))
    if source["schema"] != "panai.crop-harvest.v1":
        raise ValueError("Unexpected harvest schema")
    seasons = source["seasons"]
    if not isinstance(seasons, list) or not 0 <= season_index < len(seasons):
        raise ValueError("Requested harvest season is not available")
    season = record(seasons[season_index], ("date", "dryYieldTonnesPerHa"))
    day = season["date"]
    if not isinstance(day, str) or not re.fullmatch(r"\d{4}-\d\d-\d\d", day):
        raise ValueError("Invalid harvest date")
    date.fromisoformat(day)
    dry_yield = decimal(season["dryYieldTonnesPerHa"], 0, 10000)
    total = fixed_grams(dry_yield * area * 1000)
    whole, remainder = divmod(total, capacity)
    count = whole + bool(remainder)
    if count > 512 or count * len(recipe) > 4096:
        raise ValueError("Result transfer would exceed the operations job or operation limits")
    loads = [capacity] * whole + ([remainder] if remainder else [])
    jobs = [{"id": f"harvest-{index:04d}", "arriveSeconds": arrival,
             "massGrams": mass, "operations": recipe}
            for index, mass in enumerate(loads, 1)]
    evidence = {"fieldId": source["fieldId"], "seasonIndex": season_index, "harvestDate": day,
                "dryYieldTonnesPerHa": float(dry_yield), "areaHa": float(area), "arrivalSeconds": arrival,
                "massGrams": total, "batchCapacityGrams": capacity, "batchCount": count}
    return {**target, "jobs": jobs}, evidence


def tank_resume_config(parameters, target):
    record(parameters, ())
    if not isinstance(target, dict) or "initial" in target or "checkpoint" in target:
        raise ValueError("Tank continuation must get its initial state from the upstream checkpoint")


def tank_resume(source, target, parameters):
    tank_resume_config(parameters, target)
    record(source, ("schema", "modelSha256", "elapsedSeconds", "volumeM3",
                    "initialVolumeM3", "pumpOn", "switchCount", "totals"))
    if source["schema"] != "panai.tank-checkpoint.v1":
        raise ValueError("Unexpected tank checkpoint schema")
    return {**target, "checkpoint": source}, {"modelSha256": source["modelSha256"],
                                               "elapsedSeconds": source["elapsedSeconds"],
                                               "volumeM3": source["volumeM3"]}


def water_world_resume_config(parameters, target):
    record(parameters, ())
    if (not isinstance(target, dict) or "checkpoint" in target or
            not isinstance(target.get("tank"), dict) or "initial" in target["tank"] or
            not isinstance(target.get("pond"), dict) or "initialOxygenMgL" in target["pond"]):
        raise ValueError("World continuation must get both initial states from its checkpoint")


def water_world_resume(source, target, parameters):
    water_world_resume_config(parameters, target)
    record(source, ("schema", "modelSha256", "boosted", "tank", "pond"))
    if source["schema"] != "panai.water-world-checkpoint.v1":
        raise ValueError("Unexpected water world checkpoint schema")
    return {**target, "checkpoint": source}, {"modelSha256": source["modelSha256"],
                                               "elapsedSeconds": source["tank"]["elapsedSeconds"]}


def daily_water_config(parameters, target):
    record(parameters, ("areaM2",))
    if not isinstance(target, dict) or target.get("irrigation", []) != []:
        raise ValueError("Water delivery requires a crop template without manual irrigation")
    return decimal(parameters["areaM2"], 0.01, 1e9)


def daily_delivery_depths(source, area):
    record(source, ("schema", "tankId", "modelSha256", "startAt", "startSeconds", "stopSeconds", "daily"))
    if source["schema"] != "panai.water-delivery.daily.v1":
        raise ValueError("Unexpected water delivery schema")
    depths, volume = delivered_depths(source["daily"], area)
    return depths, {
        "tankId": source["tankId"], "areaM2": float(area), "deliveredM3": float(volume), "irrigationDays": len(depths)}


def delivered_depths(daily, area):
    if not isinstance(daily, list) or len(daily) > 730:
        raise ValueError("Expected a bounded daily water schedule")
    schedule = {}
    seen = set()
    volume = Decimal(0)
    for entry in daily:
        record(entry, ("date", "volumeM3"))
        day = entry["date"]
        if not isinstance(day, str) or not re.fullmatch(r"\d{4}-\d\d-\d\d", day) or day in seen:
            raise ValueError("Expected unique ISO dates in water delivery")
        date.fromisoformat(day)
        seen.add(day)
        amount = decimal(entry["volumeM3"], 0, 1e10)
        depth = amount * 1000 / area
        volume += amount
        if depth:
            schedule[day] = depth
    return sorted(schedule.items()), volume


def daily_water_to_irrigation(source, target, parameters):
    area = daily_water_config(parameters, target)
    depths, receipt = daily_delivery_depths(source, area)
    if any(not Decimal("0.01") <= depth <= 100 for _, depth in depths):
        raise ValueError("Daily water delivery is outside the supported crop irrigation range")
    return {**target, "irrigation": [{"date": day, "depthMm": float(depth)} for day, depth in depths]}, receipt


def water_availability_config(parameters, target):
    if not isinstance(target, dict) or "irrigationAvailability" in target:
        raise ValueError("Supply transfer requires a search template without manual water availability")
    return daily_water_config(parameters, target)


def water_to_irrigation_availability(source, target, parameters):
    area = water_availability_config(parameters, target)
    depths, receipt = daily_delivery_depths(source, area)
    return {**target, "irrigationAvailability": [{"date": day, "depthMm": float(depth)} for day, depth in depths]}, receipt


def hydraulic_outlet_config(parameters, target, field):
    record(parameters, ("junctionId", "areaM2"))
    junction = parameters["junctionId"]
    if not isinstance(junction, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,31}", junction):
        raise ValueError("Specify the supply outlet junction ID")
    if not isinstance(target, dict) or target.get(field, []) != []:
        raise ValueError(f"Outlet delivery requires a template without manual {field}")
    return junction, decimal(parameters["areaM2"], .01, 1e9)


def hydraulic_irrigation_config(parameters, target):
    return hydraulic_outlet_config(parameters, target, "irrigation")


def hydraulic_availability_config(parameters, target):
    return hydraulic_outlet_config(parameters, target, "irrigationAvailability")


def hydraulic_outlet_depths(source, parameters, target, field):
    junction, area = hydraulic_outlet_config(parameters, target, field)
    depths, volume = delivered_depths(hydraulic_outlet_rows(source, junction), area)
    if field == "irrigation" and any(not Decimal("0.01") <= depth <= 100 for _, depth in depths):
        raise ValueError("Daily outlet delivery is outside the supported crop irrigation range")
    values = [{"date": day, "depthMm": float(depth)} for day, depth in depths]
    return {**target, field: values}, {"networkId": source["networkId"], "junctionId": junction, "dayBoundary": "UTC",
                                      "areaM2": float(area), "deliveredM3": float(volume), "irrigationDays": len(values)}


def hydraulic_outlet_rows(source, junction):
    record(source, ("schema", "networkId", "startAt", "stopAt", "dayBoundary", "outlets"))
    if source["schema"] != "panai.hydraulic-delivery.v1" or source["dayBoundary"] != "UTC":
        raise ValueError("Expected UTC daily hydraulic deliveries")
    outlets = source["outlets"]
    if not isinstance(outlets, list) or not 1 <= len(outlets) <= 16:
        raise ValueError("Expected bounded named outlet deliveries")
    rows = [outlet["daily"] for outlet in outlets if record(outlet, ("junctionId", "daily"))["junctionId"] == junction]
    if len(rows) != 1:
        raise ValueError("The required hydraulic outlet is missing or duplicated")
    return rows[0]


def hydraulic_to_irrigation(source, target, parameters):
    return hydraulic_outlet_depths(source, parameters, target, "irrigation")


def chloride_irrigation_config(parameters, target):
    junction, area = hydraulic_irrigation_config(parameters, target)
    if not isinstance(target.get("soilChloride"), dict):
        raise ValueError("Chloride delivery requires a field chloride model")
    return junction, area


def chloride_to_irrigation(source, target, parameters):
    junction, area = chloride_irrigation_config(parameters, target)
    record(source, ("schema", "networkId", "solute", "startAt", "durationSeconds", "dayBoundary",
                    "nativeMassBalanceRatio", "qualitySteps", "outlets"), ("reportAboveMgL",))
    if (source["schema"] != "panai.hydraulic-chloride.v1" or source["solute"] != "chloride" or
            source["dayBoundary"] != "UTC" or not isinstance(source["outlets"], list)):
        raise ValueError("Expected a UTC chloride delivery report")
    outlets = [item for item in source["outlets"] if isinstance(item, dict) and item.get("junctionId") == junction]
    if len(outlets) != 1:
        raise ValueError("The selected chloride outlet is missing or duplicated")
    daily = outlets[0].get("daily")
    if not isinstance(daily, list) or len(daily) > 730:
        raise ValueError("Expected a bounded daily chloride delivery")
    water, masses = [], {}
    for row in daily:
        record(row, ("date", "volumeM3", "chlorideKg", "meanChlorideMgL"))
        water.append({"date": row["date"], "volumeM3": row["volumeM3"]})
        amount = decimal(row["volumeM3"], 0, 1e10)
        mass = decimal(row["chlorideKg"], 0, 1e12)
        if amount:
            expected = amount * decimal(row["meanChlorideMgL"], 0, 100000) / 1000
            if not math.isclose(mass, expected, rel_tol=1e-8, abs_tol=1e-10):
                raise ValueError("Chloride water and mass must match the reported concentration")
        elif mass:
            raise ValueError("Chloride cannot be delivered without water")
        masses[row["date"]] = mass
    depths, volume = delivered_depths(water, area)
    if any(not Decimal("0.01") <= depth <= 100 for _, depth in depths):
        raise ValueError("Daily outlet delivery is outside the supported crop irrigation range")
    irrigation = [{"date": day, "depthMm": float(depth), "chlorideKgM2": float(masses[day] / area)}
                  for day, depth in depths]
    return {**target, "irrigation": irrigation}, {"networkId": source["networkId"], "junctionId": junction,
        "dayBoundary": "UTC", "areaM2": float(area), "deliveredM3": float(volume),
        "deliveredChlorideKg": float(sum(masses.values())), "irrigationDays": len(irrigation)}


def hydraulic_to_availability(source, target, parameters):
    return hydraulic_outlet_depths(source, parameters, target, "irrigationAvailability")


def soil_recharge_config(parameters, target):
    record(parameters, ("fieldId", "areaM2", "cells"))
    if (not isinstance(target, dict) or "soilRecharge" in target or not isinstance(target.get("domainId"), str) or
            not isinstance(target.get("chlorideTransport"), dict) or
            not isinstance(parameters["fieldId"], str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", parameters["fieldId"])):
        raise ValueError("Soil recharge requires a source field and an aquifer transport template")
    area = decimal(parameters["areaM2"], .01, 1e9)
    grid = target.get("grid")
    if not isinstance(grid, dict):
        raise ValueError("Soil recharge requires an aquifer grid")
    rows = integer(grid.get("rows"), 1, 128)
    columns = integer(grid.get("columns"), 2, 128)
    cells = parameters["cells"]
    if not isinstance(cells, list) or not 1 <= len(cells) <= 128:
        raise ValueError("Provide 1 to 128 weighted aquifer recharge cells")
    seen, weights = set(), []
    for cell in cells:
        record(cell, ("row", "column", "fraction"))
        key = (integer(cell["row"], 0, rows - 1), integer(cell["column"], 0, columns - 1))
        if key in seen:
            raise ValueError("Recharge cells must be unique")
        seen.add(key)
        weights.append(decimal(cell["fraction"], 1e-9, 1))
    if not math.isclose(sum(weights), 1., abs_tol=1e-9, rel_tol=0):
        raise ValueError("Recharge cell fractions must add to one")
    return target["domainId"], parameters["fieldId"], area


def soil_chloride_to_groundwater(source, target, parameters):
    domain, field, area = soil_recharge_config(parameters, target)
    if (not isinstance(source, dict) or source.get("schema") != "panai.soil-chloride.v1" or
            source.get("fieldId") != field or source.get("dayBoundary") != "UTC"):
        raise ValueError("Groundwater recharge must come from the selected UTC field chloride study")
    transport = target["chlorideTransport"]
    raw = source.get("drainageDaily")
    count = integer(transport.get("days"), 1, 730)
    if (not isinstance(raw, list) or len(raw) != count or
            source.get("firstDate") != transport.get("startDate")):
        raise ValueError("Use the same contiguous date window for soil drainage and groundwater transport")
    start_date = date.fromisoformat(transport["startDate"])
    rows, masses = [], []
    for index, entry in enumerate(raw):
        stamp = (start_date + timedelta(days=index)).isoformat()
        if not isinstance(entry, list) or len(entry) != 3 or entry[0] != stamp:
            raise ValueError("Soil drainage date sequence is incomplete")
        depth = decimal(entry[1], 0, 2000)
        mass = decimal(entry[2], 0, 10000)
        if not depth and mass:
            raise ValueError("Recharge chloride requires a positive soil drainage volume")
        masses.append(mass)
        rows.append([stamp, float(depth * area / 1000), float(mass * area)])
    if (source.get("lastDate") != rows[-1][0] or
            not math.isclose(sum(masses), source["drainageChlorideKgM2"], abs_tol=1e-10, rel_tol=1e-9)):
        raise ValueError("Daily recharge chloride mass does not match the field soil ledger")
    recharge = {"fieldId": field, "cells": parameters["cells"], "daily": rows}
    return {**target, "soilRecharge": recharge}, {"fieldId": field, "domainId": domain, "areaM2": float(area),
        "waterM3": math.fsum(row[1] for row in rows), "chlorideKg": math.fsum(row[2] for row in rows), "days": count}


def freshwater_config(parameters, target):
    record(parameters, ())
    if not isinstance(target, dict):
        raise ValueError("Freshwater saturation requires a water job template")
    world = target.get("world", target)
    if not isinstance(world, dict) or "checkpoint" in world:
        raise ValueError("Freshwater saturation requires an independent water scenario")
    pond = world.get("pond")
    if isinstance(pond, dict):
        asset = pond.get("waterBodyId")
        destinations = [pond]
    else:
        asset = world.get("waterBodyId")
        destinations = world.get("periods")
    if not isinstance(asset, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", asset):
        raise ValueError("Freshwater saturation requires the target water body ID")
    if (not isinstance(destinations, list) or not 1 <= len(destinations) <= 256 or
            any(not isinstance(item, dict) or "saturationOxygenMgL" in item for item in destinations)):
        raise ValueError("Omit manually specified saturation when using the temperature transfer")
    return asset, destinations


def freshwater_temperature(source, target, parameters):
    asset, destinations = freshwater_config(parameters, target)
    record(source, ("schema", "field", "unit", "components", "samples"))
    if (source["schema"] != "panai.field-samples.v1" or source["field"] != "temperature" or
            source["unit"] != "K" or type(source["components"]) is not int or source["components"] != 1 or
            not isinstance(source["samples"], list) or not 1 <= len(source["samples"]) <= 1024):
        raise ValueError("Expected scalar temperature samples in kelvin")
    samples = [item for item in source["samples"]
               if record(item, ("id", "status", "values"))["id"] == asset]
    if len(samples) != 1 or samples[0]["status"] != "sampled":
        raise ValueError(f"No unique valid temperature at water asset {asset}")
    values = samples[0]["values"]
    if not isinstance(values, list) or len(values) != 1:
        raise ValueError("Scalar temperature needs exactly one value")
    temperature = float(decimal(values[0], 273.15, 313.15))
    inverse = 1 / temperature
    # Benson–Krause freshwater equilibrium at one atmosphere, USGS WQ 2011.03 equation 7.
    saturation = math.exp(-139.34411 + inverse * (
        157570.1 + inverse * (-66423080 + inverse * (12438000000 - inverse * 862194900000))))
    for destination in destinations:
        destination["saturationOxygenMgL"] = saturation
    return target, {"waterBodyId": asset, "temperatureK": temperature, "saturationOxygenMgL": saturation,
                    "barometricPressurePa": 101325, "salinityPpt": 0,
                    "model": "Benson-Krause-freshwater-1atm", "timeRule": "final-sample-held"}


def arrival_config(parameters, target):
    recipe = record(parameters, ("recipe",))["recipe"]
    horizon = facility_recipe(target, recipe)
    facility = target.get("facilityId")
    if not isinstance(facility, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", facility):
        raise ValueError("Operations transfer requires a stable destination facility ID")
    return facility, horizon * 1000, recipe


def arrivals_to_operations(source, target, parameters):
    record(source, ("schema", "stopMs", "cargo"), ("startAt",))
    if (source["schema"] != "panai.traffic-arrivals.v1" or
            not isinstance(source["cargo"], list) or len(source["cargo"]) > 256):
        raise ValueError("Expected a SUMO cargo arrival manifest")
    stop = integer(source["stopMs"], 1, 4800000)
    if "startAt" in source:
        if target.get("startAt") != source["startAt"]:
            raise ValueError("Road freight and receiving must share the same UTC origin")
        if not source["cargo"]:
            facility, _, _ = arrival_config(parameters, target)
            return {**target, "jobs": []}, {"facilityId": facility, "clock": "shared-relative",
                "plannedCargoMassGrams": 0, "releasedCargoMassGrams": 0, "unconfirmedArrivalMassGrams": 0,
                "arrivedAfterHorizonMassGrams": 0, "releasedCargoJobs": 0, "trafficStopMs": stop}
    job, evidence = schedule_cargo(source["cargo"], "vehicleId", stop, target, parameters, 10**9)
    return job, {**evidence, "trafficStopMs": stop}


def airport_arrival_config(parameters, target):
    config = arrival_config(parameters, target)
    start = target.get("startAt")
    if not isinstance(start, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", start):
        raise ValueError("Airport ground operations require a whole-second UTC origin")
    datetime.fromisoformat(start)
    return config


def flight_arrival_to_airport(source, target, parameters):
    facility, horizon, recipe = airport_arrival_config(parameters, target)
    record(source, ("schema", "aircraftId", "airportId", "startAt", "horizonMs", "arrivalMs", "status", "contact"))
    if (source["schema"] != "panai.flight-airport-arrival.v1" or source["airportId"] != facility or
            source["startAt"] != target["startAt"]):
        raise ValueError("Flight and ground operations must share the airport and UTC origin")
    stop = integer(source["horizonMs"], 1000, 900000)
    aircraft, arrival, status, contact = (source[key] for key in ("aircraftId", "arrivalMs", "status", "contact"))
    if not isinstance(aircraft, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", aircraft):
        raise ValueError("Expected a stable aircraft ID")
    confirmed = status == "runway-contact"
    if status == "no-contact":
        if contact is not None:
            raise ValueError("No-contact result contains contact evidence")
    elif status in ("runway-contact", "contact-rejected"):
        record(contact, ("alongM", "acrossM", "groundTrackDeg", "trackErrorDeg", "groundSpeedMps",
                         "insideRunway", "aligned"))
        inside, aligned = contact["insideRunway"], contact["aligned"]
        if type(inside) is not bool or type(aligned) is not bool or confirmed != (inside and aligned):
            raise ValueError("Runway status contradicts the native contact geometry")
    else:
        raise ValueError("Unknown runway arrival status")
    if confirmed:
        integer(arrival, 0, stop)
    elif arrival is not None:
        raise ValueError("Unconfirmed contact cannot carry an arrival time")
    released = confirmed and arrival <= horizon
    jobs = [{"id": aircraft, "arriveSeconds": arrival / 1000, "operations": recipe}] if released else []
    return {**target, "jobs": jobs}, {"facilityId": facility, "aircraftId": aircraft, "startAt": source["startAt"],
                                    "status": status, "confirmedArrivalMs": arrival, "releasedAircraft": len(jobs)}


def rescue_to_operations(source, target, parameters):
    record(source, ("schema", "stopMs", "responses"))
    if (source["schema"] != "panai.rescue-arrivals.v1" or
            not isinstance(source["responses"], list) or not 1 <= len(source["responses"]) <= 256):
        raise ValueError("Expected native road rescue responses")
    stop = integer(source["stopMs"], 1, 4800000)
    facility, horizon, recipe = arrival_config(parameters, target)
    jobs = []
    seen = set()
    counts = dict.fromkeys(("arrived", "not-departed", "in-progress", "removed"), 0)
    late = 0
    for item in source["responses"]:
        record(item, ("vehicleId", "incidentId", "facilityId", "status", "reportedMs", "scheduledDispatchMs",
                      "departedMs", "arrivalMs", "responseMs"))
        name, incident, destination, status = (item[key] for key in ("vehicleId", "incidentId", "facilityId", "status"))
        if (not all(isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,47}", value)
                    for value in (name, incident)) or name in seen or
                not isinstance(destination, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", destination) or
                not isinstance(status, str) or status not in counts):
            raise ValueError("Invalid rescue response identity or status")
        seen.add(name)
        reported = integer(item["reportedMs"], 0, stop - 1)
        dispatch = integer(item["scheduledDispatchMs"], reported, stop - 1)
        depart, arrival = item["departedMs"], item["arrivalMs"]
        if depart is not None:
            integer(depart, dispatch, stop)
        if status == "arrived" and depart is not None:
            integer(arrival, depart, stop)
            integer(item["responseMs"], arrival - reported, arrival - reported)
        elif (status == "arrived" or arrival is not None or item["responseMs"] is not None or
              (status == "not-departed" and depart is not None) or (status == "in-progress" and depart is None)):
            raise ValueError("Rescue response status conflicts with its times")
        if destination != facility:
            continue
        counts[status] += 1
        if arrival is not None:
            if arrival > horizon:
                late += 1
            else:
                jobs.append({"id": name, "arriveSeconds": arrival / 1000, "operations": recipe})
    planned = sum(counts.values())
    if not planned:
        raise ValueError(f"The rescue manifest has no missions for {facility}")
    if len(jobs) * len(recipe) > 4096:
        raise ValueError("Rescue transfer would exceed the operations limit")
    return {**target, "jobs": jobs}, {"facilityId": facility, "clock": "shared-relative", "trafficStopMs": stop,
                                    "plannedResponses": planned, "releasedRescueJobs": len(jobs),
                                    "arrivedAfterHorizon": late, "responseStatuses": counts}


def marine_to_berth(source, target, parameters):
    record(source, ("schema", "startAt", "horizonMs", "cargo"))
    if (source["schema"] != "panai.marine-arrivals.v1" or
            not isinstance(source["cargo"], list) or not 1 <= len(source["cargo"]) <= 16):
        raise ValueError("Expected native vessel arrival evidence")
    if "startAt" in target and target["startAt"] != source["startAt"]:
        raise ValueError("Vessel arrivals and berth operations must share the same UTC origin")
    stop = integer(source["horizonMs"], 1000, 31536000000)
    job, evidence = schedule_cargo(source["cargo"], "voyageId", stop, target, parameters, 10**12)
    return job, {**evidence, "voyageStartAt": source["startAt"], "voyageHorizonMs": stop}


def schedule_cargo(cargo, identity, stop, target, parameters, maximum_mass):
    facility, horizon_ms, recipe = arrival_config(parameters, target)
    jobs = []
    seen = set()
    planned = unconfirmed = late = scheduled = 0
    optional = {"voyageId": ("draftM",), "vehicleId": ("woodDryMassGrams",)}.get(identity, ())
    for item in cargo:
        record(item, (identity, "facilityId", "massGrams", "arrivalMs"), optional)
        name = item[identity]
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,47}", name) or name in seen:
            raise ValueError("Cargo manifest needs unique vehicle IDs")
        seen.add(name)
        mass = integer(item["massGrams"], 1, maximum_mass)
        dry = integer(item["woodDryMassGrams"], 0, mass) if "woodDryMassGrams" in item else None
        arrival_ms = item["arrivalMs"]
        if arrival_ms is not None:
            integer(arrival_ms, 0, stop)
        if item["facilityId"] != facility:
            continue
        planned += mass
        if arrival_ms is None:
            unconfirmed += mass
        elif arrival_ms > horizon_ms:
            late += mass
        else:
            scheduled += mass
            job = {"id": name, "arriveSeconds": arrival_ms / 1000, "massGrams": mass, "operations": recipe}
            if "draftM" in item:
                job["draftM"] = float(decimal(item["draftM"], .1, 40))
            if dry is not None:
                job["woodDryMassGrams"] = dry
            jobs.append(job)
    if not planned:
        raise ValueError(f"The traffic manifest has no cargo for {facility}")
    if len(jobs) * len(recipe) > 4096:
        raise ValueError("Arrival transfer would exceed the operations limit")
    return {**target, "jobs": jobs}, {"facilityId": facility, "clock": "shared-relative",
                                    "plannedCargoMassGrams": planned, "releasedCargoMassGrams": scheduled,
                                    "unconfirmedArrivalMassGrams": unconfirmed, "arrivedAfterHorizonMassGrams": late,
                                    "releasedCargoJobs": len(jobs)}


def rail_loading_config(parameters, target):
    record(parameters, ("facilityId", "stationId", "jobIds", "payloadCapacityKg", "loadingSeconds", "destinationFacilityId"))
    for key in ("facilityId", "stationId", "destinationFacilityId"):
        if not isinstance(parameters[key], str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", parameters[key]):
            raise ValueError("Rail freight loading requires stable yard, station and destination IDs")
    ids = parameters["jobIds"]
    if (not isinstance(ids, list) or not 1 <= len(ids) <= 512 or
            any(not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", name) for name in ids) or
            len(set(ids)) != len(ids)):
        raise ValueError("Select distinct freight batches to load onto the train")
    if (not isinstance(target, dict) or "cargoLoad" in target or not isinstance(target.get("trainId"), str) or
            not isinstance(target.get("vehicle"), dict)):
        raise ValueError("Rail freight loading requires a bound train and tare vehicle template")
    capacity = decimal(parameters["payloadCapacityKg"], 1, 1990000)
    delay = integer(parameters["loadingSeconds"], 0, 7200)
    return parameters["facilityId"], target["trainId"], capacity, delay


def freight_utc_start(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", value):
        raise ValueError("Freight requires a whole-second UTC scenario origin")
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def station_service_to_rail(source, target, parameters):
    facility, train, capacity, delay = rail_loading_config(parameters, target)
    record(source, ("schema", "facilityId", "stationId", "horizonMs", "jobs", "startAt"), ("maneuverMs",))
    if (source["schema"] != "panai.station-service.v1" or source["facilityId"] != facility or
            source["stationId"] != parameters["stationId"] or not isinstance(source["jobs"], list)):
        raise ValueError("Rail loading needs service completions from the selected yard station")
    source_horizon = integer(source["horizonMs"], 1, 31536000000)
    offset = int((freight_utc_start(source["startAt"]) - freight_utc_start(target.get("startAt"))).total_seconds()) * 1000
    selected = set(parameters["jobIds"])
    loads = {}
    for row in source["jobs"]:
        record(row, ("jobId", "arrivalMs", "massGrams", "startedMs", "finishedMs"))
        name = row["jobId"]
        if name not in selected:
            continue
        if name in loads or row["startedMs"] is None or row["finishedMs"] is None:
            raise ValueError("Every selected freight batch must complete yard service before loading")
        began = integer(row["startedMs"], integer(row["arrivalMs"], 0, source_horizon), source_horizon)
        finish = integer(row["finishedMs"], began + 1, source_horizon)
        loads[name] = {"jobId": name, "massGrams": integer(row["massGrams"], 1, 10**12),
                       "availableRailOffsetMs": offset + finish}
    if loads.keys() != selected:
        raise ValueError("Selected freight batch is absent from the yard receipt")
    mass = sum(row["massGrams"] for row in loads.values())
    payload = Decimal(mass) / 1000
    tare = decimal(target["vehicle"].get("massKg"), 10000, 2e6)
    if payload > capacity or tare + payload > 2e6:
        raise ValueError("Selected cargo exceeds the train load capacity")
    earliest = max(row["availableRailOffsetMs"] for row in loads.values()) + delay * 1000
    step = decimal(target.get("stepSeconds"), .05, 2)
    requested_departure = max(decimal(target.get("departSeconds"), 0, 7200), Decimal(earliest) / 1000)
    departure = math.ceil(requested_departure / step) * step
    if departure >= step * integer(target.get("steps"), 1, 14400):
        raise ValueError("Rail departure after yard loading is outside the scenario horizon")
    cargo = {"sourceFacilityId": facility, "destinationFacilityId": parameters["destinationFacilityId"],
             "tareMassKg": float(tare), "payloadMassGrams": mass, "readyRailOffsetMs": earliest,
             "batches": [loads[name] for name in parameters["jobIds"]]}
    return {**target, "departSeconds": float(departure), "vehicle": {**target["vehicle"], "massKg": float(tare + payload)},
            "cargoLoad": cargo}, {"trainId": train, "facilityId": facility, "payloadMassGrams": mass,
                                 "grossMassKg": float(tare + payload), "departureSeconds": float(departure)}


def rail_supply_config(parameters, target):
    record(parameters, ())
    record(target, ("schemaVersion", "trainId"))
    integer(target["schemaVersion"], 1, 1)
    if not isinstance(target["trainId"], str):
        raise ValueError("Rail supply replay requires the original train ID")
    return target["trainId"]


def rail_supply_to_power_replay(source, target, _parameters):
    return rail_supply_replay(source, target, "trainId", "panai.rail-grid-supply.v1")


def rail_fleet_supply_config(parameters, target):
    record(parameters, ())
    record(target, ("schemaVersion", "feederId"))
    integer(target["schemaVersion"], 1, 1)
    if not isinstance(target["feederId"], str):
        raise ValueError("Rail fleet replay requires the original feeder ID")
    return target["feederId"]


def rail_fleet_supply_to_power_replay(source, target, _parameters):
    feeder = target.get("tractionSupply", {}).get("feederId")
    return rail_supply_replay(source, {**target, "feederId": feeder}, "feederId", "panai.rail-fleet-grid-supply.v1")


def rail_supply_replay(source, target, identity, schema):
    record(source, ("schema", "gridId", identity, "busId", "startAt", "stepSeconds", "requestedW", "availableW"))
    clock = target.get("tractionSupply")
    if (source["schema"] != schema or source[identity] != target[identity] or
            not isinstance(clock, dict) or source["startAt"] != clock["startAt"] or
            source["stepSeconds"] != clock["stepSeconds"] or not isinstance(target.get("tractionReplayPolicy"), dict)):
        raise ValueError("Rail replay needs the original asset, traction clock and candidate policy")
    requested, available = source["requestedW"], source["availableW"]
    step = source["stepSeconds"]
    horizon = decimal(target["stepSeconds"], .05, 2) * integer(target["steps"], 1, 14400)
    if (not isinstance(requested, list) or not isinstance(available, list) or len(requested) != len(available) or
            len(available) * step != horizon):
        raise ValueError("Rail supply must cover every original traction window")
    limits = [float(decimal(cap, 0, float(decimal(want, 0, 1e9)))) for want, cap in zip(requested, available, strict=True)]
    return {**target, "tractionGridW": limits}, {identity: source[identity], "gridId": source["gridId"],
                                               "busId": source["busId"]}


def rail_freight_to_operations(source, target, parameters):
    facility, _, _ = arrival_config(parameters, target)
    record(source, ("schema", "trainId", "startAt", "horizonMs", "destinationFacilityId", "cargo"))
    if (source["schema"] != "panai.rail-freight-delivery.v1" or source["destinationFacilityId"] != facility or
            target.get("startAt") != source["startAt"] or not isinstance(source["cargo"], list) or
            not 1 <= len(source["cargo"]) <= 512):
        raise ValueError("Rail freight handoff requires the same destination and UTC clock")
    return schedule_cargo(source["cargo"], "jobId", integer(source["horizonMs"], 1, 7200000), target, parameters, 10**12)


def coastal_tide_config(parameters, target):
    record(parameters, ("facilityId",))
    record(target, ("schemaVersion", "transectId", "depthProfile", "datum", "startAt"),
           ("offshoreWave", "offshoreSpectrum", "breakingHeightRatio"))
    if ("offshoreWave" in target) == ("offshoreSpectrum" in target):
        raise ValueError("Provide exactly one of offshoreWave and offshoreSpectrum")
    facility, transect = parameters["facilityId"], target["transectId"]
    if any(not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value)
           for value in (facility, transect, target["datum"])):
        raise ValueError("Tidal wave forcing needs stable facility, transect and datum IDs")
    start = target["startAt"]
    if not isinstance(start, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", start):
        raise ValueError("Tidal coastal waves require a whole-second UTC start")
    datetime.fromisoformat(start)
    return transect, facility


def tide_to_coastal_wave(source, target, parameters):
    transect, facility = coastal_tide_config(parameters, target)
    record(source, ("schema", "facilityId", "datum", "startAt", "horizonMs", "maxCurvatureMPerS2", "samples"))
    if (source["schema"] != "panai.port-water-level.v1" or source["facilityId"] != facility or
            source["datum"] != target["datum"] or source["startAt"] != target["startAt"]):
        raise ValueError("Tidal waves require the specified tide facility and matching datum and UTC origin")
    horizon = integer(source["horizonMs"], 1, 604800000)
    samples = source["samples"]
    if (not isinstance(samples, list) or not 2 <= len(samples) <= 1025 or
            not isinstance(samples[-1], list) or len(samples[-1]) != 2 or samples[-1][0] != horizon):
        raise ValueError("Tide samples must cover the full archived tide horizon")
    tide = {key: source[key] for key in ("facilityId", "datum", "startAt", "samples")}
    return {**target, "tide": tide}, {"facilityId": facility, "transectId": transect,
        "datum": source["datum"], "startAt": source["startAt"], "horizonMs": horizon}


def tide_berth_config(parameters, target):
    record(parameters, ("datum", "stationId", "chartedDepthM", "underKeelClearanceM", "maneuverSeconds"))
    if (not isinstance(target, dict) or "portTide" in target or not isinstance(target.get("facilityId"), str) or
            not isinstance(target.get("startAt"), str)):
        raise ValueError("Tide admission requires a berth, UTC origin and a template without a manual tide")
    datum, station = parameters["datum"], parameters["stationId"]
    if (not isinstance(datum, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", datum) or not isinstance(station, str) or
            not isinstance(target.get("stations"), list) or
            not any(isinstance(item, dict) and item.get("id") == station for item in target["stations"])):
        raise ValueError("Select a known berth station and a chart datum")
    decimal(parameters["chartedDepthM"], 0, 1000)
    decimal(parameters["underKeelClearanceM"], 0, 50)
    horizon = integer(target.get("horizonSeconds"), 1, 31536000)
    integer(parameters["maneuverSeconds"], 1, horizon)
    return target["facilityId"], horizon


def tide_to_berth(source, target, parameters):
    facility, horizon = tide_berth_config(parameters, target)
    record(source, ("schema", "facilityId", "datum", "startAt", "horizonMs", "maxCurvatureMPerS2", "samples"))
    if (source["schema"] != "panai.port-water-level.v1" or source["facilityId"] != facility or
            source["datum"] != parameters["datum"] or source["startAt"] != target["startAt"] or
            source["horizonMs"] < horizon * 1000):
        raise ValueError("Tide and port must share a facility, datum, UTC origin and complete operations horizon")
    gate = {**parameters, "samples": source["samples"], "maxCurvatureMPerS2": source["maxCurvatureMPerS2"]}
    return {**target, "portTide": gate}, {"facilityId": facility, "stationId": parameters["stationId"],
        "startAt": source["startAt"], "datum": source["datum"], "horizonMs": source["horizonMs"]}


def wave_berth_config(parameters, target):
    record(parameters, ("transectId", "stationId", "maximumRegularWaveHeightM"))
    facility = target.get("facilityId")
    transect = parameters["transectId"]
    if any(not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value)
           for value in (facility, transect)):
        raise ValueError("Wave admission requires stable port and transect IDs")
    station = parameters["stationId"]
    if not isinstance(target.get("stations"), list) or not any(
            isinstance(row, dict) and row.get("id") == station for row in target["stations"]):
        raise ValueError("Select a berth station in the receiving operations plan")
    if "portWaves" in target:
        raise ValueError("Wave admission requires a template without manual wave forcing")
    limit = float(decimal(parameters["maximumRegularWaveHeightM"], 0., 20.))
    return facility, transect, station, limit


def coastal_wave_to_berth(source, target, parameters):
    facility, transect, station, limit = wave_berth_config(parameters, target)
    if (source.get("schema") != "panai.coastal-wave-tide.v1" or source.get("facilityId") != facility or
            source.get("transectId") != transect or source.get("startAt") != target.get("startAt")):
        raise ValueError("Wave response and berth must share the port, transect and UTC origin")
    samples = source["samples"]
    if not isinstance(samples, list) or not 2 <= len(samples) <= 1025:
        raise ValueError("Expected a bounded tidal wave time series")
    # Use the fixed landward terminal station. A truncated wet prefix has no observation there.
    endpoint_heights = []
    for row in samples:
        t = integer(row["elapsedMs"], 0, 604800000)
        height = None if row["firstExcludedDistanceM"] is not None else float(decimal(row["shorewardWaveHeightM"], 0., 200.))
        endpoint_heights.append([t, height])
    gate = {"stationId": station, "datum": source["datum"], "transectId": transect, "maximumRegularWaveHeightM": limit,
            "samples": endpoint_heights}
    return {**target, "portWaves": gate}, {"facilityId": facility, "transectId": transect, "stationId": station,
                                          "datum": source["datum"], "maximumRegularWaveHeightM": limit}


def coastal_voyage_config(parameters, target):
    record(parameters, ("transectId", "voyageId", "legNumber", "shorewardNormalBearingDeg"))
    voyages = target.get("voyages") if isinstance(target, dict) else None
    voyage_id, transect = parameters["voyageId"], parameters["transectId"]
    if (not isinstance(voyage_id, str) or not isinstance(transect, str) or
            not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", transect) or not isinstance(voyages, dict)):
        raise ValueError("Select a named voyage and coastal transect")
    voyage = voyages.get(voyage_id)
    if not isinstance(voyage, dict) or not isinstance(voyage.get("waveResponse"), dict):
        raise ValueError("The selected voyage requires a vessel wave response table")
    legs, waypoints = voyage.get("legs"), voyage.get("waypoints")
    if not isinstance(legs, list) or not isinstance(waypoints, list) or len(waypoints) != len(legs) + 1:
        raise ValueError("The selected voyage requires waypoints and a matching route plan")
    leg = integer(parameters["legNumber"], 1, len(legs))
    if not isinstance(legs[leg - 1], dict) or "seaState" in legs[leg - 1]:
        raise ValueError("The selected leg needs a template without manual sea-state forcing")
    facility = voyage.get("facilityId")
    if not isinstance(facility, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", facility):
        raise ValueError("The selected voyage requires a destination facility")
    stamp = target.get("startAt")
    if not isinstance(stamp, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", stamp):
        raise ValueError("The coastal spectrum and voyage require a whole-second UTC origin")
    datetime.fromisoformat(stamp)
    decimal(parameters["shorewardNormalBearingDeg"], 0, 360)
    integer(target.get("horizonSeconds"), 1, 31536000)
    return transect, facility


def coastal_spectrum_to_voyage(source, target, parameters):
    transect, facility = coastal_voyage_config(parameters, target)
    if (source.get("schema") != "panai.coastal-spectrum-tide.v1" or source.get("referenceFrame") != "wgs84" or
            source.get("transectId") != transect or source.get("facilityId") != facility or
            source.get("startAt") != target["startAt"]):
        raise ValueError("The spectrum must share the voyage's destination facility and UTC origin")
    voyage_id, leg = parameters["voyageId"], parameters["legNumber"]
    voyage = target["voyages"][voyage_id]
    terminal = record(source["terminalStation"], ("latitudeDeg", "longitudeDeg"))
    endpoint = record(voyage["waypoints"][leg], ("latitudeDeg", "longitudeDeg"))
    lat, lon = (float(decimal(terminal[key], -limit, limit))
                for key, limit in (("latitudeDeg", 90), ("longitudeDeg", 180)))
    endpoint_lat, endpoint_lon = (float(decimal(endpoint[key], -limit, limit))
                                  for key, limit in (("latitudeDeg", 90), ("longitudeDeg", 180)))
    if abs(lat - endpoint_lat) > 1e-6 or abs((lon - endpoint_lon + 180) % 360 - 180) > 1e-6:
        raise ValueError("The selected leg must end at the fixed shoreward spectrum station")

    samples = source.get("samples")
    if not isinstance(samples, list) or not 2 <= len(samples) <= 1025:
        raise ValueError("Expected a bounded tidal spectrum time series")
    horizon_ms = target["horizonSeconds"] * 1000
    normal = parameters["shorewardNormalBearingDeg"]
    sea_state, previous = [], -1
    for sample in samples:
        offset = integer(sample["elapsedMs"], 0, 604800000)
        if offset <= previous or (previous < 0 and offset != 0):
            raise ValueError("Spectrum offsets must start at zero and strictly increase")
        previous = offset
        if offset > horizon_ms:
            continue
        if sample["firstExcludedDistanceM"] is not None:
            raise ValueError("The fixed shoreward spectrum station is dry during the voyage horizon")
        if offset == horizon_ms:
            continue
        height = float(decimal(sample["significantWaveHeightM"], 0., 25.))
        period, direction = 1., 0.
        if height:
            period = float(decimal(sample["peakPeriodSeconds"], .1, 60.))
            angle = float(decimal(sample["peakAngleFromShoreNormalDeg"], -90., 90.))
            direction = (normal + angle + 180) % 360
        sea_state.append({"startSeconds": offset / 1000, "significantWaveHeightM": height,
                          "peakPeriodSeconds": period, "waveFromDeg": direction})
    if previous < horizon_ms or len(sea_state) > 256:
        raise ValueError("The spectrum must cover the entire voyage horizon in at most 256 sea-state periods")
    legs = list(voyage["legs"])
    legs[leg - 1] = {**legs[leg - 1], "seaState": sea_state}
    effective = {**target, "voyages": {**target["voyages"], voyage_id: {**voyage, "legs": legs}}}
    return effective, {"transectId": transect, "facilityId": facility, "voyageId": voyage_id,
                       "legNumber": leg, "terminalStation": terminal, "shorewardNormalBearingDeg": normal,
                       "startAt": source["startAt"], "datum": source["datum"], "horizonMs": horizon_ms,
                       "seaStatePeriodCount": len(sea_state)}


def cold_receiving_config(parameters, target):
    record(parameters, ("facilityId", "stationId", "doorDryAirKgS", "cargo"))
    if not isinstance(target, dict) or "receiving" in target:
        raise ValueError("Cold receiving requires a template without embedded receiving events")
    for key in ("facilityId", "stationId"):
        value = parameters[key]
        if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
            raise ValueError("Expected a stable receiving facility and station ID")
    phases = target.get("phases")
    if not isinstance(phases, list) or not phases or not all(isinstance(phase, dict) for phase in phases):
        raise ValueError("Receiving requires a cold-storage phase clock")
    horizon = sum(decimal(phase.get("durationSeconds"), .01, 604800) for phase in phases) * 1000
    if horizon != horizon.to_integral_value():
        raise ValueError("Cold receiving requires a whole-millisecond horizon")
    spec = record(parameters["cargo"], ("initialK", "cpJKgK", "airToCargoWKPerKg", "reportAboveK"))
    thermal = {key: float(decimal(spec[key], lo, hi))
               for key, lo, hi in (("initialK", 235, 325), ("cpJKgK", 100, 10000),
                                   ("airToCargoWKPerKg", .00001, 100000), ("reportAboveK", 235, 325))}
    return parameters["facilityId"], parameters["stationId"], int(horizon), float(
        decimal(parameters["doorDryAirKgS"], 0, 100)), thermal


def station_service_to_cold_storage(source, target, parameters):
    facility, station, horizon, door, thermal = cold_receiving_config(parameters, target)
    record(source, ("schema", "facilityId", "stationId", "horizonMs", "jobs"), ("startAt", "maneuverMs"))
    if (source["schema"] != "panai.station-service.v1" or source["facilityId"] != facility
            or source["stationId"] != station or not isinstance(source["jobs"], list)):
        raise ValueError("Cold receiving requires service times from the selected facility station")
    source_stop = integer(source["horizonMs"], 1, 31536000000)
    pending = loaded = late = 0
    names = set()
    cargo, windows = [], []
    for row in source["jobs"]:
        record(row, ("jobId", "arrivalMs", "massGrams", "startedMs", "finishedMs"))
        name = row["jobId"]
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,47}", name) or name in names:
            raise ValueError("Expected unique receiving job IDs")
        names.add(name)
        arrival = integer(row["arrivalMs"], 0, source_stop)
        mass = integer(row["massGrams"], 1, 10**9)
        start, end = row["startedMs"], row["finishedMs"]
        if start is None:
            if end is not None:
                raise ValueError("Receiving cannot finish before it starts")
            pending += mass
            continue
        integer(start, arrival, source_stop)
        if end is None:
            pending += mass
            if start < horizon and source_stop < horizon:
                raise ValueError("Cold-storage window extends beyond an unfinished unload observation")
        else:
            integer(end, start + 1, source_stop)
            if end >= horizon:
                late += mass
            else:
                loaded += mass
                cargo.append({"id": name, "loadAtMs": end, "massKg": mass / 1000,
                    "airToCargoWK": thermal["airToCargoWKPerKg"] * mass / 1000,
                    **{key: value for key, value in thermal.items() if key != "airToCargoWKPerKg"}})
        last = min(end if end is not None else source_stop, horizon)
        if start < last:
            windows.append([start, last])
    merged = []
    for start, end in sorted(windows):
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return {**target, "receiving": {"doorDryAirKgS": door, "doorWindows": merged, "cargo": cargo}}, {
        "facilityId": facility, "stationId": station, "loadedMassGrams": loaded, "unfinishedMassGrams": pending,
        "afterHorizonMassGrams": late, "addedLots": len(cargo), "doorOpenMs": sum(b - a for a, b in merged),
    }


def shore_station_config(parameters, target):
    record(parameters, ())
    if (not isinstance(target, dict) or "service" in target or not isinstance(target.get("facilityId"), str) or
            not isinstance(target.get("stationId"), str) or not isinstance(target.get("startAt"), str)):
        raise ValueError("Shore load requires a port, station and UTC clock without manual services")
    step = integer(target.get("stepSeconds"), 1, 3600)
    count = integer(target.get("steps"), 1, 256)
    return target["facilityId"], step * count * 1000


def station_to_shore_load(source, target, parameters):
    facility, horizon = shore_station_config(parameters, target)
    rows, maneuver = station_power_records(source, target, facility, horizon)
    service = [{key: row[key] for key in ("jobId", "arrivalMs", "startedMs", "finishedMs")} for row in rows]
    return {**target, "service": {"maneuverMs": maneuver, "calls": service}}, {
        "facilityId": facility, "stationId": source["stationId"], "startAt": source["startAt"],
        "calls": len(service), "horizonMs": horizon}


def station_power_records(source, target, facility, horizon):
    record(source, ("schema", "facilityId", "stationId", "horizonMs", "jobs", "startAt"), ("maneuverMs",))
    if (source["schema"] != "panai.station-service.v1" or source["facilityId"] != facility or
            source["stationId"] != target["stationId"] or source["startAt"] != target["startAt"] or
            source["horizonMs"] != horizon or not isinstance(source["jobs"], list)):
        raise ValueError("Station demand requires service from the same facility, station and UTC clock")
    for row in source["jobs"]:
        record(row, ("jobId", "arrivalMs", "massGrams", "startedMs", "finishedMs"))
    return source["jobs"], integer(source.get("maneuverMs", 0), 0, horizon)


def quay_crane_station_config(parameters, target):
    facility, horizon = shore_station_config(parameters, target)
    if not isinstance(target.get("craneId"), str):
        raise ValueError("Quay crane service requires a crane asset ID")
    return facility, target["craneId"], horizon


def station_to_quay_crane(source, target, parameters):
    facility, crane, horizon = quay_crane_station_config(parameters, target)
    calls, maneuver = station_power_records(source, target, facility, horizon)
    return {**target, "service": {"maneuverMs": maneuver, "calls": calls}}, {
        "facilityId": facility, "craneId": crane, "stationId": source["stationId"], "calls": len(calls)}


def quay_crane_supply_config(parameters, target):
    record(parameters, ())
    record(target, ("schemaVersion", "craneId"))
    integer(target["schemaVersion"], 1, 1)
    if not isinstance(target["craneId"], str):
        raise ValueError("Crane supply replay requires the original equipment asset")
    return target["craneId"]


def quay_crane_supply_replay(source, target, _parameters):
    record(source, ("schema", "gridId", "craneId", "busId", "startAt", "stepSeconds", "requestedW", "availableW"))
    if (source["schema"] != "panai.quay-crane-grid-supply.v1" or source["craneId"] != target["craneId"] or
            source["startAt"] != target["startAt"] or source["stepSeconds"] != target["stepSeconds"]):
        raise ValueError("Crane supply must match the original equipment and electrical clock")
    requested, available = source["requestedW"], source["availableW"]
    if (not isinstance(requested, list) or not isinstance(available, list) or
            not len(requested) == len(available) == target["steps"]):
        raise ValueError("Crane supply must cover all electrical intervals")
    limits = [float(decimal(cap, 0, float(decimal(want, 0, 1e9)))) for want, cap in zip(requested, available, strict=True)]
    return {**target, "availableGridW": limits}, {"craneId": source["craneId"], "gridId": source["gridId"],
        "supplyBudgetWh": math.fsum(limits) * source["stepSeconds"] / 3600}


def crane_cargo_to_yard(source, target, parameters):
    record(source, ("schema", "craneId", "startAt", "horizonMs", "destinationFacilityId", "cargo"))
    facility, _, _ = arrival_config(parameters, target)
    if (source["schema"] != "panai.quay-crane-cargo.v1" or source["destinationFacilityId"] != facility or
            source["startAt"] != target.get("startAt") or not isinstance(source["cargo"], list) or len(source["cargo"]) > 512):
        raise ValueError("The crane cargo release must share the yard facility and UTC origin")
    horizon = integer(source["horizonMs"], 1000, 31536000000)
    if not source["cargo"]:
        return {**target, "jobs": []}, {"facilityId": facility, "releasedCargoMassGrams": 0, "releasedCargoJobs": 0}
    if any(not isinstance(row, dict) or row.get("facilityId") != facility or row.get("arrivalMs") is None
           for row in source["cargo"]):
        raise ValueError("Only confirmed landed crane cargo may enter the yard")
    job, evidence = schedule_cargo(source["cargo"], "jobId", horizon, target, parameters, 10**12)
    return job, {**evidence, "craneId": source["craneId"], "startAt": source["startAt"]}


def shore_supply_config(parameters, target):
    record(parameters, ())
    record(target, ("schemaVersion", "facilityId"))
    integer(target["schemaVersion"], 1, 1)
    if not isinstance(target["facilityId"], str):
        raise ValueError("Supply replay requires the original shore-power facility")
    return target["facilityId"]


def shore_supply_replay(source, target, _parameters):
    record(source, ("schema", "gridId", "facilityId", "busId", "startAt", "stepSeconds", "requestedW", "availableW"))
    if (source["schema"] != "panai.shore-grid-supply.v1" or source["facilityId"] != target["facilityId"] or
            source["startAt"] != target["startAt"] or source["stepSeconds"] != target["stepSeconds"]):
        raise ValueError("Shore power replay requires the original feeder and berth clock")
    requested, available = source["requestedW"], source["availableW"]
    if (not isinstance(requested, list) or not isinstance(available, list) or
            not len(requested) == len(available) == target["steps"]):
        raise ValueError("Shore power needs one supply cap per original interval")
    limits = [float(decimal(cap, 0, float(decimal(demand, 0, 1e9)))) for demand, cap in zip(requested, available, strict=True)]
    return {**target, "availableGridW": limits}, {"facilityId": source["facilityId"], "gridId": source["gridId"],
        "busId": source["busId"], "supplyBudgetWh": math.fsum(limits) * source["stepSeconds"] / 3600}


def food_cold_config(parameters, target, extra=()):
    record(parameters, ("transferDelaySeconds", "doorOpenSeconds", "doorDryAirKgS",
                        "airToCargoWKPerKg", "reportAboveK", *extra))
    if not isinstance(target, dict) or "receiving" in target or not isinstance(target.get("storeId"), str):
        raise ValueError("Food receiving requires a cold-store template without pre-existing receiving events")
    phases, cargo = target.get("phases"), target.get("cargo")
    if (not isinstance(phases, list) or not phases or not all(isinstance(phase, dict) for phase in phases) or
            not isinstance(cargo, list) or len(cargo) >= 16):
        raise ValueError("Food receiving requires a cold-store phase clock and space for one cargo lot")
    horizon = sum(decimal(phase.get("durationSeconds"), .01, 604800) for phase in phases) * 1000
    if horizon != horizon.to_integral_value():
        raise ValueError("Cold-store durations must align to milliseconds")
    integer(parameters["transferDelaySeconds"], 0, 604799)
    integer(parameters["doorOpenSeconds"], 0, 604799)
    decimal(parameters["doorDryAirKgS"], 0, 100)
    decimal(parameters["airToCargoWKPerKg"], .00001, 100000)
    decimal(parameters["reportAboveK"], 235, 325)
    start = integer(target.get("scenarioStartMs", 0), 0, 31536000000)
    return target["storeId"], int(horizon), start


def food_thermal_to_cold_storage(source, target, parameters):
    if not isinstance(source, dict) or source.get("schema") != "panai.food-thermal-result.v1":
        raise ValueError("Food receiving needs the final state of a food thermal run")
    if "scenarioOriginAt" in target and target["scenarioOriginAt"] != source.get("scenarioOriginAt"):
        raise ValueError("Food receiving must share the batch UTC scenario origin")
    config = food_cold_config(parameters, target)
    mass_kg = integer(source["containers"], 1, 100000) * decimal(source["productKgPerCan"], 0, 1e6)
    initial_k = decimal(source["finalMeanTemperatureC"], -100, 200) + Decimal("273.15")
    duration = integer(source["durationSeconds"], 1, 604799)
    return receive_thermal_cargo(target, parameters, config, duration * 1000, source["batchId"],
                                 float(mass_kg), source["productCapacityJKgK"], float(initial_k))


def cold_cargo_config(parameters, target):
    store, horizon, start = food_cold_config(parameters, target, ("originStoreId", "cargoId"))
    for key in ("originStoreId", "cargoId"):
        if not isinstance(parameters[key], str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", parameters[key]):
            raise ValueError("Cold-chain handoff requires a source container ID and a cargo ID")
    if store == parameters["originStoreId"] or "scenarioStartMs" not in target:
        raise ValueError("Cold-chain handoff needs distinct assets and an explicit destination scenario clock")
    return store, horizon, start


def cold_cargo_to_storage(source, target, parameters):
    config = cold_cargo_config(parameters, target)
    if (not isinstance(source, dict) or source.get("schema") != "panai.cold-storage-result.v1" or
            source.get("storeId") != parameters["originStoreId"]):
        raise ValueError("Cold-chain handoff needs the selected container result")
    destination = source.get("route", {}).get("facilityId")
    if destination is not None and destination != target["storeId"]:
        raise ValueError("The native route terminates at a different facility")
    if source.get("scenarioOriginAt") != target.get("scenarioOriginAt"):
        raise ValueError("Cold-chain handoff must share the same UTC scenario origin")
    start = integer(source.get("scenarioStartMs"), 0, 31536000000)
    end = integer(source.get("scenarioEndMs"), start + 1, start + 604800000)
    if not math.isclose((end - start) / 1000, source["durationSeconds"], rel_tol=0, abs_tol=1e-6):
        raise ValueError("Container result duration must match the common scenario clock")
    cargo = [lot for lot in source["cargo"] if lot["id"] == parameters["cargoId"]]
    if len(cargo) != 1:
        raise ValueError("The selected cargo lot must exist in the container result")
    lot = cargo[0]
    effective, receipt = receive_thermal_cargo(target, parameters, config, end, lot["id"], lot["massKg"],
                                               lot["cpJKgK"], lot["finalK"])
    return effective, {**receipt, "originStoreId": source["storeId"], "departedSourceAtMs": end}


def receive_thermal_cargo(target, parameters, config, ready_at, batch, mass, cp, initial):
    store, horizon, start = config
    if (not isinstance(batch, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", batch) or
            any(isinstance(item, dict) and item.get("id") == batch for item in target["cargo"])):
        raise ValueError("Receiving requires an unused batch ID")
    mass = float(decimal(mass, .01, 1e6))
    cp = float(decimal(cp, 100, 10000))
    initial = float(decimal(initial, 235, 325))
    absolute_arrival = ready_at + parameters["transferDelaySeconds"] * 1000
    arrival = absolute_arrival - start
    close = arrival + parameters["doorOpenSeconds"] * 1000
    if not 0 <= arrival < horizon or close > horizon or arrival > 604800000:
        raise ValueError("Cargo arrival and loading must fit the destination scenario window")
    lot = {"id": batch, "loadAtMs": arrival, "massKg": mass, "cpJKgK": cp, "initialK": initial,
           "airToCargoWK": float(decimal(mass * float(parameters["airToCargoWKPerKg"]), .001, 1e6)),
           "reportAboveK": float(parameters["reportAboveK"])}
    receiving = {"doorDryAirKgS": float(parameters["doorDryAirKgS"]),
                 "doorWindows": [[arrival, close]] if close > arrival else [], "cargo": [lot]}
    return {**target, "receiving": receiving}, {"batchId": batch, "storeId": store, "loadedMassKg": mass,
        "initialTemperatureK": initial, "initialHeatCapacityJK": mass * cp, "loadAtMs": arrival,
        "scenarioArrivalMs": absolute_arrival}


def textile_finishing_config(parameters, target):
    record(parameters, ("maximumMoisture", "recipe"))
    jobs = target.get("jobs", []) if isinstance(target, dict) else None
    if not isinstance(jobs, list) or len(jobs) > 512 or any(not isinstance(job, dict) for job in jobs):
        raise ValueError("Finishing requires a bounded facility job list")
    facility, horizon, recipe = arrival_config({"recipe": parameters["recipe"]}, {**target, "jobs": []})
    return facility, horizon, recipe, decimal(parameters["maximumMoisture"], 0, 5)


def textile_batch_to_finishing(source, target, parameters):
    facility, horizon, recipe, limit = textile_finishing_config(parameters, target)
    record(source, ("schema", "dryerId", "batchId", "facilityId", "startMs", "endedMs", "readyMs", "status",
                    "finalMoisture", "dryMassGrams"))
    if source["schema"] != "panai.textile-batch.v1" or source["facilityId"] != facility:
        raise ValueError("The textile batch must target the finishing facility")
    batch = source["batchId"]
    if not isinstance(batch, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,47}", batch):
        raise ValueError("Expected a stable textile batch ID")
    jobs = target.get("jobs", [])
    if any(job.get("id") == batch for job in jobs):
        raise ValueError(f"Duplicate textile batch {batch}")
    mass = integer(source["dryMassGrams"], 1, 50000000)
    start = integer(source["startMs"], 0, 31449600000)
    ended = integer(source["endedMs"], start, start + 86400000)
    moisture = decimal(source["finalMoisture"], 0, 5)
    ready = source["readyMs"]
    if source["status"] == "horizon-ended" and ready is None:
        status = "drying-incomplete"
    elif source["status"] != "target-reached" or type(ready) is not int or ready != ended:
        raise ValueError("Textile batch ready time must identify its completed drying")
    elif moisture > limit + Decimal("0.0000000001"):
        status = "moisture-hold"
    elif ready >= horizon:
        status = "after-horizon"
    else:
        status = "released"
        jobs = [*jobs, {"id": batch, "arriveSeconds": ready / 1000, "massGrams": mass, "operations": recipe}]
    return {**target, "jobs": jobs}, {"batchId": batch, "dryerId": source["dryerId"], "facilityId": facility,
        "status": status, "readyMs": ready, "finalMoisture": float(moisture), "dryMassGrams": mass,
        "releasedDryMassGrams": mass if status == "released" else 0}


def textile_batch_cloth_config(parameters, target):
    record(parameters, ("batchId", "dryPanelMassKg"))
    cloth, panel = target.get("clothId"), target.get("panel")
    batch = parameters["batchId"]
    if (not isinstance(cloth, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", cloth) or
            not isinstance(batch, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", batch) or
            not isinstance(panel, dict) or "arealDensityKgM2" in panel):
        raise ValueError("Select the textile batch and cloth panel without a manual areal density")
    area = decimal(panel.get("widthM"), .01, 10) * decimal(panel.get("lengthM"), .01, 10)
    dry = decimal(parameters["dryPanelMassKg"], 1e-9, 50000)
    return cloth, batch, area, dry


def textile_batch_to_cloth(source, target, parameters):
    cloth, batch, area, dry = textile_batch_cloth_config(parameters, target)
    record(source, ("schema", "dryerId", "batchId", "facilityId", "startMs", "endedMs", "readyMs", "status",
                    "finalMoisture", "dryMassGrams"))
    if source["schema"] != "panai.textile-batch.v1" or source["facilityId"] != cloth or source["batchId"] != batch:
        raise ValueError("Cloth mass must come from the selected batch delivered to the panel")
    start = integer(source["startMs"], 0, 31449600000)
    end = integer(source["endedMs"], start, start + 86400000)
    if source["status"] != "target-reached" or type(source["readyMs"]) is not int or source["readyMs"] != end:
        raise ValueError("Cloth simulation needs a released drying batch")
    if 1000 * dry > integer(source["dryMassGrams"], 1, 50000000):
        raise ValueError("Panel dry mass cannot exceed the batch dry mass")
    moisture = decimal(source["finalMoisture"], 0, 5)
    wet = dry * (1 + moisture)
    density = float(decimal(float(wet / area), .005, 30))
    return {**target, "panel": {**target["panel"], "arealDensityKgM2": density}}, {
        "clothId": cloth, "batchId": batch, "dryerId": source["dryerId"], "dryPanelMassKg": float(dry),
        "remainingWaterKg": float(wet - dry), "wetPanelMassKg": float(wet), "moistureDryBasis": float(moisture),
        "arealDensityKgM2": density, "readyMs": end}


def elbow_forward_replay_config(parameters, target):
    record(target, ("schemaVersion", "elbowId"))
    record(parameters, (), ("firstFrame", "frameCount"))
    if parameters and parameters.keys() != {"firstFrame", "frameCount"}:
        raise ValueError("Provide both firstFrame and frameCount to select a replay window")
    elbow = target["elbowId"]
    if not isinstance(elbow, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", elbow):
        raise ValueError("Elbow replay needs a stable source asset ID")
    if parameters:
        integer(parameters["firstFrame"], 0, 6000)
        integer(parameters["frameCount"], 1, 128)
    return elbow


def elbow_forward_replay(source, target, parameters):
    elbow = elbow_forward_replay_config(parameters, target)
    record(source, ("schema", "elbowId", "model", "columns", "muscleNames", "frames"))
    frames = source["frames"]
    if (source["schema"] != "panai.myohub-elbow-kinematics.v1" or source["elbowId"] != elbow or
            not isinstance(frames, list) or not 2 <= len(frames) <= 6001 or
            source["columns"] != ["timeSeconds", "angleRad", "velocityRadS", "accelerationRadS2",
                                  "externalTorqueNm", "controls", "activations"]):
        raise ValueError("Replay requires native forward kinematics of the same elbow")
    first, count = parameters.get("firstFrame", 0), parameters.get("frameCount", len(frames))
    if count > 128:
        raise ValueError("Long forward trajectories require an explicit replay window of at most 128 frames")
    if first + count > len(frames):
        raise ValueError("Replay window exceeds the archived forward trajectory")
    evidence = {"model": source["model"], "muscleNames": source["muscleNames"], "firstFrame": first,
                "sourceFrameCount": len(frames), "frames": frames[first:first + count]}
    return {**target, "forwardEvidence": evidence}, {
        "elbowId": elbow, "firstFrame": first, "frameCount": count, "sourceFrameCount": len(frames),
        "model": source["model"]}


def garment_inspection_config(parameters, target):
    record(parameters, ())
    record(target, ("schemaVersion", "garmentId", "policyId", "limits"),
           ("panelLimits", "seamLimits", "requiredSeams", "coverage"))
    garment = target["garmentId"]
    if not isinstance(garment, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", garment):
        raise ValueError("Garment inspection needs a bound garment ID")
    return garment


def garment_to_inspection(source, target, parameters):
    garment = garment_inspection_config(parameters, target)
    fields = ("schema", "garmentId", "sampleCount", "stopSeconds", "sampleIntervalSeconds", "strainPeaks", "seams")
    if (not isinstance(source, dict) or not set(fields) <= source.keys() or
            source["schema"] != "panai.garment-result.v1" or source["garmentId"] != garment):
        raise ValueError("Garment quality evidence is missing or belongs to another garment")
    evidence = {name: source[name] for name in fields}
    if "design" in source:
        evidence["design"] = source["design"]
    return {**target, "evidence": evidence}, {
        "garmentId": garment, "policyId": target["policyId"], "sampleCount": source["sampleCount"],
        "stopSeconds": source["stopSeconds"], "sampleIntervalSeconds": source["sampleIntervalSeconds"]}


def garment_production_config(parameters, target):
    record(parameters, ("garmentId", "sampleId", "readyAtSeconds", "passRecipe", "failRecipe"))
    garment, sample = parameters["garmentId"], parameters["sampleId"]
    if not all(isinstance(key, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", key) for key in (garment, sample)):
        raise ValueError("Provide stable garment and sample IDs for production")
    if not isinstance(target, dict):
        raise ValueError("Garment production needs an operations template")
    jobs = target.get("jobs", [])
    if not isinstance(jobs, list) or len(jobs) >= 512 or any(not isinstance(job, dict) for job in jobs):
        raise ValueError("Garment production needs a bounded job list with capacity for the sample")
    if any(job.get("id") == sample for job in jobs):
        raise ValueError(f"Duplicate production sample {sample}")
    blank = {**target, "jobs": []}
    facility, horizon_ms, accepted = arrival_config({"recipe": parameters["passRecipe"]}, blank)
    _, _, rework = arrival_config({"recipe": parameters["failRecipe"]}, blank)
    if accepted == rework:
        raise ValueError("Passing and rework samples need distinct operations recipes")
    ready = integer(parameters["readyAtSeconds"], 0, horizon_ms // 1000 - 1)
    return garment, facility, sample, ready, accepted, rework


def garment_inspection_to_production(source, target, parameters):
    garment, facility, sample, ready, accepted, rework = garment_production_config(parameters, target)
    record(source, ("schema", "garmentId", "policyId", "verdict", "checkCount", "nonconformanceCount",
                    "sampleCount", "stopSeconds", "sampleIntervalSeconds", "checks"), ("design", "policySha256"))
    if source["schema"] != "panai.garment-inspection.v1" or source["garmentId"] != garment:
        raise ValueError("Production requires the native inspection of the assigned garment")
    count = integer(source["checkCount"], 1, 122)
    failed = integer(source["nonconformanceCount"], 0, count)
    checks = source["checks"]
    if (not isinstance(checks, list) or len(checks) != count or
            any(not isinstance(row, dict) or row.get("status") not in ("pass", "fail", "missing") for row in checks) or
            sum(row["status"] != "pass" for row in checks) != failed or
            source["verdict"] != ("fail" if failed else "pass")):
        raise ValueError("The sample verdict disagrees with inspection checks")
    return schedule_garment_sample(target, (garment, facility, sample, ready, accepted, rework),
                                   source["policyId"], failed)


def schedule_garment_sample(target, config, policy, failed, revision=None):
    garment, facility, sample, ready, accepted, rework = config
    recipe = rework if failed else accepted
    job = {"id": sample, "arriveSeconds": ready, "operations": recipe}
    if revision is not None:
        job["garmentRevision"] = {"garmentId": garment, "policyId": policy,
                                  "verdict": "fail" if failed else "pass", **revision}
    transfer = {
        "garmentId": garment, "sampleId": sample, "facilityId": facility, "policyId": policy,
        "verdict": "fail" if failed else "pass", "route": "rework" if failed else "finishing", "nonconformanceCount": failed,
        "readyAtSeconds": ready, "stations": [step["station"] for step in recipe]}
    return {**target, "jobs": [*target.get("jobs", []), job]}, {**transfer, **(revision or {})}


def garment_revision_production_config(parameters, target):
    if not isinstance(parameters, dict) or not isinstance(parameters.get("candidateRevision"), str) or not re.fullmatch(
            r"[A-Za-z0-9_-]{1,64}", parameters["candidateRevision"]):
        raise ValueError("Production must name the exact candidate revision")
    return garment_production_config({key: value for key, value in parameters.items() if key != "candidateRevision"}, target)


def garment_revision_to_production(source, target, parameters):
    config = garment_revision_production_config(parameters, target)
    if (source.get("schema") != "panai.garment-revision.v1" or source.get("garmentId") != config[0] or
            source.get("candidateRevision") != parameters["candidateRevision"]):
        raise ValueError("Production requires the comparison of the requested candidate revision")
    failed = integer(source.get("candidateNonconformanceCount"), 0, 122)
    if source.get("candidateVerdict") != ("fail" if failed else "pass"):
        raise ValueError("Candidate verdict disagrees with the comparison")
    revision = {key: source[key] for key in ("baselineRevision", "candidateRevision", "policySha256",
                                             "conditionsSha256", "inspectionEvidence")}
    return schedule_garment_sample(target, config, source["policyId"], failed, revision)


def garment_revision_config(parameters, target):
    record(parameters, ())
    record(target, ("schemaVersion", "garmentId", "baselineRevision", "candidateRevision"))
    fields = ("garmentId", "baselineRevision", "candidateRevision")
    values = [target[field] for field in fields]
    if (any(not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value) for value in values)
            or values[1] == values[2]):
        raise ValueError("Specify the garment and two distinct revision IDs")
    return values[0]


def garment_revision_inspection(source, target, parameters, role):
    garment = garment_revision_config(parameters, target)
    fields = ("schema", "garmentId", "policyId", "policySha256", "design", "verdict", "nonconformanceCount")
    if (not isinstance(source, dict) or not set(fields) <= source.keys() or
            source["schema"] != "panai.garment-inspection.v1" or source["garmentId"] != garment or
            not isinstance(source.get("checks"), list) or not 1 <= len(source["checks"]) <= 122):
        raise ValueError("Rerun both native garment inspections with design comparison evidence")
    snapshot = {field: source[field] for field in fields}
    columns = ("scope", "target", "metric", "unit", "comparison", "limit", "observed", "status")
    snapshot["checks"] = [{column: row[column] for column in columns} for row in source["checks"]]
    return {**target, role: snapshot}, {
        "garmentId": garment, "revisionId": target[role + "Revision"], "policyId": source["policyId"],
        "verdict": source["verdict"], "nonconformanceCount": source["nonconformanceCount"]}


def garment_baseline_inspection(source, target, parameters):
    return garment_revision_inspection(source, target, parameters, "baseline")


def garment_candidate_inspection(source, target, parameters):
    return garment_revision_inspection(source, target, parameters, "candidate")


def rail_stop_config(parameters, target):
    record(parameters, ("releaseOn", "recipe"))
    if parameters["releaseOn"] not in ("arrival", "departure"):
        raise ValueError("Rail station operations require arrival or departure release")
    facility, horizon, recipe = arrival_config({"recipe": parameters["recipe"]}, target)
    return facility, horizon, recipe


def rail_station_times(rows, facility):
    if not isinstance(rows, list) or not 1 <= len(rows) <= 128:
        raise ValueError("Expected a native rail station-event schedule")
    stations = {}
    for item in rows:
        record(item, ("stationId", "arrivalMs", "departureMs"))
        station = item["stationId"]
        if not isinstance(station, str) or station in stations:
            raise ValueError("Rail station events need unique station IDs")
        arrival = item["arrivalMs"]
        departure = item["departureMs"]
        if arrival is not None:
            integer(arrival, 0, 7200000)
        if departure is not None:
            if arrival is None:
                raise ValueError("Rail departure requires a recorded arrival")
            integer(departure, arrival, 7200000)
        stations[station] = item
    if facility not in stations:
        raise ValueError(f"The train does not call at {facility}")
    return stations[facility]


def rail_stop_to_operations(source, target, parameters):
    facility, horizon, recipe = rail_stop_config(parameters, target)
    record(source, ("schema", "trainId", "routeComplete", "routeArrivalMs", "stations"))
    if source["schema"] != "panai.rail-station-events.v1":
        raise ValueError("Expected a native rail station-event schedule")
    gate = parameters["releaseOn"]
    time = rail_station_times(source["stations"], facility)[gate + "Ms"]
    jobs = []
    status = "unconfirmed"
    if time is not None:
        if time > horizon:
            status = "after-horizon"
        else:
            status = "released"
            jobs.append({"id": "rail-service", "arriveSeconds": time / 1000, "operations": recipe})
    evidence = {"stationId": facility, "trainId": source["trainId"], "clock": "shared-relative",
                "releaseOn": gate, "releaseMs": time, "status": status}
    return {**target, "jobs": jobs}, evidence


def rail_fleet_to_operations(source, target, parameters):
    facility, _, _ = rail_stop_config(parameters, target)
    record(source, ("schema", "trains", "headways"))
    trains = source["trains"]
    if source["schema"] != "panai.rail-fleet-events.v1" or not isinstance(trains, list) or not 2 <= len(trains) <= 32:
        raise ValueError("Expected native multi-train station events")
    jobs = []
    counts = dict.fromkeys(("released", "unconfirmed", "after-horizon"), 0)
    seen = set()
    for train in trains:
        record(train, ("trainId", "routeComplete", "routeArrivalMs", "stations", "assetId", "requestedDepartMs",
                       "actualDepartMs"))
        name = train["trainId"]
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,47}", name) or name in seen:
            raise ValueError("Fleet station events require unique train IDs")
        seen.add(name)
        run = {"schema": "panai.rail-station-events.v1",
               **{key: train[key] for key in ("trainId", "routeComplete", "routeArrivalMs", "stations")}}
        plan, evidence = rail_stop_to_operations(run, target, parameters)
        counts[evidence["status"]] += 1
        jobs.extend({**item, "id": name} for item in plan["jobs"])
    return {**target, "jobs": jobs}, {"stationId": facility, "clock": "shared-relative",
                                     "releaseOn": parameters["releaseOn"], "releasedJobs": counts["released"],
                                     "unconfirmedEvents": counts["unconfirmed"], "afterHorizonEvents": counts["after-horizon"]}


def rail_crowd_config(parameters, target):
    record(parameters, ("entranceId", "exitId", "passengersByTrain", "alightingDelaySeconds"))
    if (not isinstance(target, dict) or target.get("waves", []) != [] or
            {"railArrivals", "railDepartures", "unreleasedRailPassengers"}.intersection(target)):
        raise ValueError("Rail transfers require a station template without explicit crowd waves")
    station = target.get("stationId")
    if not isinstance(station, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", station):
        raise ValueError("Expected a rail station asset ID")
    for key, collection in (("entranceId", "entrances"), ("exitId", "exits")):
        rows = target.get(collection)
        if not isinstance(rows, list) or not any(isinstance(row, dict) and row.get("id")==parameters[key] for row in rows):
            raise ValueError("Requested crowd entrance or exit is absent from the station")
    passengers = parameters["passengersByTrain"]
    if (not isinstance(passengers, dict) or not 1 <= len(passengers) <= 32 or
            any(not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", name) for name in passengers)):
        raise ValueError("Specify passenger counts by train ID")
    total = sum(integer(value, 1, 1000) for value in passengers.values())
    if total > 1000:
        raise ValueError("Requested rail passenger demand exceeds 1000")
    delay = decimal(parameters["alightingDelaySeconds"], 0, 3600) * 1000
    step = decimal(target.get("stepSeconds"), .01, .1) * 1000
    if delay != delay.to_integral_value() or step != step.to_integral_value():
        raise ValueError("Arrival delays and crowd steps require millisecond precision")
    horizon = integer(target.get("steps"), 1, 60000) * int(step)
    return station, horizon, int(delay), passengers


def rail_to_crowd(source, target, parameters):
    station, horizon, delay, planned = rail_crowd_config(parameters, target)
    schema = source.get("schema") if isinstance(source, dict) else None
    if schema == "panai.rail-station-events.v1":
        record(source, ("schema", "trainId", "routeComplete", "routeArrivalMs", "stations"))
        trains = [source]
    elif schema == "panai.rail-fleet-events.v1":
        record(source, ("schema", "trains", "headways"))
        trains = source["trains"]
        if not isinstance(trains, list) or not 2 <= len(trains) <= 32:
            raise ValueError("Expected native multi-train station events")
        for train in trains:
            record(train, ("trainId", "routeComplete", "routeArrivalMs", "stations", "assetId", "requestedDepartMs",
                           "actualDepartMs"))
    else:
        raise ValueError("Expected native station arrivals for crowd transfer")
    indexed = {}
    for train in trains:
        name = train["trainId"]
        if not isinstance(name, str) or name in indexed:
            raise ValueError("Expected unique train IDs")
        indexed[name] = train
    if not planned.keys() <= indexed.keys():
        raise ValueError("Passenger demand references a train outside the upstream run")
    waves, arrivals, departures = [], {}, {}
    unconfirmed = late = released = 0
    for name, count in planned.items():
        stop = rail_station_times(indexed[name]["stations"], station)
        arrival = stop["arrivalMs"]
        if arrival is None:
            unconfirmed += count
        elif arrival + delay > horizon:
            late += count
        else:
            released += count
            arrivals[name] = arrival
            departures[name] = stop["departureMs"]
            waves.append({"id": name, "count": count, "entranceId": parameters["entranceId"],
                          "exitId": parameters["exitId"], "releaseSeconds": (arrival + delay)/1000})
    return {**target, "waves": waves, "railArrivals": arrivals, "railDepartures": departures,
            "unreleasedRailPassengers": unconfirmed + late}, {"stationId": station, "clock": "shared-relative",
                                      "plannedPassengers": released+unconfirmed+late, "releasedPassengers": released,
                                      "unconfirmedPassengers": unconfirmed, "afterHorizonPassengers": late,
                                      "alightingDelayMs": delay}


def crowd_dwell_config(parameters, target):
    record(parameters, ("stationId", "clearanceMarginSeconds"))
    station = parameters["stationId"]
    if not isinstance(target, dict) or not isinstance(target.get("trains"), dict) or not isinstance(target.get("stations"), list):
        raise ValueError("Clearance replay needs an original fleet timetable")
    matches = [row for row in target["stations"] if isinstance(row, dict) and row.get("id") == station]
    if not isinstance(station, str) or len(matches) != 1:
        raise ValueError("Clearance replay station must appear in the original timetable")
    margin = integer(parameters["clearanceMarginSeconds"], 0, 120)
    return station, decimal(matches[0]["dwellSeconds"], .1, 7200), margin


def crowd_clearance_to_dwell(source, target, parameters):
    station, default, margin = crowd_dwell_config(parameters, target)
    record(source, ("schema", "stationId", "horizonMs", "trains"))
    rows = source["trains"]
    if (source["schema"] != "panai.crowd-clearance.v1" or source["stationId"] != station or
            not isinstance(rows, list) or not 1 <= len(rows) <= 32):
        raise ValueError("Expected a complete native station clearance report")
    step = decimal(target["stepSeconds"], .05, 2)
    horizon = integer(source["horizonMs"], 1, 6000000)
    trains, applied = dict(target["trains"]), {}
    for row in rows:
        record(row, ("trainId", "arrivalMs", "planned", "exited", "lastExitMs"),
               ("departureMs", "exitedByDeparture", "clearanceMarginMs"))
        train_id = row["trainId"]
        if not isinstance(train_id, str) or train_id not in trains or train_id in applied:
            raise ValueError("Clearance report has an unknown or duplicated train")
        planned = integer(row["planned"], 1, 1000)
        if row["exited"] != planned or row["lastExitMs"] is None:
            raise ValueError("Incomplete passenger wave cannot set a dwell time")
        arrival = integer(row["arrivalMs"], 0, horizon)
        cleared = integer(row["lastExitMs"], arrival, horizon)
        plan = trains[train_id]
        overrides = dict(plan.get("stationDwellSeconds", {}))
        old = decimal(overrides[station], .1, 7200) if station in overrides else default
        required = Decimal(cleared - arrival) / 1000 + margin
        dwell = math.ceil(max(old, required) / step) * step
        if dwell > 7200:
            raise ValueError("Clearance dwell exceeds the native station timetable range")
        trains[train_id] = {**plan, "stationDwellSeconds": {**overrides, station: float(dwell)}}
        applied[train_id] = {"previousDwellSeconds": float(old), "dwellSeconds": float(dwell),
                             "observedClearanceMs": cleared - arrival}
    return {**target, "trains": trains}, {"stationId": station, "dwellByTrain": applied}


def pump_energy_config(parameters, target):
    record(parameters, ("busEfficiency", "windowsPerPeriod"))
    if not isinstance(target, dict) or target.get("periods", []) != []:
        raise ValueError("Pump transfer requires a battery template without manually specified periods")
    battery = target.get("batteryId")
    if not isinstance(battery, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", battery):
        raise ValueError("Pump transfer requires a stable battery ID")
    return float(decimal(parameters["busEfficiency"], .01, 1)), integer(parameters["windowsPerPeriod"], 1, 10000)


def pump_energy_to_battery(source, target, parameters):
    efficiency, group = pump_energy_config(parameters, target)
    record(source, ("schema", "tankId", "startSeconds", "stepSeconds", "windowEnergyKWh"))
    if source["schema"] != "panai.pump-energy.v1":
        raise ValueError("Unexpected pump energy schema")
    start = float(decimal(source["startSeconds"], 0, 1e12))
    dt = integer(source["stepSeconds"], 1, 3600)
    windows = source["windowEnergyKWh"]
    if not isinstance(windows, list) or not 1 <= len(windows) <= 10000:
        raise ValueError("Expected 1 to 10000 pump energy windows")
    if math.ceil(len(windows) / group) > 128:
        raise ValueError("Increase windowsPerPeriod to fit the battery's 128-period limit")
    energy = [float(decimal(value, 0, 1e12)) for value in windows]
    periods = []
    for offset in range(0, len(energy), group):
        chunk = energy[offset:offset + group]
        duration = dt * len(chunk)
        watts = math.fsum(chunk) * 3600000 / (efficiency * duration)
        periods.append({"durationSeconds": duration, "powerW": watts})
    return {**target, "periods": periods}, {
        "tankId": source["tankId"], "batteryId": target["batteryId"], "sourceStartSeconds": start,
        "sourceWindowSeconds": dt, "sourceWindows": len(windows), "windowsPerPeriod": group,
        "busEfficiency": efficiency, "pumpDemandWh": math.fsum(energy) * 1000,
        "batteryDemandWh": math.fsum(energy) * 1000 / efficiency,
    }


def electrical_load_config(parameters, target):
    record(parameters, ("busEfficiency",))
    if not isinstance(target, dict) or target.get("periods", []) != []:
        raise ValueError("Electrical load requires a battery template without manual periods")
    battery = target.get("batteryId")
    if not isinstance(battery, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", battery):
        raise ValueError("Electrical load requires a stable battery ID")
    return float(decimal(parameters["busEfficiency"], .01, 1))


def orbit_array_battery_config(parameters, target):
    record(parameters, ("satelliteId", "periodSeconds", "loadW", "solarBusEfficiency"))
    battery = target.get("batteryId") if isinstance(target, dict) else None
    satellite = parameters["satelliteId"]
    if (any(not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value) for value in (battery, satellite))
            or target.get("periods", []) != []):
        raise ValueError("Onboard array transfer needs a satellite and a battery template without manual power periods")
    step = integer(parameters["periodSeconds"], 1, 3600)
    efficiency = float(decimal(parameters["solarBusEfficiency"], .01, 1.))
    load = parameters["loadW"]
    if isinstance(load, list):
        if not 1 <= len(load) <= 128:
            raise ValueError("Provide 1 to 128 onboard electrical load values")
        load = [float(decimal(value, 0, 1e9)) for value in load]
    else:
        load = float(decimal(load, 0, 1e9))
    return battery, satellite, step, efficiency, load


def linear_energy_bins(samples, period):
    first, last = samples[0][0], samples[-1][0]
    return linear_energy_edges(samples, [*range(first, last, period), last])


def linear_energy_edges(samples, edges):
    index = 0
    for start, stop in zip(edges, edges[1:]):
        cursor = start
        energies = []
        while cursor < stop:
            left, power_left = samples[index]
            right, power_right = samples[index+1]
            end = min(stop, right)
            slope = (power_right - power_left) / (right - left)
            first_w = power_left + slope * (cursor - left)
            last_w = power_left + slope * (end - left)
            energies.append((first_w + last_w) * (end - cursor) / 7200)
            cursor = end
            if cursor == right:
                index += 1
        yield stop - start, math.fsum(energies)


def orbit_signal_samples(raw, limit):
    if not isinstance(raw, list) or not 2 <= len(raw) <= 20001:
        raise ValueError("Expected bounded native orbital signal samples")
    samples = []
    for row in raw:
        if not isinstance(row, list) or len(row) != 2:
            raise ValueError("Expected an epoch offset and orbital signal value")
        offset = integer(row[0], -604800, 604800)
        if samples and not 1 <= offset - samples[-1][0] <= 60:
            raise ValueError("Orbital sample time must increase within the native cadence")
        samples.append((offset, float(decimal(row[1], 0, limit))))
    return samples


def orbit_array_to_battery(source, target, parameters):
    battery, satellite, step, efficiency, load = orbit_array_battery_config(parameters, target)
    record(source, ("schema", "satelliteId", "ephemerisSha256", "startAt", "endAt", "availableWh", "samples"))
    if source["schema"] != "panai.orbit-array-power.v1" or source["satelliteId"] != satellite:
        raise ValueError("Onboard array power must come from the selected satellite")
    samples = orbit_signal_samples(source["samples"], 1e9)
    count = math.ceil((samples[-1][0] - samples[0][0]) / step)
    if count > 128:
        raise ValueError("Choose a period length that produces at most 128 battery intervals")
    if isinstance(load, list) and len(load) != count:
        raise ValueError("The onboard load profile must match every battery interval")
    if not isinstance(load, list):
        load = [load] * count
    bins = list(linear_energy_bins(samples, step))
    array_wh = math.fsum(energy for _, energy in bins)
    if not math.isclose(array_wh, float(decimal(source["availableWh"], 0, 1e12)), abs_tol=1e-9, rel_tol=1e-9):
        raise ValueError("Array integration does not close with archived available energy")
    maximum_w = 25 * integer(target.get("seriesCells"), 1, 256) * integer(target.get("parallelCells"), 1, 256)
    periods = []
    for (duration, energy), demand in zip(bins, load, strict=True):
        net = demand - energy * efficiency * 3600 / duration
        if abs(net) > maximum_w:
            raise ValueError("Array and load imply terminal power outside the modeled battery range")
        periods.append({"durationSeconds": duration, "powerW": net})
    return {**target, "periods": periods}, {
        "satelliteId": satellite, "batteryId": battery, "startAt": source["startAt"], "endAt": source["endAt"],
        "ephemerisSha256": source["ephemerisSha256"], "periodCount": count, "arrayAvailableWh": array_wh,
        "arrayOnBusWh": array_wh * efficiency,
        "loadWh": math.fsum(demand * period["durationSeconds"] / 3600
                             for demand, period in zip(load, periods, strict=True))}


def spacecraft_thermal_config(parameters, target):
    record(parameters, ("periodSeconds",))
    record(target, ("schemaVersion", "satelliteId", "body"), ("thermostat",))
    integer(target["schemaVersion"], 1, 1)
    asset = target["satelliteId"]
    if not isinstance(asset, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", asset):
        raise ValueError("Spacecraft thermal forcing requires a stable satellite ID")
    return asset, integer(parameters["periodSeconds"], 1, 3600)


def orbit_irradiance_to_thermal(source, target, parameters):
    asset, period = spacecraft_thermal_config(parameters, target)
    record(source, ("schema", "satelliteId", "ephemerisSha256", "startAt", "endAt", "fluenceWhPerM2", "samples"))
    if source["schema"] != "panai.orbit-irradiance.v1" or source["satelliteId"] != asset:
        raise ValueError("Orbital irradiance must belong to the selected spacecraft")
    samples = orbit_signal_samples(source["samples"], 5000)
    duration = samples[-1][0] - samples[0][0]
    count = math.ceil(duration / period)
    if duration > 86400 or count > 2600:
        raise ValueError("Choose a thermal period that produces at most 2600 intervals across the orbit")
    bins = list(linear_energy_bins(samples, period))
    fluence = math.fsum(energy for _, energy in bins)
    if not math.isclose(fluence, float(decimal(source["fluenceWhPerM2"], 0, 1e9)), rel_tol=1e-9, abs_tol=1e-8):
        raise ValueError("Thermal forcing does not close with archived orbital irradiation")
    forcing = {"periodSeconds": period, "lastDurationSeconds": bins[-1][0], "startAt": source["startAt"],
               "endAt": source["endAt"], "irradianceWPerM2": [energy * 3600 / seconds for seconds, energy in bins]}
    return {**target, "forcing": forcing}, {
        "satelliteId": asset, "startAt": source["startAt"], "endAt": source["endAt"], "intervalCount": count,
        "periodSeconds": period, "fluenceWhPerM2": fluence, "ephemerisSha256": source["ephemerisSha256"]}


def spacecraft_heater_battery_config(parameters, target):
    record(parameters, ("satelliteId", "busEfficiency"), ("basePowerW",))
    battery = target.get("batteryId") if isinstance(target, dict) else None
    satellite = parameters["satelliteId"]
    if (any(not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value) for value in (battery, satellite))
            or target.get("periods", []) != []):
        raise ValueError("Heater supply requires a satellite and a battery template without manual power periods")
    efficiency = float(decimal(parameters["busEfficiency"], .01, 1.))
    base = float(decimal(parameters.get("basePowerW", 0.), 0., 1e9))
    return battery, satellite, efficiency, base


def spacecraft_heater_periods(source, satellite):
    record(source, ("schema", "satelliteId", "durationSeconds", "heaterWh", "intervals"))
    if source["schema"] != "panai.spacecraft-heater-load.v1" or source["satelliteId"] != satellite:
        raise ValueError("Heater load must come from the selected spacecraft")
    horizon = integer(source["durationSeconds"], 1, 86400)
    intervals = source["intervals"]
    if not isinstance(intervals, list) or not 1 <= len(intervals) <= 128:
        raise ValueError("PyBaMM accepts at most 128 exact heater power periods")
    periods = []
    elapsed = 0.
    for span in intervals:
        if not isinstance(span, list) or len(span) != 3:
            raise ValueError("Expected original heater interval start, duration and watts")
        start = float(decimal(span[0], 0., horizon))
        duration = float(decimal(span[1], .1, horizon))
        load = float(decimal(span[2], 0., 1e9))
        if not math.isclose(elapsed, start, abs_tol=1e-7, rel_tol=0.) or start + duration > horizon + 1e-7:
            raise ValueError("Heater intervals must cover the whole thermal run without gaps")
        periods.append((start, duration, load))
        elapsed = start + duration
    heater = math.fsum(load * duration / 3600 for _, duration, load in periods)
    if (not math.isclose(elapsed, horizon, abs_tol=1e-7, rel_tol=0.) or
            not math.isclose(heater, float(decimal(source["heaterWh"], 0., 1e12)), abs_tol=1e-8, rel_tol=1e-9)):
        raise ValueError("Heater periods must close with the thermal source clock and energy")
    return horizon, periods, heater


def spacecraft_heater_to_battery(source, target, parameters):
    battery, satellite, efficiency, base = spacecraft_heater_battery_config(parameters, target)
    horizon, spans, heater = spacecraft_heater_periods(source, satellite)
    maximum_w = 25 * integer(target.get("seriesCells"), 1, 256) * integer(target.get("parallelCells"), 1, 256)
    periods = [{"durationSeconds": duration, "powerW": (base + load) / efficiency} for _, duration, load in spans]
    if any(period["powerW"] > maximum_w for period in periods):
        raise ValueError("Heater and base load exceed the modeled battery terminal power range")
    return {**target, "periods": periods}, {"satelliteId": satellite, "batteryId": battery,
        "heaterWh": heater, "baseLoadWh": base * horizon / 3600,
        "batteryDemandWh": (heater + base * horizon / 3600) / efficiency, "durationSeconds": horizon}


def shared_array_config(parameters, target):
    record(parameters, ("satelliteId", "periodSeconds", "basePowerW", "solarBusEfficiency", "loadBusEfficiency"))
    battery, satellite, period, solar, base = orbit_array_battery_config({
        "satelliteId": parameters["satelliteId"], "periodSeconds": parameters["periodSeconds"],
        "loadW": float(decimal(parameters["basePowerW"], 0., 1e9)),
        "solarBusEfficiency": parameters["solarBusEfficiency"]}, target)
    if {"sharedArray", "sharedHeater"} & target.keys():
        raise ValueError("Shared bus inputs must be provided by native result bindings")
    return battery, satellite, period, solar, base, float(decimal(parameters["loadBusEfficiency"], .01, 1.))


def shared_heater_config(parameters, target):
    record(parameters, ("satelliteId",))
    pair = spacecraft_heater_battery_config({**parameters, "busEfficiency": 1.}, target)[:2]
    if {"sharedArray", "sharedHeater"} & target.keys():
        raise ValueError("Shared bus inputs must be provided by native result bindings")
    return pair


def orbit_array_to_shared_bus(source, target, parameters):
    battery, satellite, period, solar, base, load_efficiency = shared_array_config(parameters, target)
    record(source, ("schema", "satelliteId", "ephemerisSha256", "startAt", "endAt", "availableWh", "samples"))
    if source["schema"] != "panai.orbit-array-power.v1" or source["satelliteId"] != satellite:
        raise ValueError("Shared bus array power must come from the selected spacecraft")
    samples = orbit_signal_samples(source["samples"], 1e9)
    first = samples[0][0]
    array = {"samples": [(time - first, power) for time, power in samples], "satelliteId": satellite,
             "availableWh": float(decimal(source["availableWh"], 0., 1e12)),
             "periodSeconds": period, "solarBusEfficiency": solar, "loadBusEfficiency": load_efficiency,
             "basePowerW": base}
    return {**target, "sharedArray": array}, {"satelliteId": satellite, "batteryId": battery, "startAt": source["startAt"],
        "endAt": source["endAt"], "ephemerisSha256": source["ephemerisSha256"]}


def spacecraft_heater_to_shared_bus(source, target, parameters):
    battery, satellite = shared_heater_config(parameters, target)
    horizon, intervals, heater = spacecraft_heater_periods(source, satellite)
    return {**target, "sharedHeater": {"satelliteId": satellite, "intervals": intervals, "horizon": horizon,
                                       "heaterWh": heater}}, {"satelliteId": satellite, "batteryId": battery, "heaterWh": heater}


def resolve_spacecraft_shared_bus(effective):
    array, heater = effective["sharedArray"], effective["sharedHeater"]
    horizon = heater["horizon"]
    if array["satelliteId"] != heater["satelliteId"] or array["samples"][-1][0] != horizon:
        raise ValueError("Shared bus requires the same spacecraft and complete matching source clocks")
    heater_edges = [start for start, _, _ in heater["intervals"]] + [horizon]
    period = array["periodSeconds"]
    if math.ceil(horizon / period) > 128:
        raise ValueError("Choose a larger power interval to fit the native battery schedule")
    grid = [edge for edge in range(period, horizon, period)
            if all(abs(edge - event) >= .1 for event in heater_edges)]
    edges = sorted({*heater_edges, *grid})
    if len(edges) - 1 > 128:
        raise ValueError("Shared bus power plan exceeds 128 native battery intervals after retaining heater events")
    if "parallelCandidates" in effective:
        candidates = effective["parallelCandidates"]
        if not isinstance(candidates, list) or not 1 <= len(candidates) <= 16:
            raise ValueError("Choose a bounded list of parallel-count candidates")
        parallel = max(integer(value, 1, 256) for value in candidates)
    else:
        parallel = integer(effective.get("parallelCells"), 1, 256)
    maximum_w = 25 * integer(effective.get("seriesCells"), 1, 256) * parallel
    periods, energies = [], []
    heater_index = 0
    for start, (length, energy) in zip(edges[:-1], linear_energy_edges(array["samples"], edges), strict=True):
        if length < .1:
            raise ValueError("A heater event interval is shorter than the native 0.1 s minimum period")
        while start >= heater_edges[heater_index+1]:
            heater_index += 1
        power = ((heater["intervals"][heater_index][2] + array["basePowerW"]) / array["loadBusEfficiency"]
                 - energy * array["solarBusEfficiency"] * 3600 / length)
        if abs(power) > maximum_w:
            raise ValueError("Shared bus power exceeds the native modeled battery range")
        energies.append(energy)
        periods.append({"durationSeconds": length, "powerW": power})
    total = math.fsum(energies)
    if not math.isclose(total, array["availableWh"], abs_tol=1e-9, rel_tol=1e-9):
        raise ValueError("Shared bus solar integration does not close with archived generation")
    inputs = {key: value for key, value in effective.items() if key not in ("sharedArray", "sharedHeater")}
    return {**inputs, "periods": periods}, {"periodCount": len(periods), "arrayAvailableWh": total,
        "arrayOnBusWh": total * array["solarBusEfficiency"], "heaterWh": heater["heaterWh"],
        "baseLoadWh": array["basePowerW"] * horizon / 3600,
        "batteryNetWh": math.fsum(row["durationSeconds"] * row["powerW"] / 3600 for row in periods)}


def spacecraft_cutoff_config(parameters, target):
    record(parameters, ())
    record(target, ("schemaVersion", "satelliteId"))
    integer(target["schemaVersion"], 1, 1)
    asset = target["satelliteId"]
    if not isinstance(asset, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", asset):
        raise ValueError("Thermal cutoff replay requires the original satellite ID")
    return asset


def spacecraft_cutoff_to_thermal(source, target, parameters):
    if source.get("schema") != "panai.battery-supply.v1" or "thermostat" not in target or "powerCutoff" in target:
        raise ValueError("Thermal cutoff replay requires the original heated spacecraft")
    cutoff = {key: source[key] for key in ("suppliedUntilSeconds", "termination", "expectedHeaterWh")}
    return {**target, "powerCutoff": cutoff}, {"satelliteId": target["satelliteId"], "batteryId": source["batteryId"],
                                                **cutoff}


def battery_selection_config(parameters, target):
    record(parameters, ())
    record(target, ("schemaVersion", "batteryId"))
    integer(target["schemaVersion"], 1, 1)
    battery = target["batteryId"]
    if not isinstance(battery, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", battery):
        raise ValueError("Selected pack replay requires the original battery ID")
    return battery


def battery_selection_to_battery(source, target, parameters):
    battery = battery_selection_config(parameters, target)
    record(source, ("schemaVersion", "batteryId", "model", "parameterSet", "seriesCells", "parallelCells",
                    "initialSoc", "temperatureK", "sampleSeconds", "periods", "minimumPackVoltageV"))
    if source["batteryId"] != battery:
        raise ValueError("Selected pack does not belong to the specified battery asset")
    return source, {key: source[key] for key in ("batteryId", "seriesCells", "parallelCells", "minimumPackVoltageV")}


def electrical_load_to_battery(source, target, parameters):
    efficiency = electrical_load_config(parameters, target)
    record(source, ("schema", "sourceKind", "sourceId", "startAt", "horizonSeconds", "energyWh", "intervals"))
    if source["schema"] != "panai.electrical-load.v1" or source["sourceKind"] not in (
            "hydraulic-pumps", "building-heat-pump", "groundwater-pumps"):
        raise ValueError("Unexpected electrical load source")
    horizon = integer(source["horizonSeconds"], 1, 604800)
    intervals = source["intervals"]
    if not isinstance(intervals, list) or not 1 <= len(intervals) <= 20000:
        raise ValueError("Expected a bounded event load")
    periods, energies = [], []
    elapsed = 0
    for span in intervals:
        if not isinstance(span, list) or len(span) != 3:
            raise ValueError("Each load interval must contain start, duration and wattage")
        start = integer(span[0], 0, horizon)
        duration = integer(span[1], 1, horizon)
        watts = float(decimal(span[2], 0, 1e9))
        if start != elapsed or elapsed+duration > horizon:
            raise ValueError("Electrical load intervals must cover the run without overlaps or gaps")
        elapsed += duration
        energies.append(watts * duration / 3600)
        power = watts / efficiency
        if periods and periods[-1]["powerW"] == power:
            periods[-1]["durationSeconds"] += duration
        else:
            periods.append({"durationSeconds": duration, "powerW": power})
    energy = math.fsum(energies)
    stored = float(decimal(source["energyWh"], 0, 1e15))
    if elapsed != horizon or not math.isclose(energy, stored, abs_tol=1e-7, rel_tol=1e-9):
        raise ValueError("Electrical load time or energy does not match its source report")
    if len(periods) > 128:
        raise ValueError("Electrical load exceeds 128 distinct power periods; split the study without averaging peaks")
    return {**target, "periods": periods}, {
        "sourceId": source["sourceId"], "sourceKind": source["sourceKind"],
        "sourceStartAt": source["startAt"], "sourceIntervals": len(intervals),
        "batteryId": target["batteryId"], "batteryPeriods": len(periods), "durationSeconds": horizon,
        "busEfficiency": efficiency, "loadEnergyWh": energy, "batteryDemandWh": energy / efficiency,
    }


def cold_load_to_battery(source, target, parameters):
    efficiency = electrical_load_config(parameters, target)
    record(source, ("schema", "storeId", "durationSeconds", "energyWh", "periods"))
    periods = source["periods"]
    if (source["schema"] != "panai.cold-battery-load.v1" or not isinstance(source["storeId"], str) or
            not isinstance(periods, list) or not 1 <= len(periods) <= 128):
        raise ValueError("Battery load needs a cold-storage power schedule")
    scheduled = []
    for item in periods:
        record(item, ("durationSeconds", "powerW"))
        scheduled.append({"durationSeconds": float(decimal(item["durationSeconds"], .1, 604800)),
                          "powerW": float(decimal(item["powerW"], 0, 1e9)) / efficiency})
    horizon = float(decimal(source["durationSeconds"], .1, 604800))
    energy = float(decimal(source["energyWh"], 0, 1e12))
    demand = math.fsum(row["durationSeconds"] * row["powerW"] for row in scheduled) / 3600
    if (not math.isclose(horizon, math.fsum(row["durationSeconds"] for row in scheduled), abs_tol=1e-7) or
            not math.isclose(energy, demand * efficiency, rel_tol=1e-9, abs_tol=1e-7)):
        raise ValueError("Cold-storage load schedule does not close in time and energy")
    return {**target, "periods": scheduled}, {"storeId": source["storeId"], "batteryId": target["batteryId"],
        "durationSeconds": horizon, "busEfficiency": efficiency, "loadEnergyWh": energy,
        "batteryDemandWh": demand}


def cold_battery_replay_config(parameters, target):
    record(parameters, ())
    record(target, ("schemaVersion", "storeId"))
    integer(target["schemaVersion"], 1, 1)
    if not isinstance(target["storeId"], str):
        raise ValueError("Cold-storage battery replay requires the original store ID")
    return target["storeId"]


def cold_battery_to_storage(source, target, _parameters):
    # The platform has already restored the archived baseline and checked its battery load.
    cutoff = source["suppliedUntilSeconds"]
    delivered = source["deliveredColdLoadWh"]
    effective = {key: value for key, value in target.items() if key != "exportBatteryLoad"}
    return {**effective, "batterySupply": {"cutoffSeconds": cutoff, "deliveredWh": delivered}}, {
        "batteryId": source["batteryId"], "batterySuppliedUntilSeconds": cutoff,
        "termination": source["termination"], "deliveredColdLoadWh": delivered}


def drive_cycle_config(parameters, target):
    record(parameters, ())
    vehicle = target.get("vehicleId") if isinstance(target, dict) else None
    if not isinstance(vehicle, str) or "cycle" in target:
        raise ValueError("Drive-cycle transfer requires a vehicle template without an embedded cycle")
    return vehicle


def drive_cycle_to_vehicle(source, target, parameters):
    vehicle = drive_cycle_config(parameters, target)
    record(source, ("schema", "stepMs", "cycles"))
    if source["schema"] != "panai.traffic-drive-cycle.v1" or not isinstance(source["cycles"], list):
        raise ValueError("Expected native SUMO drive cycles")
    step = integer(source["stepMs"], 50, 2000)
    if step != 1000:
        raise ValueError("FASTSim replay requires native SUMO frames at one-second intervals")
    matches = [item for item in source["cycles"] if isinstance(item, dict) and item.get("vehicleId") == vehicle]
    if len(matches) != 1:
        raise ValueError(f"No unique native drive cycle was published for {vehicle}")
    item = record(matches[0], ("vehicleId", "status", "samples"), ("facilityId", "arrivalMs", "departureMs", "laneIds"))
    samples = item["samples"]
    if item["status"] not in ("arrived", "in-progress") or not isinstance(samples, list) or not 2 <= len(samples) <= 2400:
        raise ValueError("Vehicle has no continuous observed drive cycle")
    output = []
    first = None
    for row in samples:
        if not isinstance(row, list) or len(row) != 3:
            raise ValueError("Drive cycle samples require time, speed and slope")
        millis = integer(row[0], 0, 4800000)
        if first is None:
            first = millis
        if millis != first + len(output) * step:
            raise ValueError("Vehicle trajectory samples have a gap or overlap")
        output.append([float(decimal(row[1], 0, 90)), float(decimal(row[2], -35, 35))])
    cycle = {"sourceStartMs": first, "stepMs": step, "status": item["status"], "samples": output}
    if "facilityId" in item and "arrivalMs" in item:
        cycle["destination"] = {"facilityId": item["facilityId"], "arrivalMs": item["arrivalMs"]}
    return {**target, "cycle": cycle}, {"vehicleId": vehicle, "sourceStartMs": first, "stepMs": step,
                                       "sampleCount": len(output), "status": item["status"]}


def route_cold_config(parameters, target):
    record(parameters, ("vehicleId", "trafficStartMs", "roads"))
    if (not isinstance(target, dict) or "routeExposure" in target or not isinstance(target.get("storeId"), str) or
            not isinstance(target.get("phases"), list) or not target["phases"]):
        raise ValueError("Transport exposure requires a cold-chain template with base phases")
    start = integer(target.get("scenarioStartMs"), 0, 31536000000)
    origin = integer(parameters["trafficStartMs"], 0, 31536000000)
    vehicle = parameters["vehicleId"]
    if not isinstance(vehicle, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", vehicle):
        raise ValueError("Select a native SUMO vehicle ID")
    roads = parameters["roads"]
    if not isinstance(roads, dict) or not 1 <= len(roads) <= 256:
        raise ValueError("Provide thermal boundary conditions by observed SUMO road ID")
    for road, boundary in roads.items():
        if not isinstance(road, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", road):
            raise ValueError("Invalid road ID in transport thermal boundaries")
        record(boundary, ("ambientK", "ambientRH", "solarAbsorbedW"), ("speedExchangeWKPerMps",))
        decimal(boundary["ambientK"], 235, 350)
        decimal(boundary["ambientRH"], 0, 1)
        decimal(boundary["solarAbsorbedW"], 0, 1e6)
        decimal(boundary.get("speedExchangeWKPerMps", 0), 0, 10000)
    return target["storeId"], start, origin, vehicle


def route_to_cold_storage(source, target, parameters):
    store, start, origin, vehicle = route_cold_config(parameters, target)
    record(source, ("schema", "stepMs", "cycles"))
    if source["schema"] != "panai.traffic-drive-cycle.v1" or not isinstance(source["cycles"], list):
        raise ValueError("Refrigerated routes require a native SUMO drive cycle")
    matches = [item for item in source["cycles"] if isinstance(item, dict) and item.get("vehicleId") == vehicle]
    if len(matches) != 1:
        raise ValueError("Refrigerated route requires one observed vehicle")
    trip = record(matches[0], ("vehicleId", "status", "samples", "laneIds", "departureMs", "arrivalMs", "facilityId"))
    if trip["status"] != "arrived":
        raise ValueError("Refrigerated route requires an observed terminal arrival")
    step = integer(source["stepMs"], 50, 2000)
    departure = integer(trip["departureMs"], 0, 4800000)
    arrival = integer(trip["arrivalMs"], departure + 1, 4800000)
    if origin + departure < start:
        raise ValueError("Vehicle departed before the cold-chain scenario start")
    samples, lanes = trip["samples"], trip["laneIds"]
    if not isinstance(samples, list) or not isinstance(lanes, list) or not 1 <= len(samples) == len(lanes) <= 2400:
        raise ValueError("Refrigerated routes require a lane for each native SUMO frame")
    roads, segments, previous_road = parameters["roads"], [], None
    road_table = [{"roadId": name, **boundary} for name, boundary in roads.items()]
    road_indices = {item["roadId"]: index for index, item in enumerate(road_table)}
    stopped_ms = 0
    for index, (sample, lane) in enumerate(zip(samples, lanes, strict=True)):
        expected = departure + index * step
        if not isinstance(sample, (tuple, list)) or len(sample) != 3 or sample[0] != expected or expected > arrival:
            raise ValueError("Route frames must form a continuous observed trip from departure")
        if not isinstance(lane, str):
            raise ValueError("Route frame lacks a lane ID")
        road, _, lane_number = lane.rpartition("_")
        if lane.startswith(":"):
            road = previous_road
        if road not in roads or not lane_number.isdigit():
            raise ValueError("Every observed road requires thermal boundary conditions")
        previous_road = road
        end = min(expected + step, arrival)
        if end == expected:
            continue
        speed = float(decimal(sample[1], 0, 90))
        stopped_ms += end - expected if speed <= .1 else 0
        thermal = [road_indices[road], speed * roads[road].get("speedExchangeWKPerMps", 0)]
        end_ms = origin + end - start
        if segments and segments[-1][1:] == thermal:
            segments[-1][0] = end_ms
        else:
            segments.append([end_ms, *thermal])
    if not segments or segments[-1][0] != origin + arrival - start:
        raise ValueError("Native SUMO frames do not cover the observed arrival")
    evidence = {"storeId": store, "vehicleId": vehicle, "facilityId": trip["facilityId"],
                "scenarioDepartureMs": origin + departure, "scenarioArrivalMs": origin + arrival,
                "stationaryTravelMs": stopped_ms}
    exposure = {**evidence, "departureOffsetMs": origin + departure - start, "roads": road_table, "segments": segments}
    return {**target, "routeExposure": exposure}, evidence


def road_weather_config(parameters, target):
    record(parameters, ("frameId", "roads"))
    if (not isinstance(target, dict) or "routeWeather" in target or
            not isinstance(target.get("scenarioOriginAt"), str) or
            not isinstance(target.get("storeId"), str)):
        raise ValueError("Road weather needs a cold-chain template with a UTC scenario origin")
    frame = parameters["frameId"]
    if not isinstance(frame, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", frame):
        raise ValueError("Identify the projected weather grid reference frame")
    roads = parameters["roads"]
    if not isinstance(roads, dict) or not 1 <= len(roads) <= 64:
        raise ValueError("Map 1 to 64 roads to weather sample sites")
    for road, link in roads.items():
        record(link, ("siteId", "effectiveSolarAreaM2"))
        if (not isinstance(road, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", road) or
                not isinstance(link["siteId"], str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", link["siteId"])):
            raise ValueError("Roads and weather sites require stable identifiers")
        decimal(link["effectiveSolarAreaM2"], 0, 500)
    return target["storeId"]


def road_weather_to_storage(source, target, parameters):
    store = road_weather_config(parameters, target)
    record(source, ("schema", "frameId", "source", "startAt", "sampleClock", "sites"), ("windHeightM",))
    if (source["schema"] != "panai.site-weather.v1" or source["frameId"] != parameters["frameId"] or
            source["startAt"] != target["scenarioOriginAt"] or not isinstance(source["sites"], dict)):
        raise ValueError("Cold-chain weather requires the original frame and common UTC origin")
    clock = record(source["sampleClock"], ("firstOffsetMs", "stepMs", "count"))
    count = integer(clock["count"], 2, 256)
    integer(clock["firstOffsetMs"], 0, 604800000)
    integer(clock["stepMs"], 1, 86400000)
    samples = {}
    for road, link in parameters["roads"].items():
        site = record(source["sites"].get(link["siteId"]), ("xM", "yM", "samples"), ("windSamples",))
        rows = site["samples"]
        if not isinstance(rows, list) or len(rows) != count:
            raise ValueError("Missing weather samples for a mapped road")
        area = float(link["effectiveSolarAreaM2"])
        normalized = []
        for row in rows:
            if not isinstance(row, list) or len(row) != 3:
                raise ValueError("Weather site needs temperature, humidity and shortwave vectors")
            ambient = float(decimal(row[0], 235, 350))
            humidity = float(decimal(row[1], 0, 1))
            solar = area * float(decimal(row[2], 0, 2000))
            normalized.append([ambient, humidity, solar])
        samples[road] = normalized
    exposure = {"startAt": source["startAt"], "sampleClock": clock, "roads": samples}
    return {**target, "routeWeather": exposure}, {"storeId": store, "frameId": source["frameId"],
        "scenarioOriginAt": source["startAt"], "siteByRoad": {road: link["siteId"] for road, link in parameters["roads"].items()}}


def solar_weather_config(parameters, target):
    return renewable_weather_config(parameters, target, "pvId")


def wind_weather_config(parameters, target):
    return renewable_weather_config(parameters, target, "windId")


def renewable_weather_config(parameters, target, id_field):
    record(parameters, ("frameId", "siteId"))
    if not isinstance(target, dict) or "weather" in target or not isinstance(target.get(id_field), str):
        raise ValueError("Generation weather transfer requires a template without manual weather")
    for key in ("frameId", "siteId"):
        value = parameters[key]
        if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
            raise ValueError("Generation weather requires stable frame and site IDs")
    return target[id_field]


def renewable_weather_site(source, parameters):
    record(source, ("schema", "frameId", "source", "startAt", "sampleClock", "sites"), ("windHeightM",))
    if (source["schema"] != "panai.site-weather.v1" or source["frameId"] != parameters["frameId"] or
            not isinstance(source["sites"], dict)):
        raise ValueError("Generation weather requires a sampled site in the expected frame")
    site_id = parameters["siteId"]
    site = record(source["sites"].get(site_id), ("xM", "yM", "samples"), ("windSamples",))
    weather = {"frameId": source["frameId"], "startAt": source["startAt"], "siteId": site_id,
               "sampleClock": source["sampleClock"], "samples": site["samples"]}
    return weather, site, {"frameId": source["frameId"], "siteId": site_id, "weatherStartAt": source["startAt"]}


def weather_to_solar(source, target, parameters):
    pv_id = solar_weather_config(parameters, target)
    weather, _, evidence = renewable_weather_site(source, parameters)
    return {**target, "weather": weather}, {**evidence, "pvId": pv_id}


def weather_to_wind(source, target, parameters):
    wind_id = wind_weather_config(parameters, target)
    weather, site, evidence = renewable_weather_site(source, parameters)
    wind, air = site.get("windSamples"), weather["samples"]
    if "windHeightM" not in source or not isinstance(wind, list) or not isinstance(air, list) or len(wind) != len(air):
        raise ValueError("The selected wind site must have wind and pressure samples on the source clock")
    samples = []
    for temperature, wind_vector in zip(air, wind, strict=True):
        if not isinstance(temperature, list) or len(temperature) != 3 or not isinstance(wind_vector, list) or len(wind_vector) != 3:
            raise ValueError("Invalid site weather vector for wind generation")
        samples.append([temperature[0], *wind_vector])
    return {**target, "weather": {**weather, "heightM": source["windHeightM"], "samples": samples}}, {
        **evidence, "windId": wind_id, "windHeightM": source["windHeightM"]}


def pv_grid_config(parameters, target):
    return renewable_grid_config(parameters, target, "pvId")


def wind_grid_config(parameters, target):
    return renewable_grid_config(parameters, target, "windId")


def renewable_grid_config(parameters, target, id_field):
    record(parameters, ("generatorId", id_field))
    for key in ("generatorId", id_field):
        value = parameters[key]
        if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
            raise ValueError("Renewable dispatch requires stable generator and plant asset IDs")
    if not isinstance(target, dict) or not isinstance(target.get("gridId"), str):
        raise ValueError("Renewable dispatch requires a grid template")
    generators = target.get("generators")
    matches = [item for item in generators if isinstance(item, dict) and item.get("id") == parameters["generatorId"]
               ] if isinstance(generators, list) else []
    if len(matches) != 1 or "availability" in matches[0]:
        raise ValueError("Connect renewable power to one generator without manual availability")
    return (target["gridId"], parameters[id_field], float(decimal(matches[0]["capacityKW"], .001, 1e6)),
            integer(target.get("stepSeconds"), 1, 3600), integer(target.get("steps"), 1, 256))


def pv_generation_to_grid(source, target, parameters):
    record(source, ("schema", "pvId", "frameId", "siteId", "startAt", "stepSeconds", "inverterCapacityKW",
                    "availableKWh", "uncappedAcKWh", "inverterClippedKWh", "intervals"))
    if source["schema"] != "panai.pv-generation.v1":
        raise ValueError("Expected a PV generation report")
    return renewable_to_grid(source, target, parameters, "pvId", "inverterCapacityKW", "solarGeneration")


def wind_generation_to_grid(source, target, parameters):
    record(source, ("schema", "windId", "frameId", "siteId", "startAt", "stepSeconds", "capacityKW",
                    "availableKWh", "intervals", "highWindShutdownSeconds", "events"))
    if source["schema"] != "panai.wind-generation.v1":
        raise ValueError("Expected a wind generation report")
    return renewable_to_grid(source, target, parameters, "windId", "capacityKW", "windGeneration")


def renewable_to_grid(source, target, parameters, id_field, rating, input_field):
    grid, plant, capacity, step, count = renewable_grid_config(parameters, target, id_field)
    if (source[id_field] != plant or
            source["startAt"] != target.get("startAt") or source["stepSeconds"] != step or
            not math.isclose(source[rating], capacity, rel_tol=1e-9)):
        raise ValueError("Renewable generation must match the grid clock, plant and generator rating")
    intervals = source["intervals"]
    if not isinstance(intervals, list) or len(intervals) != count:
        raise ValueError("Renewable generation must cover all grid intervals")
    powers = []
    for index, row in enumerate(intervals):
        if not isinstance(row, list) or len(row) != 3 or row[:2] != [index * step, step]:
            raise ValueError("Renewable generation intervals must match the grid clock")
        powers.append(float(decimal(row[2], 0, capacity)))
    energy = math.fsum(powers) * step / 3600
    if not math.isclose(energy, source["availableKWh"], rel_tol=1e-9, abs_tol=1e-7):
        raise ValueError("Renewable power does not close with the source energy")
    generator = parameters["generatorId"]
    supplies = target.get(input_field, {})
    if not isinstance(supplies, dict) or generator in supplies:
        raise ValueError("A grid generator can receive only one renewable power schedule")
    updated = {**supplies, generator: {id_field: plant, "powerKW": powers}}
    return {**target, input_field: updated}, {"gridId": grid, id_field: plant, "generatorId": generator,
                                            "availableKWh": energy}


def electrical_load_grid_config(parameters, target):
    record(parameters, ("busId",))
    if not isinstance(target, dict) or "externalLoad" in target:
        raise ValueError("Grid transfer needs an input without an existing external load")
    bus = parameters["busId"]
    buses = target.get("buses")
    if (not isinstance(bus, str) or not isinstance(buses, list) or
            not any(isinstance(item, dict) and item.get("id") == bus for item in buses)):
        raise ValueError("Electrical demand must target a declared grid bus")
    return (bus, integer(target.get("stepSeconds"), 1, 3600), integer(target.get("steps"), 1, 256))


def electrical_load_to_grid(source, target, parameters):
    bus, step, steps = electrical_load_grid_config(parameters, target)
    record(source, ("schema", "sourceKind", "sourceId", "startAt", "horizonSeconds", "energyWh", "intervals"))
    if source["schema"] != "panai.electrical-load.v1" or source["sourceKind"] not in (
            "hydraulic-pumps", "building-heat-pump", "ev-charging", "groundwater-pumps", "cold-storage", "milling-machine",
            "milling-reservation", "mineral-processing", "barn-ventilation", "surface-pumps", "surface-pump-reservation",
            "stormwater-pumps", "stormwater-pump-reservation", "food-thermal", "food-thermal-reservation",
            "hydraulic-pump-reservation", "shore-power", "shore-power-reservation",
            "quay-crane", "quay-crane-reservation", "rail-traction", "rail-traction-reservation", "pond-aerator",
            "wood-kiln-heater", "orchard-wind-machine-reservation", "fluid-manifold-pump", "auxiliary-heat-reservation",
            "rail-fleet-traction-reservation", "mushroom-room-ventilation"):
        raise ValueError("Unexpected grid electrical load source")
    horizon = step * steps
    if source["startAt"] != target.get("startAt") or source["horizonSeconds"] != horizon:
        raise ValueError("Electrical demand and grid must have the same UTC start and duration")
    rows = source["intervals"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= steps:
        raise ValueError("Electrical demand must align with the grid interval boundaries")
    elapsed = 0
    power_kw = []
    for row in rows:
        if not isinstance(row, list) or len(row) != 3:
            raise ValueError("Electrical load intervals must contain start, duration and watts")
        start = integer(row[0], 0, horizon)
        duration = integer(row[1], 1, horizon)
        if start != elapsed or duration % step or elapsed + duration > horizon:
            raise ValueError("Electrical demand must cover the grid clock without resampling or gaps")
        power_kw.extend([float(decimal(row[2], 0, 1e9)) / 1000] * (duration // step))
        elapsed += duration
    energy_wh = math.fsum(power_kw) * step / 3.6
    if elapsed != horizon or not math.isclose(energy_wh, float(decimal(source["energyWh"], 0, 1e15)),
                                               rel_tol=1e-9, abs_tol=1e-7):
        raise ValueError("Electrical demand time or energy does not match the source report")
    return {**target, "externalLoad": {"busId": bus, "powerKW": power_kw, "sourceId": source["sourceId"],
                                      "sourceKind": source["sourceKind"]}}, {
        "sourceKind": source["sourceKind"], "sourceId": source["sourceId"], "busId": bus,
        "gridId": target["gridId"], "startAt": source["startAt"], "stepSeconds": step, "energyWh": energy_wh,
    }


def airport_stand_grid_config(parameters, target):
    record(parameters, ("airportId", "stationId", "busId", "powerPerAircraftKW"))
    for key in ("airportId", "stationId"):
        if not isinstance(parameters[key], str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", parameters[key]):
            raise ValueError("Airport stand demand requires stable airport and station IDs")
    bus, step, count = electrical_load_grid_config({"busId": parameters["busId"]}, target)
    return parameters["airportId"], bus, step, count, float(decimal(parameters["powerPerAircraftKW"], .001, 1000))


def airport_stand_to_grid(source, target, parameters):
    airport, bus, step, count, per_aircraft = airport_stand_grid_config(parameters, target)
    interval = step * 1000
    horizon = interval * count
    rows, maneuver = station_power_records(source, {**target, "stationId": parameters["stationId"]}, airport, horizon)
    if maneuver or len(rows) > 512:
        raise ValueError("Expected airport stand occupancy")
    occupied_ms = [0] * count
    names = set()
    for row in rows:
        name = row["jobId"]
        if not isinstance(name, str) or name in names:
            raise ValueError("Airport stand occupancy requires distinct aircraft IDs")
        names.add(name)
        arrival = integer(row["arrivalMs"], 0, horizon)
        start, end = row["startedMs"], row["finishedMs"]
        if start is None:
            if end is not None:
                raise ValueError("Airport stand service cannot finish before it starts")
            continue
        start = integer(start, arrival, horizon)
        end = integer(end, start + 1, horizon) if end is not None else horizon
        for index in range(start // interval, (end + interval - 1) // interval):
            occupied_ms[index] += max(0, min(end, (index + 1) * interval) - max(start, index * interval))
    power = [per_aircraft * elapsed / interval for elapsed in occupied_ms]
    load = {"busId": bus, "sourceId": airport, "sourceKind": "airport-stand", "powerKW": power}
    return {**target, "externalLoad": load}, {
        "airportId": airport, "stationId": parameters["stationId"], "busId": bus, "gridId": target["gridId"],
        "startAt": source["startAt"], "stepSeconds": step, "occupiedAircraftMs": sum(occupied_ms),
        "demandKWh": per_aircraft * sum(occupied_ms) / 3600000, "peakIntervalMeanKW": max(power),
        "allocationBasis": "interval-mean-load"}


def shared_load_grid_config(parameters, target):
    record(parameters, ("busId", "priority"), ("priorityWindows",))
    priority = integer(parameters["priority"], 0, 100)
    if not isinstance(target, dict) or not isinstance(target.get("externalLoads", []), list):
        raise ValueError("Shared dispatch needs a grid template with a list of imported loads")
    bus, step, count = electrical_load_grid_config({"busId": parameters["busId"]}, target)
    intervals = {}
    if "priorityWindows" in parameters:
        windows = parameters["priorityWindows"]
        if not isinstance(windows, list) or not 1 <= len(windows) <= count:
            raise ValueError("Provide a bounded list of priority windows")
        horizon = step * count
        last = 0
        profile = [priority] * count
        for row in windows:
            record(row, ("startSeconds", "endSeconds", "priority"))
            start = integer(row["startSeconds"], last, horizon - 1)
            end = integer(row["endSeconds"], start + 1, horizon)
            value = integer(row["priority"], 0, 100)
            if start % step or end % step:
                raise ValueError("Priority windows must align to electrical interval boundaries")
            profile[start // step:end // step] = [value] * ((end - start) // step)
            last = end
        intervals["priorityByInterval"] = profile
    return bus, priority, intervals


def electrical_load_to_shared_grid(source, target, parameters):
    bus, priority, intervals = shared_load_grid_config(parameters, target)
    effective, evidence = electrical_load_to_grid(source, target, {"busId": bus})
    new = {**effective["externalLoad"], "priority": priority, **intervals}
    loads = target.get("externalLoads", [])
    if any(not isinstance(row, dict) or row.get("sourceId") == new["sourceId"] for row in loads):
        raise ValueError("One load asset can appear only once in a shared grid plan")
    return {**target, "externalLoads": [*loads, new]}, {**evidence, "priority": priority, **intervals}


def vehicle_charging_config(parameters, target):
    record(parameters, ("maxInputW",))
    station = target.get("stationId") if isinstance(target, dict) else None
    if not isinstance(station, str) or not isinstance(target.get("sessions", []), list):
        raise ValueError("Charging transfer requires a station template with a session list")
    return station, float(decimal(parameters["maxInputW"], 1, 1e6))


def vehicle_arrival_to_charging(source, target, parameters):
    station, input_w = vehicle_charging_config(parameters, target)
    if not isinstance(source, dict) or source.get("schema") != "panai.vehicle-energy.v1":
        raise ValueError("Expected a FASTSim vehicle energy receipt")
    destination = record(source.get("destination"), ("facilityId", "arrivalMs"))
    vehicle = source.get("vehicleId")
    if (not isinstance(vehicle, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", vehicle) or
            destination["facilityId"] != station):
        raise ValueError("Vehicle energy destination does not match the charging station")
    arrival = destination["arrivalMs"]
    status = source.get("sourceStatus")
    if status not in ("arrived", "in-progress") or (status == "arrived") != (arrival is not None):
        raise ValueError("Charging requires a native observed vehicle trip status")
    if arrival is not None:
        integer(arrival, 0, 4800000)
        if source.get("cycleMetOverall") is not True:
            raise ValueError("FASTSim did not meet the route speed trace for this charging arrival")
    energy = max(0., float(decimal(source.get("batteryNetWh"), -1e6, 1e6)))
    session = {"vehicleId": vehicle, "arrivalMs": arrival, "requestedBatteryWh": energy, "maxInputW": input_w}
    return {**target, "sessions": [*target.get("sessions", []), session]}, {
        "stationId": station, "vehicleId": vehicle, "arrivalMs": arrival, "requestedBatteryWh": energy,
    }


def digital_threshold_config(parameters, target):
    record(parameters, ())
    record(target, ("schemaVersion", "logicId", "samplePeriodNs", "stableCycles"))
    return target["logicId"]


def digital_threshold_transfer(source, target, parameters):
    logic = digital_threshold_config(parameters, target)
    record(source, ("schema", "circuitId", "probe", "risingV", "fallingV", "initialState", "stopPs", "transitions"))
    if source["schema"] != "panai.circuit-thresholds.v1" or not isinstance(source["transitions"], list):
        raise ValueError("Expected native circuit threshold events")
    return {**target, "stimulus": source}, {"logicId": logic, "circuitId": source["circuitId"],
        "probe": source["probe"], "eventCount": len(source["transitions"]), "stopPs": source["stopPs"]}


def geology_grid_config(parameters, target):
    record(parameters, ())
    if not isinstance(target, dict) or "geology" in target:
        raise ValueError("Groundwater transfer requires an input without embedded geology")
    grid = record(target.get("grid"), ("rows", "columns", "dxM", "dyM"))
    layers = target.get("layers")
    if not isinstance(layers, list) or not layers:
        raise ValueError("Groundwater transfer requires an ordered layer conductivity list")
    ids = [record(layer, ("id", "kxMS", "kyMS", "kzMS"))["id"] for layer in layers]
    return grid, ids


def geology_grid_to_groundwater(source, target, parameters):
    grid, layers = geology_grid_config(parameters, target)
    record(source, ("schema", "geologyId", "grid", "layerIds", "topM", "bottomsM"))
    if source["schema"] != "panai.geology-grid.v1" or source["grid"] != grid or source["layerIds"] != layers:
        raise ValueError("Groundwater grid and ordered layer IDs must match the geological result")
    state = {key: source[key] for key in ("geologyId", "topM", "bottomsM")}
    return {**target, "geology": state}, {"geologyId": source["geologyId"], "domainId": target["domainId"],
                                        "layerIds": layers, "grid": grid}


def groundwater_head_config(parameters, target):
    record(parameters, ())
    target = record(target, ("schemaVersion", "domainId", "modelId", "maximumRmseM"), ("fallback",))
    if target.get("fallback", "reject") not in ("reject", "native"):
        raise ValueError("Choose reject or native for a rejected surrogate")
    return target


def groundwater_head_to_physicsnemo(source, target, parameters):
    groundwater_head_config(parameters, target)
    record(source, ("schema", "domainId", "solverVersion", "grid", "fixedHeads", "conductivityMS", "headM"))
    if source["schema"] != "panai.groundwater-head-reference.v1" or source["domainId"] != target["domainId"]:
        raise ValueError("The native reference and predicted field must belong to the same groundwater domain")
    return {**target, "reference": source}, {"domainId": source["domainId"], "solverVersion": source["solverVersion"]}


def exchanger_stream_config(side, parameters, target):
    record(parameters, ("outlet",))
    if parameters["outlet"] not in ("hot", "cold") or not isinstance(target, dict) or side in target:
        raise ValueError("Choose one exchanger outlet and omit the inlet supplied by the binding")
    return parameters["outlet"] + "Outlet"


def exchanger_stream_transfer(side, source, target, parameters):
    outlet = exchanger_stream_config(side, parameters, target)
    if not isinstance(source, dict) or source.get("schema") != "panai.heat-exchanger-result.v1":
        raise ValueError("Expected native heat exchanger outlets")
    state = record(source.get(outlet), ("fluid", "temperatureK", "pressurePa", "massFlowKgS",
                                        "specificEnthalpyJkg", "densityKgM3"))
    inlet = {"fluid": state["fluid"], "inletK": state["temperatureK"],
             "pressurePa": state["pressurePa"], "massFlowKgS": state["massFlowKgS"]}
    return {**target, side: inlet}, {"sourceExchangerId": source["exchangerId"], "sourceOutlet": outlet,
        "targetExchangerId": target["exchangerId"], "targetInlet": side, **inlet,
        "specificEnthalpyJkg": state["specificEnthalpyJkg"]}


STREAM_FIELDS = ("fluid", "temperatureK", "pressurePa", "massFlowKgS", "specificEnthalpyJkg", "densityKgM3")


def manifold_binding_config(parameters, target, selector):
    record(parameters, (selector, "inlet"))
    manifold = target.get("manifoldId")
    inlets = target.get("inlets", {})
    if (not isinstance(manifold, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", manifold)
            or not isinstance(inlets, dict) or
            any(not isinstance(parameters[key], str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", parameters[key])
                for key in (selector, "inlet")) or parameters["inlet"] in inlets):
        raise ValueError("Manifold bindings require a named selection and a distinct unused inlet")
    return manifold


def exchanger_manifold_config(parameters, target):
    manifold = manifold_binding_config(parameters, target, "outlet")
    if parameters["outlet"] not in ("hot", "cold"):
        raise ValueError("Select an exchanger's hot or cold outlet")
    return manifold


def exchanger_outlet_to_manifold(source, target, parameters):
    manifold = exchanger_manifold_config(parameters, target)
    outlet, inlet = parameters["outlet"] + "Outlet", parameters["inlet"]
    if not isinstance(source, dict) or source.get("schema") != "panai.heat-exchanger-result.v1":
        raise ValueError("Expected a CoolProp exchanger outlet")
    state = record(source.get(outlet), STREAM_FIELDS)
    return {**target, "inlets": {**target.get("inlets", {}), inlet: state}}, {
        "sourceExchangerId": source["exchangerId"], "sourceOutlet": outlet, "manifoldId": manifold,
        "inlet": inlet, "massFlowKgS": state["massFlowKgS"], "specificEnthalpyJkg": state["specificEnthalpyJkg"]}


def manifold_inlet_config(parameters, target):
    return manifold_binding_config(parameters, target, "branch")


def manifold_outlet(source, branch):
    if (not isinstance(source, dict) or source.get("schema") != "panai.fluid-manifold.v1" or
            not isinstance(source.get("outlets"), dict)):
        raise ValueError("Expected a CoolProp manifold outlet")
    return record(source["outlets"].get(branch), STREAM_FIELDS)


def manifold_branch_to_inlet(source, target, parameters):
    manifold = manifold_inlet_config(parameters, target)
    branch, inlet = parameters["branch"], parameters["inlet"]
    state = manifold_outlet(source, branch)
    return {**target, "inlets": {**target.get("inlets", {}), inlet: state}}, {
        "sourceManifoldId": source["manifoldId"], "branch": branch, "manifoldId": manifold, "inlet": inlet,
        "massFlowKgS": state["massFlowKgS"], "specificEnthalpyJkg": state["specificEnthalpyJkg"]}


def manifold_exchanger_config(side, parameters, target):
    branch = record(parameters, ("branch",))["branch"]
    exchanger = target.get("exchangerId")
    if any(not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value)
           for value in (branch, exchanger)) or side in target:
        raise ValueError("Select a manifold branch and omit the inlet it supplies")
    return exchanger


def manifold_branch_to_exchanger(side, source, target, parameters):
    exchanger = manifold_exchanger_config(side, parameters, target)
    branch = parameters["branch"]
    state = manifold_outlet(source, branch)
    inlet = {key: state[key] for key in ("fluid", "pressurePa", "massFlowKgS")}
    inlet["inletK"] = state["temperatureK"]
    return {**target, side: inlet}, {"sourceManifoldId": source["manifoldId"], "branch": branch,
        "exchangerId": exchanger, "inlet": side, **inlet, "specificEnthalpyJkg": state["specificEnthalpyJkg"]}


def pump_window_exchanger_config(side, parameters, target):
    record(parameters, ("windowIndex", "minimumPressurePa"))
    integer(parameters["windowIndex"], 0, 255)
    decimal(parameters["minimumPressurePa"], 50000, 1e7)
    return manifold_exchanger_config(side, {"branch": "pumped"}, target)


def pump_window_to_exchanger(side, source, target, parameters):
    exchanger = pump_window_exchanger_config(side, parameters, target)
    record(source, ("schema", "manifoldId", "startAt", "stepSeconds", "steps", "targetPressurePa", "mode",
                    "requestedWh", "offeredWh", "consumedWh", "windowsWithPressureShortfall", "windows"))
    count = integer(source["steps"], 1, 256)
    clock_step = integer(source["stepSeconds"], 1, 3600)
    if source["schema"] != "panai.pump-profile.v1" or not isinstance(source["windows"], list) or len(source["windows"]) != count:
        raise ValueError("Heat exchanger intake expects a complete pump profile")
    index = integer(parameters["windowIndex"], 0, count - 1)
    row = source["windows"][index]
    if row.get("index") != index or row.get("offsetSeconds") != index * clock_step:
        raise ValueError("Pump window does not match its operation clock")
    state = record(row["outlet"], STREAM_FIELDS)
    pressure = decimal(state["pressurePa"], 50000, 1e7)
    required = decimal(parameters["minimumPressurePa"], 50000, 1e7)
    if pressure < required:
        raise ValueError(f"Pump window {index} pressure {float(pressure):.3f} Pa is below downstream minimum {float(required):.3f} Pa")
    inlet = {key: state[key] for key in ("fluid", "pressurePa", "massFlowKgS")}
    inlet["inletK"] = state["temperatureK"]
    begin = freight_utc_start(source["startAt"]) + timedelta(seconds=index * clock_step)
    return {**target, side: inlet}, {"sourceManifoldId": source["manifoldId"], "exchangerId": exchanger,
        "inlet": side, "windowIndex": index, "windowStartAt": begin.isoformat().replace("+00:00", "Z"),
        "minimumPressurePa": float(required), "specificEnthalpyJkg": state["specificEnthalpyJkg"], **inlet}


def fluid_pump_supply_config(parameters, target):
    record(parameters, ())
    record(target, ("schemaVersion", "manifoldId"))
    integer(target["schemaVersion"], 1, 1)
    name = target["manifoldId"]
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", name):
        raise ValueError("Pump supply replay needs the original manifold ID")
    return name


def grid_supply_to_fluid_pump(source, target, parameters):
    record(source, ("schema", "gridId", "manifoldId", "busId", "startAt", "stepSeconds", "requestedW", "availableW"))
    clock = target["pumpClock"]
    step = integer(source["stepSeconds"], 1, 3600)
    if (source["schema"] != "panai.fluid-pump-grid-supply.v1" or source["manifoldId"] != target["manifoldId"] or
            target["mode"] != "pump" or step != clock["stepSeconds"] or source["startAt"] != clock["startAt"]):
        raise ValueError("Pump grid offer must match the original pump and UTC operation clock")
    requested, available = source["requestedW"], source["availableW"]
    count = integer(clock["steps"], 1, 256)
    if not isinstance(requested, list) or not isinstance(available, list) or not count == len(requested) == len(available):
        raise ValueError("Pump supply must cover every archived operation window")
    limits = [float(decimal(cap, 0, float(decimal(want, 0, 1e10)))) for want, cap in zip(requested, available, strict=True)]
    return {**target, "availablePumpW": limits}, {"manifoldId": source["manifoldId"], "gridId": source["gridId"],
        "busId": source["busId"], "startAt": source["startAt"], "stepSeconds": step,
        "availableWh": math.fsum(limits) * step / 3600}


def hydraulic_process_heat_config(parameters, target):
    record(parameters, ("networkId", "junctionId"), ("offsetSeconds", "durationSeconds"))
    equipment, network, junction = target.get("exchangerId"), parameters["networkId"], parameters["junctionId"]
    if ("processFlow" in target or any(not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value)
                                       for value in (equipment, network, junction))):
        raise ValueError("Process heat requires a named exchanger, network and outlet without inline flow")
    if "offsetSeconds" in parameters:
        integer(parameters["offsetSeconds"], 0, 366 * 86400 - 1)
    if "durationSeconds" in parameters:
        integer(parameters["durationSeconds"], 1, 366 * 86400)
    return equipment, network, junction


def hydraulic_process_to_heat(source, target, parameters):
    equipment, network, junction = hydraulic_process_heat_config(parameters, target)
    record(source, ("schema", "networkId", "startAt", "durationSeconds", "outlets"))
    if (source["schema"] != "panai.hydraulic-process-flow.v1" or source["networkId"] != network or
            not isinstance(source["outlets"], dict) or junction not in source["outlets"]):
        raise ValueError("Process heat needs the selected published EPANET outlet")
    start = freight_utc_start(source["startAt"])
    horizon = integer(source["durationSeconds"], 1, 366 * 86400)
    first = integer(parameters.get("offsetSeconds", 0), 0, horizon - 1)
    duration = integer(parameters.get("durationSeconds", horizon - first), 1, horizon - first)
    final = first + duration
    rows = source["outlets"][junction]
    if not isinstance(rows, list) or not 1 <= len(rows) <= 4096:
        raise ValueError("Expected a bounded complete EPANET outlet time series")
    cursor, intervals = 0, []
    for row in rows:
        if not isinstance(row, list) or len(row) != 5:
            raise ValueError("Invalid EPANET outlet record")
        offset, length, active, head, volume = row
        integer(offset, cursor, cursor)
        length = integer(length, 1, horizon - cursor)
        active = decimal(active, 0, length)
        head = float(decimal(head, -1e4, 1e4))
        volume = decimal(volume, 0, 1e10)
        if volume and not active:
            raise ValueError("Outlet volume requires positive service time")
        cursor += length
        left, right = max(first, offset), min(final, cursor)
        if left < right:
            service = max(Decimal(0), min(Decimal(right), Decimal(offset) + active) - left)
            intervals.append([left - first, right - left, float(service), head,
                              float(volume * service / active) if active else 0.])
    if cursor != horizon or not 1 <= len(intervals) <= 512:
        raise ValueError("Select a complete process window with at most 512 native intervals")
    start_at = (start + timedelta(seconds=first)).isoformat().replace("+00:00", "Z")
    flow = {"networkId": network, "junctionId": junction, "startAt": start_at,
            "durationSeconds": duration, "intervals": intervals}
    return {**target, "processFlow": flow}, {"exchangerId": equipment, "networkId": network, "junctionId": junction,
      "startAt": start_at, "durationSeconds": duration, "volumeM3": math.fsum(row[4] for row in intervals)}


def hydraulic_heat_exchanger_config(side, parameters, target):
    record(parameters, ("intervalIndex", "outlet"))
    integer(parameters["intervalIndex"], 0, 511)
    outlet = parameters["outlet"]
    if outlet not in ("hot", "cold"):
        raise ValueError("Choose a hot or cold outlet from the hydraulic-heat interval")
    return manifold_exchanger_config(side, {"branch": outlet}, target)


def hydraulic_heat_interval_to_exchanger(side, source, target, parameters):
    equipment = hydraulic_heat_exchanger_config(side, parameters, target)
    record(source, ("schema", "exchangerId", "networkId", "junctionId", "startAt", "endAt", "durationSeconds",
                    "acceptedVolumeM3", "rejectedVolumeM3", "hydraulicVolumeM3", "serviceSeconds", "usefulHeatJ",
                    "thermalEnergyBalanceErrorJ", "intervals"))
    rows = source["intervals"]
    if source["schema"] != "panai.hydraulic-heat-result.v1" or not isinstance(rows, list) or not 1 <= len(rows) <= 512:
        raise ValueError("Expected hydraulic heat interval results")
    index = integer(parameters["intervalIndex"], 0, len(rows) - 1)
    row = rows[index]
    if not isinstance(row, dict) or row.get("status") != "served":
        raise ValueError("Only a served hydraulic-heat interval can feed a downstream exchanger")
    service = float(decimal(row["serviceSeconds"], 1e-12, 366 * 86400))
    branch = parameters["outlet"]
    state = record(row.get(branch + "Outlet"), STREAM_FIELDS)
    inlet = {key: state[key] for key in ("fluid", "pressurePa", "massFlowKgS")}
    inlet["inletK"] = state["temperatureK"]
    begin = freight_utc_start(source["startAt"]) + timedelta(seconds=integer(
        row["offsetSeconds"], 0, integer(source["durationSeconds"], 1, 366 * 86400) - 1))
    return {**target, side: inlet}, {"sourceExchangerId": source["exchangerId"], "exchangerId": equipment,
        "outlet": branch, "inlet": side, "intervalIndex": index, "intervalStartAt": begin.isoformat().replace("+00:00", "Z"),
        "serviceSeconds": service, "specificEnthalpyJkg": state["specificEnthalpyJkg"], **inlet}


def hydraulic_heat_buffer_config(parameters, target):
    record(parameters, ("recoveryFraction",))
    name = target.get("bufferId")
    if "charge" in target or not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", name):
        raise ValueError("Waste heat recovery requires a named buffer without an inline charge schedule")
    decimal(parameters["recoveryFraction"], 0, 1)
    return name


def hydraulic_heat_to_buffer(source, target, parameters):
    name = hydraulic_heat_buffer_config(parameters, target)
    record(source, ("schema", "exchangerId", "networkId", "junctionId", "startAt", "endAt", "durationSeconds",
                    "acceptedVolumeM3", "rejectedVolumeM3", "hydraulicVolumeM3", "serviceSeconds", "usefulHeatJ",
                    "thermalEnergyBalanceErrorJ", "intervals"))
    rows = source["intervals"]
    if source["schema"] != "panai.hydraulic-heat-result.v1" or not isinstance(rows, list) or not 1 <= len(rows) <= 512:
        raise ValueError("Expected a complete process heat result")
    start = freight_utc_start(source["startAt"])
    horizon = integer(source["durationSeconds"], 1, 366 * 86400)
    if start + timedelta(seconds=horizon) != freight_utc_start(source["endAt"]):
        raise ValueError("Waste heat clocks do not agree")
    fraction = decimal(parameters["recoveryFraction"], 0, 1)
    cursor, intervals, offered = 0, [], Decimal(0)
    for row in rows:
        integer(row["offsetSeconds"], cursor, cursor)
        duration = integer(row["durationSeconds"], 1, horizon - cursor)
        active = decimal(row["serviceSeconds"], 0, duration)
        energy = decimal(row["usefulHeatJ"], 0, 1e16)
        if active and row["status"] == "served":
            outlet = record(row["coldOutlet"], STREAM_FIELDS)
            temperature = float(decimal(outlet["temperatureK"], 200, 1000))
            source_w = energy * fraction / active
            intervals.append({"durationSeconds": float(active), "availableW": float(source_w), "sourceK": temperature})
            offered += energy * fraction
        elif active or energy:
            raise ValueError("Only serviced process heat can charge a thermal buffer")
        if active < duration:
            intervals.append({"durationSeconds": float(duration - active), "availableW": 0., "sourceK": 293.15})
        cursor += duration
    if cursor != horizon or not math.isclose(float(offered), float(fraction * decimal(
            source["usefulHeatJ"], 0, 1e16)), rel_tol=1e-9, abs_tol=1e-5):
        raise ValueError("Waste heat timeline did not match the source heat ledger")
    charge = {"startAt": source["startAt"], "durationSeconds": horizon, "intervals": intervals}
    return {**target, "charge": charge}, {"bufferId": name, "sourceExchangerId": source["exchangerId"],
        "startAt": source["startAt"], "durationSeconds": horizon, "recoverableHeatJ": float(offered)}


def thermal_buffer_resume_config(parameters, target):
    record(parameters, ())
    name, specification = target.get("bufferId"), target.get("tank")
    if ("checkpoint" in target or "sizing" in target or not isinstance(specification, dict) or "initialK" in specification
            or not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", name)):
        raise ValueError("Thermal buffer continuation requires the original tank without an inline state or sizing")
    return name


def thermal_buffer_resume(source, target, parameters):
    name = thermal_buffer_resume_config(parameters, target)
    record(source, ("schema", "bufferId", "modelSha256", "nextAt", "temperatureK"))
    if source["schema"] != "panai.thermal-buffer-checkpoint.v1" or source["bufferId"] != name:
        raise ValueError("Thermal buffer checkpoint must identify the original asset")
    return {**target, "checkpoint": source}, {"bufferId": name, "nextAt": source["nextAt"],
                                              "modelSha256": source["modelSha256"]}


def auxiliary_buffer_config(parameters, target):
    record(parameters, ("bufferId",))
    buffer, heater = parameters["bufferId"], target.get("heaterId")
    if "heatShortfall" in target or not all(isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value)
                                             for value in (buffer, heater)):
        raise ValueError("Auxiliary heat needs a named buffer and heater without an inline shortfall")
    return buffer, heater


def buffer_shortfall_to_auxiliary_heat(source, target, parameters):
    buffer, heater = auxiliary_buffer_config(parameters, target)
    record(source, ("schema", "bufferId", "startAt", "durationSeconds", "unservedDemandJ", "segments"))
    if source["schema"] != "panai.thermal-shortfall.v1" or source["bufferId"] != buffer:
        raise ValueError("Auxiliary heat needs the original buffer shortfall")
    return {**target, "heatShortfall": source}, {"bufferId": buffer, "heaterId": heater, "startAt": source["startAt"],
        "durationSeconds": source["durationSeconds"], "unservedDemandJ": source["unservedDemandJ"]}


def auxiliary_supply_config(parameters, target):
    record(parameters, ())
    record(target, ("schemaVersion", "heaterId"))
    integer(target["schemaVersion"], 1, 1)
    name = target["heaterId"]
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", name):
        raise ValueError("Auxiliary power replay needs the original heater ID")
    return name


def grid_supply_to_auxiliary_heat(source, target, parameters):
    record(source, ("schema", "gridId", "heaterId", "busId", "startAt", "stepSeconds", "requestedW", "availableW"))
    shortfall = target["heatShortfall"]
    step = integer(source["stepSeconds"], 1, 3600)
    if (source["schema"] != "panai.auxiliary-heat-grid-supply.v1" or source["heaterId"] != target["heaterId"] or
            step != target["stepSeconds"] or source["startAt"] != shortfall["startAt"]):
        raise ValueError("Auxiliary heat supply must match the original heater and UTC clock")
    requested, available = source["requestedW"], source["availableW"]
    if (not isinstance(requested, list) or not isinstance(available, list) or
            not 1 <= len(requested) == len(available) <= 256 or
            not math.isclose(len(available) * step, shortfall["durationSeconds"], rel_tol=0., abs_tol=1e-8)):
        raise ValueError("Auxiliary supply must cover the complete archived shortfall")
    limits = [float(decimal(cap, 0, float(decimal(want, 0, 1e9)))) for want, cap in zip(requested, available, strict=True)]
    return {**target, "availableAuxiliaryW": limits}, {"heaterId": source["heaterId"], "gridId": source["gridId"],
        "busId": source["busId"], "startAt": source["startAt"], "stepSeconds": step,
        "availableWh": math.fsum(limits) * step / 3600}


def auxiliary_network_config(parameters, target):
    record(parameters, ("heaterId","nodeId"))
    for value in parameters.values():
        if not isinstance(value,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}",value):
            raise ValueError("Thermal transfer requires stable heater and node identities")
    if "heatInput" in target or not any(isinstance(n,dict) and n.get("id")==parameters["nodeId"] for n in target.get("nodes",[])):
        raise ValueError("Thermal transfer requires one existing node and an unused heat input")
    return parameters


def auxiliary_heat_to_network(source, target, parameters):
    auxiliary_network_config(parameters,target)
    record(source,("schema","heaterId","bufferId","startAt","stepSeconds","steps",
                   "maximumDeliveryK","mode","reservedWh","totals","windows"))
    clock=target["physicalState"]["clock"]
    origin=datetime.fromisoformat(clock["originUtc"])+timedelta(seconds=clock["elapsedSeconds"])
    step=integer(target["stepSeconds"],1,3600)
    if (source["schema"]!="panai.auxiliary-heat-result.v1" or source["mode"]!="grid-replay" or
        source["heaterId"]!=parameters["heaterId"] or datetime.fromisoformat(source["startAt"])!=origin or
        source["stepSeconds"]!=step or source["steps"]!=len(target["forcingW"]) or
        not isinstance(source["windows"],list) or len(source["windows"])!=source["steps"]):
        raise ValueError("Transferred heat must derive from a matching grid-replayed heater and clock")
    heat=[]
    for i,row in enumerate(source["windows"]):
        record(row,("offsetSeconds","reservedW","availableW","unservedBeforeJ","auxiliaryHeatJ",
                    "unservedAfterJ","temperatureBlockedJ","consumedElectricalJ","conversionLossJ"))
        if row["offsetSeconds"]!=i*step:raise ValueError("Thermal transfer has a missing or reordered window")
        before,delivered,after,electric,loss=(float(decimal(row[key],0,1e18)) for key in (
            "unservedBeforeJ","auxiliaryHeatJ","unservedAfterJ","consumedElectricalJ","conversionLossJ"))
        if (not math.isclose(before,delivered+after,rel_tol=1e-9,abs_tol=1e-5) or
            not math.isclose(electric,delivered+loss,rel_tol=1e-9,abs_tol=1e-5) or
            electric>float(decimal(row["availableW"],0,1e9))*step+1e-5):
            raise ValueError("Thermal transfer energy ledger does not close")
        heat.append(delivered)
    result={"schema":"panai.thermal-network-heat-input.v1","heaterId":parameters["heaterId"],
            "nodeId":parameters["nodeId"],"startAt":source["startAt"],"stepSeconds":step,"energyJ":heat}
    return {**target,"heatInput":result},{"heaterId":parameters["heaterId"],"nodeId":parameters["nodeId"],
        "transferredHeatJ":math.fsum(heat),"stepSeconds":step}


def charging_supply_config(parameters, target):
    record(parameters, ())
    record(target, ("schemaVersion", "stationId"))
    if type(target["schemaVersion"]) is not int or target["schemaVersion"] != 1 or not isinstance(target["stationId"], str):
        raise ValueError("Provide the station ID and schema version for charging replay")
    return target["stationId"]


def charging_supply_to_station(source, target, parameters):
    record(parameters, ())
    record(source, ("schema", "gridId", "stationId", "busId", "startAt", "stepSeconds", "requestedW", "availableW"))
    if (source["schema"] != "panai.charging-grid-supply.v1" or source["stationId"] != target.get("stationId") or
            source["startAt"] != target.get("startAt") or source["stepSeconds"] != target.get("stepSeconds")):
        raise ValueError("Grid supply does not use the original station clock and identity")
    expected = integer(target.get("steps"), 1, 256)
    requested, available = source["requestedW"], source["availableW"]
    if (not isinstance(requested, list) or not isinstance(available, list) or
            len(requested) != expected or len(available) != expected):
        raise ValueError("Grid supply must cover each station interval")
    delivered = [float(decimal(power, 0, float(decimal(demand, 0, 1e7)))) for demand, power in zip(requested, available)]
    return {**target, "availableGridW": delivered}, {"gridId": source["gridId"], "stationId": source["stationId"],
        "busId": source["busId"], "startAt": source["startAt"], "stepSeconds": source["stepSeconds"],
        "supplyBudgetWh": math.fsum(delivered) * source["stepSeconds"] / 3600}


def cold_supply_config(parameters, target):
    record(parameters, (), ("maxInputW",))
    if "maxInputW" in parameters:
        decimal(parameters["maxInputW"], 0, 1e9)
    record(target, ("schemaVersion", "storeId"))
    if type(target["schemaVersion"]) is not int or target["schemaVersion"] != 1 or not isinstance(target["storeId"], str):
        raise ValueError("Provide the store ID and schema version for cold-storage replay")
    return target["storeId"]


def cold_supply_to_storage(source, target, parameters):
    record(source, ("schema", "gridId", "storeId", "busId", "startAt", "stepSeconds", "requestedW", "availableW"))
    clock = record(target.get("electricalClock"), ("startAt", "stepSeconds"))
    if (source["schema"] != "panai.cold-grid-supply.v1" or source["storeId"] != target.get("storeId") or
            source["startAt"] != clock["startAt"] or source["stepSeconds"] != clock["stepSeconds"]):
        raise ValueError("Grid supply must match the original cold-room identity and clock")
    requested, available = source["requestedW"], source["availableW"]
    if (not isinstance(requested, list) or not isinstance(available, list) or
            not 1 <= len(requested) == len(available) <= 256):
        raise ValueError("Expected matching cold-room demand and supply intervals")
    step = integer(clock["stepSeconds"], 1, 3600)
    amounts = [float(decimal(power, 0, float(decimal(demand, 0, 1e9)))) * step / 3600
               for demand, power in zip(requested, available)]
    budget = {"intervalWh": amounts}
    if "maxInputW" in parameters:
        budget["maxInputW"] = float(decimal(parameters["maxInputW"], 0, 1e9))
    return {**target, "gridSupply": budget}, {"gridId": source["gridId"], "storeId": source["storeId"],
        "busId": source["busId"], "startAt": source["startAt"], "stepSeconds": step, "budgetWh": math.fsum(amounts)}


def dem_surface_config(parameters, target):
    record(parameters, ("terrainId",))
    if (not isinstance(parameters["terrainId"], str) or not isinstance(target, dict) or
            not isinstance(target.get("surfaceId"), str) or not isinstance(target.get("locationCrs"), str) or
            not re.fullmatch(r"EPSG:[0-9]{3,6}", target["locationCrs"]) or
            {"demGrid", "terrainM", "cellSizeM"}.intersection(target)):
        raise ValueError("DEM transfer requires a surface template with projected coordinates and no manual terrain")
    return parameters["terrainId"], target["surfaceId"]


def dem_to_surface(source, target, parameters):
    terrain, surface = dem_surface_config(parameters, target)
    record(source, ("schema", "terrainId", "cellSizeM", "terrainM", "spatialReference", "geographicCorners"))
    reference = record(source["spatialReference"], ("crs", "westM", "northM", "verticalDatum", "sourceSha256"))
    if (source["schema"] != "panai.dem-grid.v1" or source["terrainId"] != terrain or
            reference["crs"] != target["locationCrs"]):
        raise ValueError("DEM origin and surface coordinates must identify the selected terrain and CRS")
    grid = {key: source[key] for key in ("cellSizeM", "terrainM", "spatialReference", "geographicCorners")}
    return {**target, "demGrid": grid}, {"terrainId": terrain, "surfaceId": surface,
                                         "crs": reference["crs"], "demSha256": reference["sourceSha256"]}


def dem_stormwater_config(parameters, target):
    coupling = target.get("surfaceCoupling") if isinstance(target, dict) else None
    if not isinstance(coupling, dict) or not isinstance(coupling.get("verticalDatum"), str):
        raise ValueError("Coupled DEM transfer requires surface coordinates and a declared vertical datum")
    return dem_surface_config(parameters, {**coupling, "surfaceId": target.get("networkId")})


def dem_to_stormwater(source, target, parameters):
    _, network = dem_stormwater_config(parameters, target)
    coupling = target["surfaceCoupling"]
    surface, evidence = dem_to_surface(source, {**coupling, "surfaceId": network}, parameters)
    if surface["demGrid"]["spatialReference"]["verticalDatum"] != coupling["verticalDatum"]:
        raise ValueError("Drainage and DEM vertical datum labels differ")
    evidence.pop("surfaceId")
    return {**target, "surfaceCoupling": {**coupling, "demGrid": surface["demGrid"]}}, {**evidence, "networkId": network}


def overflow_surface_config(parameters, target):
    record(parameters, ("networkId",))
    if (not isinstance(parameters["networkId"], str) or not isinstance(target, dict) or "inflowsM3" in target or
            not isinstance(target.get("surfaceId"), str)):
        raise ValueError("Drainage transfer requires a surface template without manually entered inflows")
    inlets = target.get("inlets")
    if (not isinstance(inlets, list) or not 1 <= len(inlets) <= 24 or
            not all(isinstance(item, dict) and isinstance(item.get("id"), str) for item in inlets)):
        raise ValueError("Surface inlets must identify native junctions")
    names = [item["id"] for item in inlets]
    if len(set(names)) != len(names):
        raise ValueError("Surface inlet IDs must be unique")
    return parameters["networkId"], target["surfaceId"], integer(target.get("sampleSeconds"), 5, 60), (
        integer(target.get("steps"), 1, 960)), names


def overflow_to_surface(source, target, parameters):
    network, surface, sample, steps, names = overflow_surface_config(parameters, target)
    record(source, ("schema", "networkId", "sampleSeconds", "horizonSeconds", "volumesM3"))
    if (source["schema"] != "panai.stormwater-overflow.v1" or source["networkId"] != network or
            source["sampleSeconds"] != sample or source["horizonSeconds"] != sample * steps or
            not isinstance(source["volumesM3"], dict)):
        raise ValueError("Drainage overflow and surface must have matching interval boundaries")
    flows = {}
    for name in names:
        values = source["volumesM3"].get(name)
        if not isinstance(values, list) or len(values) != steps:
            raise ValueError(f"Missing native overflow for surface inlet {name}")
        flows[name] = [float(decimal(value, 0, 1e6)) for value in values]
    return {**target, "inflowsM3": flows}, {"networkId": network, "surfaceId": surface,
        "sampleSeconds": sample, "injectedM3": math.fsum(value for values in flows.values() for value in values)}


def stormwater_road_config(parameters, target):
    record(parameters, ("networkId", "roads"))
    if not isinstance(parameters["networkId"], str) or not isinstance(target, dict) or not isinstance(target.get("roads"), list):
        raise ValueError("Road ponding transfer requires a drainage network and road scenario")
    assignments = parameters["roads"]
    if not isinstance(assignments, list) or not 1 <= len(assignments) <= 24:
        raise ValueError("Choose 1 to 24 drainage-to-road mappings")
    roads = {road["id"]: road for road in target["roads"] if isinstance(road, dict) and isinstance(road.get("id"), str)}
    seen = set()
    for item in assignments:
        record(item, ("roadId", "junctionId", "minimumPondedM", "speedMps"))
        road, node = item["roadId"], item["junctionId"]
        if (not isinstance(road, str) or road in seen or road not in roads or
                not isinstance(node, str) or "speedWindows" in roads[road]):
            raise ValueError("Road mappings need distinct existing roads without authored speed windows")
        seen.add(road)
        decimal(item["minimumPondedM"], .001, 100)
        speed = float(decimal(roads[road]["speedMps"], .5, 80))
        if float(decimal(item["speedMps"], .5, speed)) >= speed:
            raise ValueError("Ponding speed must be below the normal road limit")
    stride = decimal(target.get("stepSeconds"), .05, 2) * 1000
    if stride != stride.to_integral_value():
        raise ValueError("Road clock needs whole milliseconds")
    return parameters["networkId"], int(stride), integer(target.get("steps"), 1, 2400)


def stormwater_to_road_speed(source, target, parameters):
    network, stride, steps = stormwater_road_config(parameters, target)
    record(source, ("schema", "networkId", "sampleSeconds", "horizonSeconds", "peakPondedM"))
    sample = integer(source["sampleSeconds"], 5, 60)
    horizon = integer(source["horizonSeconds"], 60, 4800)
    road_ms = stride * steps
    if (source["schema"] != "panai.stormwater-ponding.v1" or source["networkId"] != network or
            horizon % sample or sample * 1000 % stride or road_ms > horizon * 1000):
        raise ValueError("Road and drainage clocks must align, and drainage must cover the road run")
    align = {item["roadId"]: item for item in parameters["roads"]}
    depths = source["peakPondedM"]
    if not isinstance(depths, dict):
        raise ValueError("Expected per-junction ponding envelopes")
    result, report = [], []
    for road in target["roads"]:
        settings = align.get(road["id"])
        if not settings:
            result.append(road)
            continue
        junction = settings["junctionId"]
        selected = depths.get(junction)
        if not isinstance(selected, list) or len(selected) != horizon // sample:
            raise ValueError(f"Missing matching ponding history for {junction}")
        windows = []
        threshold = decimal(settings["minimumPondedM"], .001, 100)
        for index, value in enumerate(selected):
            start_ms = index * sample * 1000
            if start_ms >= road_ms:
                break
            if decimal(value, 0, 10000) < threshold:
                continue
            start, end = start_ms / 1000, min(road_ms, start_ms + sample * 1000) / 1000
            if windows and windows[-1]["endSeconds"] == start:
                windows[-1]["endSeconds"] = end
            else:
                windows.append({"startSeconds": start, "endSeconds": end, "speedMps": settings["speedMps"]})
        if len(windows) > 32:
            raise ValueError("Ponding would exceed the supported SUMO speed-window count")
        result.append({**road, "speedWindows": windows} if windows else road)
        report.append({"roadId": road["id"], "junctionId": junction, "windows": len(windows),
                       "restrictedSeconds": math.fsum(w["endSeconds"] - w["startSeconds"] for w in windows)})
    return {**target, "roads": result}, {"networkId": network, "sampleSeconds": sample, "roads": report}


def stormwater_pump_supply_config(parameters, target):
    record(parameters, ())
    record(target, ("schemaVersion", "networkId"))
    if (type(target["schemaVersion"]) is not int or target["schemaVersion"] != 1 or
            not isinstance(target["networkId"], str)):
        raise ValueError("Provide a drainage network ID and schema version for pump replay")
    return target["networkId"]


def stormwater_pump_supply(source, target, parameters):
    record(source, ("schema", "gridId", "networkId", "busId", "startAt", "stepSeconds", "requestedW", "availableW"))
    duration = len(target["rainMmPerHour"]) * 60
    step = integer(target["sampleSeconds"], 5, 60)
    if (source["schema"] != "panai.stormwater-pump-grid-supply.v1" or source["networkId"] != target["networkId"] or
            duration % step):
        raise ValueError("Grid supply must identify the original drainage network and event clock")
    # Reuse the interval, clock and volume-independent power checks of a standalone surface replay.
    supply = {**source, "schema": "panai.surface-pump-grid-supply.v1", "surfaceId": source["networkId"]}
    del supply["networkId"]
    effective, evidence = surface_pump_supply(supply, {
        "surfaceId": target["networkId"], "sampleSeconds": step, "steps": duration // step,
        "pumping": target["surfaceCoupling"]["pumping"]}, parameters)
    del evidence["surfaceId"]
    return {**target, "pumpGridW": effective["pumpGridW"]}, {**evidence, "networkId": target["networkId"]}


def surface_pump_supply_config(parameters, target):
    record(parameters, ())
    record(target, ("schemaVersion", "surfaceId"))
    if (type(target["schemaVersion"]) is not int or target["schemaVersion"] != 1 or
            not isinstance(target["surfaceId"], str)):
        raise ValueError("Provide a surface ID and schema version for pump replay")
    return target["surfaceId"]


def surface_pump_supply(source, target, parameters):
    record(source, ("schema", "gridId", "surfaceId", "busId", "startAt", "stepSeconds", "requestedW", "availableW"))
    spec = target.get("pumping")
    step, count = integer(target["sampleSeconds"], 5, 60), integer(target["steps"], 1, 256)
    if (source["schema"] != "panai.surface-pump-grid-supply.v1" or source["surfaceId"] != target["surfaceId"] or
            not isinstance(spec, dict) or source["startAt"] != spec["startAt"] or source["stepSeconds"] != step):
        raise ValueError("Pump grid supply must match the original surface and clock")
    requested, available = source["requestedW"], source["availableW"]
    if (not isinstance(requested, list) or not isinstance(available, list) or not len(requested) == len(available) == count):
        raise ValueError("Pump grid supply must cover each surface interval")
    watts = [float(decimal(cap, 0, float(decimal(want, 0, 1e9)))) for want, cap in zip(requested, available, strict=True)]
    return {**target, "pumpGridW": watts}, {"surfaceId": source["surfaceId"], "gridId": source["gridId"],
        "busId": source["busId"], "supplyBudgetWh": math.fsum(watts) * step / 3600}


def hydraulic_grid_config(parameters, target):
    record(parameters, ())
    record(target, ("schemaVersion", "networkId"))
    integer(target["schemaVersion"], 1, 1)
    if not isinstance(target["networkId"], str):
        raise ValueError("Variable pump supply requires the original network ID")
    return target["networkId"]


def hydraulic_grid_replay(source, target, _parameters):
    record(source, ("schema", "gridId", "networkId", "busId", "startAt", "stepSeconds", "requestedW", "availableW"))
    clock = record(target.get("pumpGridClock"), ("stepSeconds", "reservationFloorW"), ("minimumSpeedFraction",))
    if (source["schema"] != "panai.hydraulic-grid-supply.v1" or source["networkId"] != target["networkId"] or
            source["startAt"] != target["startAt"] or source["stepSeconds"] != clock["stepSeconds"]):
        raise ValueError("Pump supply must match the original network and dispatch clock")
    requested, available = source["requestedW"], source["availableW"]
    step = clock["stepSeconds"]
    if (not isinstance(requested, list) or not isinstance(available, list) or len(requested) != len(available) or
            len(available) * step != target["stepSeconds"] * target["steps"]):
        raise ValueError("Pump grid supply must cover every hydraulic dispatch window")
    limits = [float(decimal(cap, 0, float(decimal(want, 0, 1e9)))) for want, cap in zip(requested, available, strict=True)]
    return {**target, "pumpGridW": limits}, {"gridId": source["gridId"], "networkId": source["networkId"],
        "busId": source["busId"], "supplyBudgetWh": math.fsum(limits) * step / 3600}


def food_supply_config(parameters, target):
    record(parameters, ())
    record(target, ("schemaVersion", "batchId"))
    integer(target["schemaVersion"], 1, 1)
    if not isinstance(target["batchId"], str):
        raise ValueError("Provide a food batch ID for thermal replay")
    return target["batchId"]


def food_supply_to_process(source, target, parameters):
    record(source, ("schema", "gridId", "batchId", "busId", "startAt", "stepSeconds", "requestedW", "availableW"))
    clock = target.get("powerClock")
    if (source["schema"] != "panai.food-thermal-grid-supply.v1" or source["batchId"] != target["batchId"] or
            not isinstance(target.get("bath"), dict) or not isinstance(clock, dict) or
            source["startAt"] != clock["startAt"] or source["stepSeconds"] != clock["stepSeconds"]):
        raise ValueError("Supply must match the original food batch, thermal bath and power clock")
    step = clock["stepSeconds"]
    duration = sum(phase["durationSeconds"] for phase in target["phases"])
    requested, available = source["requestedW"], source["availableW"]
    if (not isinstance(requested, list) or not isinstance(available, list) or
            len(requested) != len(available) or len(available) * step != duration):
        raise ValueError("Food grid supply must cover the entire thermal schedule")
    limits = [float(decimal(cap, 0, float(decimal(want, 0, 1e9)))) for want, cap in zip(requested, available, strict=True)]
    return {**target, "availableGridW": limits}, {
        "batchId": source["batchId"], "gridId": source["gridId"], "busId": source["busId"],
        "supplyBudgetWh": math.fsum(limits) * step / 3600}


def barn_supply_config(parameters, target):
    record(parameters, (), ("fanModel",))
    record(target, ("schemaVersion", "barnId"))
    if (type(target["schemaVersion"]) is not int or target["schemaVersion"] != 1 or
            not isinstance(target["barnId"], str) or
            parameters.get("fanModel", "constant-pressure") not in ("constant-pressure", "fan-affinity")):
        raise ValueError("Provide a barn ID, schema version and a supported fan model")
    return target["barnId"]


def barn_supply_to_climate(source, target, parameters):
    record(source, ("schema", "gridId", "barnId", "busId", "startAt", "stepSeconds", "requestedW", "availableW"))
    clock = target.get("ventilationPower")
    step = integer(target["stepSeconds"], 60, 3600)
    if (source["schema"] != "panai.barn-grid-supply.v1" or source["barnId"] != target["barnId"] or
            not isinstance(clock, dict) or source["startAt"] != clock["startAt"] or source["stepSeconds"] != step):
        raise ValueError("Grid supply must match the original barn and ventilation clock")
    requested, available = source["requestedW"], source["availableW"]
    if (not isinstance(requested, list) or not isinstance(available, list) or
            not len(requested) == len(available) == len(target["weather"])):
        raise ValueError("Barn power supply must cover every weather interval")
    limits = [float(decimal(cap, 0, float(decimal(want, 0, 1e9)))) for want, cap in zip(requested, available, strict=True)]
    model = parameters.get("fanModel", "constant-pressure")
    return {**target, "gridSupply": {"availableW": limits, "fanModel": model}}, {
        "barnId": source["barnId"], "gridId": source["gridId"], "busId": source["busId"],
        "fanModel": model, "supplyBudgetWh": math.fsum(limits) * step / 3600}


def mushroom_supply_config(parameters, target):
    record(parameters, ())
    record(target, ("schemaVersion", "facilityId"))
    integer(target["schemaVersion"], 1, 1)
    facility = target["facilityId"]
    if not isinstance(facility, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", facility):
        raise ValueError("Provide the original mushroom room facility ID")
    return facility


def mushroom_supply_to_room(source, target, parameters):
    record(source, ("schema", "gridId", "facilityId", "busId", "startAt", "stepSeconds", "requestedW", "availableW"))
    if (source["schema"] != "panai.mushroom-room-grid-supply.v1" or source["facilityId"] != target["facilityId"] or
            source["startAt"] != target.get("startAt") or source["stepSeconds"] != target.get("stepSeconds")):
        raise ValueError("Fan supply must match the original mushroom room and interval clock")
    requested, available = source["requestedW"], source["availableW"]
    if (not isinstance(requested, list) or not isinstance(available, list) or
            not 1 <= len(requested) == len(available) == len(target["intervals"]) <= 256):
        raise ValueError("Fan supply must cover every original mushroom room interval")
    limits = [float(decimal(cap, 0, float(decimal(want, 0, 1e9)))) for want, cap in zip(requested, available, strict=True)]
    step = source["stepSeconds"]
    return {**target, "availableFanW": limits}, {
        "facilityId": source["facilityId"], "gridId": source["gridId"], "busId": source["busId"],
        "supplyBudgetWh": math.fsum(limits) * step / 3600}


def mushroom_state_config(parameters, target):
    record(parameters, ())
    record(target, ("schemaVersion", "facilityId", "startAt", "stepSeconds", "envelope", "fan", "batches", "intervals"))
    integer(target["schemaVersion"], 1, 1)
    facility, start = target["facilityId"], target["startAt"]
    if (not isinstance(facility, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", facility) or
            not isinstance(start, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", start)):
        raise ValueError("Mushroom room continuation requires the original facility ID and a UTC start")
    datetime.fromisoformat(start)
    envelope = record(target["envelope"], ("dryAirKg", "heatCapacityJK", "conductanceWK", "pressurePa"))
    return facility, start, envelope


def mushroom_state_resume(source, target, parameters):
    facility, start, envelope = mushroom_state_config(parameters, target)
    names = ("dryAirKg", "heatCapacityJK", "pressurePa")
    record(source, ("schema", "facilityId", "nextStartAt", *names, "temperatureC", "humidityRatio", "co2Ppm"))
    if (source["schema"] != "panai.mushroom-room-state.v1" or source["facilityId"] != facility or
            source["nextStartAt"] != start or any(source[key] != envelope[key] for key in names)):
        raise ValueError("Mushroom room continuation requires adjacent time and unchanged dry air, pressure and heat storage")
    initial = {"temperatureC": float(decimal(source["temperatureC"], -40, 65)),
               "humidityRatio": float(decimal(source["humidityRatio"], 0, 10)),
               "co2Ppm": float(decimal(source["co2Ppm"], 0, 1e5))}
    return {**target, "initial": initial}, {"facilityId": facility, "startAt": start, **initial}


def mushroom_condensate_config(parameters, target):
    record(parameters, ("facilityId", "captureFraction", "liquidDensityKgM3"))
    record(target, ("schemaVersion", "tankId", "tank", "pump", "controller", "initial", "startAt", "stepSeconds", "periods"),
           ("outlet",))
    tank, room = target["tankId"], parameters["facilityId"]
    if any(not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value) for value in (tank, room)):
        raise ValueError("Condensate transfer needs stable tank and mushroom facility IDs")
    stamp = target["startAt"]
    if not isinstance(stamp, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", stamp):
        raise ValueError("Condensate transfer requires a UTC start")
    datetime.fromisoformat(stamp)
    step = integer(target["stepSeconds"], 10, 3600)
    capture = decimal(parameters["captureFraction"], 0, 1)
    density = decimal(parameters["liquidDensityKgM3"], 800, 1200)
    periods = target["periods"]
    if not isinstance(periods, list) or not 1 <= len(periods) <= 256:
        raise ValueError("Condensate receiving needs a bounded tank schedule")
    steps = 0
    for period in periods:
        record(period, ("steps", "demandM3PerHour"), ("valveOpenFraction",))
        steps += integer(period["steps"], 1, 10000 - steps)
    return tank, room, step, capture, density, steps


def mushroom_condensate_to_tank(source, target, parameters):
    tank, room, step, capture, density, steps = mushroom_condensate_config(parameters, target)
    record(source, ("schema", "facilityId", "startAt", "stepSeconds", "intervalKg", "totalKg", "availability"))
    if (source["schema"] != "panai.mushroom-condensate.v1" or source["facilityId"] != room or
            source["startAt"] != target["startAt"] or source["stepSeconds"] != step or
            source["availability"] != "interval-end"):
        raise ValueError("Tank reception must use the original condensate source and exact UTC interval clock")
    raw = source["intervalKg"]
    if not isinstance(raw, list) or not 1 <= len(raw) < steps:
        raise ValueError("Tank schedule must extend through the last condensate receiving interval")
    masses = [decimal(value, 0, 1e10) for value in raw]
    total = sum(masses)
    if not math.isclose(float(total), float(decimal(source["totalKg"], 0, 1e15)), abs_tol=1e-9, rel_tol=1e-9):
        raise ValueError("Condensate intervals do not close with the source mass")
    collected = total * capture
    rates = [0.] + [float(decimal(float(3600 * mass * capture / (density * step)), 0, 1e6)) for mass in masses]
    transformed = []
    index = 0
    for period in target["periods"]:
        for _ in range(period["steps"]):
            rate = rates[index] if index < len(rates) else 0.
            row = {**period, "steps": 1, "inflowM3PerHour": rate}
            if transformed and all(transformed[-1].get(key) == row.get(key)
                                   for key in ("demandM3PerHour", "valveOpenFraction", "inflowM3PerHour")):
                transformed[-1]["steps"] += 1
            else:
                transformed.append(row)
            index += 1
    if len(transformed) > 256:
        raise ValueError("Combined tank forcing exceeds the supported number of periods")
    return {**target, "periods": transformed}, {
        "facilityId": room, "tankId": tank, "sourceCondensateKg": float(total), "capturedKg": float(collected),
        "notDirectedToTankKg": float(total - collected), "capturedM3": float(collected / density),
        "receivingDelaySeconds": step, "startAt": source["startAt"]}


def mushroom_weather_config(parameters, target):
    record(parameters, (), ("solarGainAreaM2",))
    if not isinstance(target, dict):
        raise ValueError("Expected a mushroom room forecast template")
    identity = target.get("facilityId")
    if not isinstance(identity, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", identity):
        raise ValueError("Weather binding requires the original facility ID")
    start = target.get("startAt")
    if not isinstance(start, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", start):
        raise ValueError("Room weather requires a whole-second UTC clock")
    time = datetime.fromisoformat(start)
    step = integer(target.get("stepSeconds"), 10, 3600)
    plan = target.get("intervals")
    if not isinstance(plan, list) or not 1 <= len(plan) <= 256:
        raise ValueError("Choose up to 256 weather-bound room intervals")
    for row in plan:
        record(row, ("outdoorCO2Ppm", "fanDryAirKgS"), ("naturalDryAirKgS", "fanPowerLimitW", "sensibleEquipmentW"))
    area = decimal(parameters.get("solarGainAreaM2", 0), 0, 1e5)
    return identity, time, step, plan, area


def site_weather_to_mushroom_room(source, target, parameters):
    identity, start, step, plan, area = mushroom_weather_config(parameters, target)
    record(source, ("schema", "frameId", "source", "startAt", "sampleClock", "sites"), ("windHeightM",))
    if (source["schema"] != "panai.site-weather.v1" or not isinstance(source["sites"], dict) or
            identity not in source["sites"]):
        raise ValueError("Weather must sample the same named mushroom room")
    site = record(source["sites"][identity], ("xM", "yM", "samples"), ("windSamples",))
    clock = record(source["sampleClock"], ("firstOffsetMs", "stepMs", "count"))
    count = integer(clock["count"], 2, 256)
    if clock["stepMs"] != 1000 * step or not isinstance(site["samples"], list) or len(site["samples"]) != count:
        raise ValueError("Weather samples must align to the room interval duration")
    if not isinstance(source["startAt"], str) or not source["startAt"].endswith("Z"):
        raise ValueError("Room weather must use UTC")
    origin = datetime.fromisoformat(source["startAt"]) + timedelta(milliseconds=integer(clock["firstOffsetMs"], 0, 604800000))
    seconds = (start - origin).total_seconds()
    if seconds < 0 or seconds % step or seconds // step + len(plan) > count:
        raise ValueError("Weather samples must cover each room interval start exactly")
    first = int(seconds // step)
    intervals = []
    for prior, row in zip(plan, site["samples"][first:first + len(plan)], strict=True):
        if not isinstance(row, list) or len(row) != 3:
            raise ValueError("Room weather requires temperature, humidity and shortwave samples")
        temp, rh, shortwave = row
        intervals.append({**prior, "outdoorTemperatureC": float(decimal(temp, 235, 338.15) - Decimal("273.15")),
                          "outdoorRelativeHumidity": float(decimal(rh, 0, 1)),
                          "solarGainW": float(decimal(shortwave, 0, 2000) * area)})
    return {**target, "intervals": intervals}, {
        "facilityId": identity, "frameId": source["frameId"], "source": source["source"], "firstSample": first,
        "stepSeconds": step, "count": len(plan), "timeRule": "left-held",
        "xM": float(decimal(site["xM"], -1e8, 1e8)), "yM": float(decimal(site["yM"], -1e8, 1e8))}


def cohort_barn_config(parameters, target):
    record(parameters, ("dayOffset",), ("dayStartSeconds",))
    offset = integer(parameters["dayOffset"], 0, 3649)
    if not isinstance(target, dict) or "occupancy" in target or not isinstance(target.get("barnId"), str):
        raise ValueError("Barn transfer requires a barn template without an occupancy series")
    animal = record(target.get("animalLoad"), ("groupId", "sensibleWPerKg", "moistureKgPerKgHour"))
    if not isinstance(animal["groupId"], str) or not isinstance(target.get("weather"), list):
        raise ValueError("Barn transfer requires a defined animal group and weather")
    step = integer(target.get("stepSeconds"), 60, 3600)
    phase = integer(parameters.get("dayStartSeconds", 0), 0, 86399)
    if 86400 % step or phase % step or not 1 <= len(target["weather"]) <= 256:
        raise ValueError("Barn clock must align to cohort day boundaries")
    return target["barnId"], animal["groupId"], offset, phase, math.ceil((phase + len(target["weather"]) * step) / 86400)


def cohort_to_barn(source, target, parameters):
    barn, group, offset, phase, count = cohort_barn_config(parameters, target)
    record(source, ("schema", "groupId", "speciesId", "days"))
    if (source["schema"] != "panai.cohort-occupancy.v1" or source["groupId"] != group or
            not isinstance(source["days"], list) or not offset + count <= len(source["days"]) <= 3650):
        raise ValueError("Cohort occupancy does not cover the requested barn days")
    occupancy = {"groupId": group, "speciesId": source["speciesId"], "firstDay": offset + 1,
                 "dayStartSeconds": phase, "days": source["days"][offset:offset + count]}
    return {**target, "occupancy": occupancy}, {"barnId": barn, "groupId": group,
                                               "firstDay": offset + 1, "dayStartSeconds": phase, "days": count}


def fish_oxygen_config(parameters, target):
    record(parameters, ("cohortId", "respirationGPerKgHour", "feedRelatedOxygenGPerKg",
                        "feedingStartSeconds", "feedingDurationSeconds"))
    group, water = parameters["cohortId"], target.get("waterBodyId")
    if ("aquaticDemand" in target or
            not all(isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value)
                    for value in (group, water))):
        raise ValueError("Fish transfer requires cohort and water IDs and no inline aquatic demand")
    label = target.get("startAt")
    if not isinstance(label, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", label):
        raise ValueError("Fish oxygen transfer requires a whole-second UTC startAt")
    start = datetime.fromisoformat(label)
    step = decimal(target.get("stepMinutes"), .1, 60) * 60
    if step != step.to_integral_value() or 86400 % int(step):
        raise ValueError("Fish oxygen steps must divide the UTC day into integer seconds")
    phase = start.hour * 3600 + start.minute * 60 + start.second
    if phase % int(step):
        raise ValueError("Fish oxygen startAt must align with the UTC step")
    periods = target.get("periods")
    if not isinstance(periods, list) or not 1 <= len(periods) <= 256 or not all(isinstance(p, dict) for p in periods):
        raise ValueError("Expected water oxygen operation periods")
    count = integer(sum(integer(p.get("steps"), 1, 10000) for p in periods), 1, 10000)
    feed_start = integer(parameters["feedingStartSeconds"], 0, 86399)
    feed_duration = integer(parameters["feedingDurationSeconds"], 1, 86400 - feed_start)
    respiration = decimal(parameters["respirationGPerKgHour"], 0, 10)
    feed_factor = decimal(parameters["feedRelatedOxygenGPerKg"], 0, 10000)
    days = (phase + count * int(step) + 86399) // 86400
    return water, group, start, phase, days, feed_start, feed_duration, respiration, feed_factor


def pond_aerator_supply_config(parameters, target):
    record(parameters, ())
    record(target, ("schemaVersion", "waterBodyId"))
    integer(target["schemaVersion"], 1, 1)
    water = target["waterBodyId"]
    if not isinstance(water, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", water):
        raise ValueError("Pond aerator replay requires a stable water body ID")
    return water


def forest_change_config(parameters, target):
    record(parameters, ())
    record(target, ("schemaVersion", "standId"))
    integer(target["schemaVersion"], 1, 1)
    stand = target["standId"]
    if not isinstance(stand, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", stand):
        raise ValueError("Forest comparison requires a stable stand ID")
    return stand


def forest_stock_snapshot(source, target, parameters, field):
    stand = forest_change_config(parameters, target)
    record(source, ("schema", "standId", "inventoryDate", "areaHa", "fia", "model", "sampleTreeCount",
                    "totals", "perHa", "trees"))
    trees = source["trees"]
    if (source["schema"] != "panai.forest-stock.v1" or source["standId"] != stand or source["model"] != "USFS-NSVB"
            or not isinstance(trees, list) or not 1 <= len(trees) == source["sampleTreeCount"] <= 512):
        raise ValueError("Forest stock snapshot must come from the same modeled stand")
    keys = ("treeId", "fiaSpeciesCode", "expansionFactor", "stemVolumeM3", "woodyCarbonKg")
    rows = [[tree[key] for key in keys] for tree in trees]
    snapshot = {key: source[key] for key in ("inventoryDate", "areaHa", "fia")}
    return {**target, field: {**snapshot, "samples": rows}}, {
        "standId": stand, "inventoryDate": source["inventoryDate"], "sampleTreeCount": len(rows)}


def forest_opening_stock(source, target, parameters):
    return forest_stock_snapshot(source, target, parameters, "opening")


def forest_closing_stock(source, target, parameters):
    return forest_stock_snapshot(source, target, parameters, "closing")


def timber_loading_config(parameters, target):
    record(parameters, ("standId", "selection", "maxPayloadKg", "arrivalSeconds", "recipe"))
    facility, horizon_ms, recipe = arrival_config({"recipe": parameters["recipe"]}, target)
    stand = parameters["standId"]
    if not isinstance(stand, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", stand):
        raise ValueError("Timber loading requires a stand ID")
    if target.get("publishStation") != recipe[-1]["station"]:
        raise ValueError("Publish the final timber loading station")
    start = freight_utc_start(target.get("startAt"))
    capacity = fixed_grams(decimal(parameters["maxPayloadKg"], 1, 100000))
    arrival = integer(parameters["arrivalSeconds"], 0, horizon_ms // 1000)
    selection = parameters["selection"]
    if not isinstance(selection, list) or not 1 <= len(selection) <= 256:
        raise ValueError("Select between 1 and 256 timber sample groups")
    picks = {}
    for row in selection:
        record(row, ("treeId", "stemCount", "dryDensityKgPerGreenM3", "moistureDryBasis"))
        tree = row["treeId"]
        if not isinstance(tree, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", tree) or tree in picks:
            raise ValueError("Timber selection requires unique sample tree IDs")
        picks[tree] = (integer(row["stemCount"], 1, 1000000),
                       decimal(row["dryDensityKgPerGreenM3"], 50, 1500), decimal(row["moistureDryBasis"], 0, 3))
    return stand, facility, start, capacity, arrival, recipe, picks


def forest_stock_to_timber_loading(source, target, parameters):
    stand, facility, start, capacity, arrival, recipe, picks = timber_loading_config(parameters, target)
    record(source, ("schema", "standId", "inventoryDate", "areaHa", "fia", "model", "sampleTreeCount",
                    "totals", "perHa", "trees"))
    if source["schema"] != "panai.forest-stock.v1" or source["standId"] != stand or source["model"] != "USFS-NSVB":
        raise ValueError("Timber loading must use original NSVB stand stock")
    if date.fromisoformat(source["inventoryDate"]) > start.date():
        raise ValueError("Timber loading cannot predate its source inventory")
    trees = {row["treeId"]: row for row in source["trees"]}
    jobs, batches = [], []
    for name, (stems, density, moisture) in picks.items():
        tree = trees.get(name)
        if tree is None or stems > decimal(tree["expansionFactor"], 0, 1e6):
            raise ValueError(f"Timber selection exceeds represented stems for {name}")
        if "merchantableWoodM3" not in tree:
            raise ValueError("Recompute the forest inventory to obtain native merchantable wood volumes")
        cubic = decimal(tree["merchantableWoodM3"], 0, 1e6) * stems
        dry = fixed_grams(cubic * density)
        water = fixed_grams(cubic * density * moisture)
        if dry <= 0:
            raise ValueError(f"Selected sample {name} has no merchantable wood")
        wet = dry + water
        whole, remainder = divmod(wet, capacity)
        count = whole + bool(remainder)
        if len(jobs) + count > 256 or (len(jobs) + count) * len(recipe) > 4096:
            raise ValueError("Timber loading exceeds the supported road freight batch count")
        loads = [capacity] * whole + ([remainder] if remainder else [])
        first = len(jobs) + 1
        ids = [f"timber-{index:04d}" for index in range(first, first + count)]
        cumulative, assigned_dry = 0, 0
        for identity, grams in zip(ids, loads, strict=True):
            cumulative += grams
            # Round cumulative dry mass, so every batch and the whole sample reconcile in integer grams.
            settled_dry = (2 * cumulative * dry + wet) // (2 * wet)
            jobs.append({"id": identity, "arriveSeconds": arrival, "massGrams": grams, "operations": recipe,
                         "woodDryMassGrams": settled_dry - assigned_dry})
            assigned_dry = settled_dry
        batches.append({"treeId": name, "stemCount": stems, "merchantableWoodM3": float(cubic),
                        "dryWoodMassGrams": dry, "waterMassGrams": water, "batchIds": ids})
    return {**target, "jobs": jobs}, {"standId": stand, "facilityId": facility, "startAt": target["startAt"],
        "inventoryDate": source["inventoryDate"], "maxPayloadGrams": capacity,
        "wetPayloadMassGrams": sum(row["massGrams"] for row in jobs), "selection": batches}


def station_road_freight_config(parameters, target):
    record(parameters, ("sourceFacilityId", "stationId", "destinationFacilityId", "route", "maxPayloadKg"))
    origin, station, terminal = (parameters[key] for key in ("sourceFacilityId", "stationId", "destinationFacilityId"))
    if origin == terminal or not all(isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value)
                                     for value in (origin, station, terminal)):
        raise ValueError("Road freight requires distinct facility IDs and a loading station")
    freight_utc_start(target.get("startAt"))
    step_ms = decimal(target.get("stepSeconds"), .05, 2) * 1000
    if step_ms != step_ms.to_integral_value():
        raise ValueError("Road freight clock must use millisecond steps")
    stop = integer(target.get("steps"), 1, 2400) * int(step_ms)
    roads, nodes, vehicles = (target.get(key) for key in ("roads", "nodes", "vehicles"))
    if not all(isinstance(value, list) and all(isinstance(row, dict) for row in value)
               for value in (roads, nodes, vehicles)):
        raise ValueError("Expected a road scene and an optional background vehicle list")
    network = {row.get("id"): (row.get("from"), row.get("to")) for row in roads}
    locations = {row.get("id"): row.get("facilityId") for row in nodes}
    route = parameters["route"]
    if (not isinstance(route, list) or not 1 <= len(route) <= 64 or
            any(not isinstance(edge, str) or edge not in network for edge in route) or
            any(network[first][1] != network[second][0] for first, second in zip(route, route[1:])) or
            locations.get(network[route[0]][0]) != origin or locations.get(network[route[-1]][1]) != terminal):
        raise ValueError("Freight route must join the loading and destination facilities")
    capacity = fixed_grams(decimal(parameters["maxPayloadKg"], 1, 100000))
    return origin, station, terminal, stop, route, capacity


def station_service_to_road_freight(source, target, parameters):
    origin, station, terminal, stop, route, capacity = station_road_freight_config(parameters, target)
    record(source, ("schema", "facilityId", "stationId", "horizonMs", "jobs", "startAt"))
    if (source["schema"] != "panai.station-service.v1" or source["facilityId"] != origin or
            source["stationId"] != station or source["startAt"] != target["startAt"] or
            not isinstance(source["jobs"], list) or len(source["jobs"]) > 256):
        raise ValueError("Road departures must use the selected loading station and UTC clock")
    horizon = integer(source["horizonMs"], 1, 31536000000)
    vehicles, releases = list(target["vehicles"]), []
    ids = {row.get("id") for row in vehicles}
    pending = outside = 0
    for row in source["jobs"]:
        record(row, ("jobId", "arrivalMs", "massGrams", "startedMs", "finishedMs"), ("woodDryMassGrams",))
        name = row["jobId"]
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,47}", name) or name in ids:
            raise ValueError("Road freight requires unique job and vehicle IDs")
        ids.add(name)
        mass = integer(row["massGrams"], 1, capacity)
        composition = ({"woodDryMassGrams": integer(row["woodDryMassGrams"], 0, mass)}
                       if "woodDryMassGrams" in row else {})
        arrival = integer(row["arrivalMs"], 0, horizon)
        began, finish = row["startedMs"], row["finishedMs"]
        if began is not None:
            integer(began, arrival, horizon)
        if finish is None:
            pending += mass
            continue
        if began is None:
            raise ValueError("Completed loading must have a start time")
        integer(finish, began + 1, horizon)
        if finish >= stop:
            outside += mass
            continue
        vehicles.append({"id": name, "route": route, "departSeconds": finish / 1000, "cargoMassGrams": mass,
                         **composition})
        releases.append({"vehicleId": name, "readyMs": finish, "massGrams": mass, **composition})
    return {**target, "vehicles": vehicles}, {"sourceFacilityId": origin, "stationId": station,
        "destinationFacilityId": terminal, "startAt": target["startAt"], "releasedJobs": releases,
        "releasedMassGrams": sum(row["massGrams"] for row in releases), "unfinishedMassGrams": pending,
        "readyAfterRoadWindowMassGrams": outside}


def sawmill_intake_config(parameters, target):
    record(parameters, ())
    if "intake" in target:
        raise ValueError("Omit manual intake when consuming confirmed mill unloading")
    facility, station = target.get("facilityId"), target.get("receivingStationId")
    if not all(isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value)
               for value in (facility, station)):
        raise ValueError("Sawmill intake requires a facility and unloading station")
    freight_utc_start(target.get("startAt"))
    cutoff = integer(target.get("intakeCutoffSeconds"), 1, 31536000) * 1000
    return facility, station, cutoff


def station_service_to_sawmill(source, target, parameters):
    facility, station, cutoff = sawmill_intake_config(parameters, target)
    record(source, ("schema", "facilityId", "stationId", "horizonMs", "jobs", "startAt"))
    if (source["schema"] != "panai.station-service.v1" or source["facilityId"] != facility or
            source["stationId"] != station or source["startAt"] != target["startAt"] or
            not isinstance(source["jobs"], list) or len(source["jobs"]) > 256):
        raise ValueError("Sawmill intake needs the same unloading station and UTC clock")
    horizon = integer(source["horizonMs"], 1, 31536000000)
    if cutoff > horizon:
        raise ValueError("Unloading evidence does not cover the mill intake window")
    intake, excluded = [], 0
    seen = set()
    for row in source["jobs"]:
        record(row, ("jobId", "arrivalMs", "massGrams", "startedMs", "finishedMs"), ("woodDryMassGrams",))
        name = row["jobId"]
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", name) or name in seen:
            raise ValueError("Sawmill unloading requires unique batch IDs")
        seen.add(name)
        mass = integer(row["massGrams"], 1, 10**9)
        arrival = integer(row["arrivalMs"], 0, horizon)
        finish = row["finishedMs"]
        if finish is not None:
            began = integer(row["startedMs"], arrival, horizon)
            integer(finish, began + 1, horizon)
            if finish <= cutoff:
                dry = integer(row.get("woodDryMassGrams"), 1, mass)
                intake.append({"jobId": name, "readyMs": finish, "massGrams": mass, "woodDryMassGrams": dry})
                continue
        excluded += mass
    return {**target, "intake": intake}, {"facilityId": facility, "stationId": station, "startAt": target["startAt"],
        "intakeCutoffMs": cutoff, "releasedLots": len(intake), "releasedMassGrams": sum(row["massGrams"] for row in intake),
        "unfinishedOrLateUnloadingMassGrams": excluded}


def recovery_kiln_config(parameters, target):
    record(parameters, ())
    facility = target.get("facilityId")
    if "lumber" in target or not isinstance(facility, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", facility):
        raise ValueError("A kiln transfer needs a sawmill facility and no manually entered lumber")
    return facility, freight_utc_start(target.get("startAt"))


def sawmill_recovery_to_kiln(source, target, parameters):
    facility, start = recovery_kiln_config(parameters, target)
    record(source, ("schema", "facilityId", "receivingStationId", "startAt", "intakeCutoffSeconds",
                    "processedLots", "processedDryWoodMassGrams", "processedWaterMassGrams",
                    "unreceivedOrLateLotIds", "products", "lots"))
    cutoff = integer(source["intakeCutoffSeconds"], 1, 31536000)
    if (source["schema"] != "panai.sawmill-recovery.v1" or source["facilityId"] != facility or
            start < freight_utc_start(source["startAt"]) + timedelta(seconds=cutoff) or
            not isinstance(source["lots"], list) or len(source["lots"]) > 256):
        raise ValueError("Kiln must use the same mill and start after the upstream intake window closes")
    lumber = []
    for lot in source["lots"]:
        values = record(lot["products"]["lumber"], ("volumeM3", "dryWoodMassGrams", "waterMassGrams"))
        dry = integer(values["dryWoodMassGrams"], 0, 10**12)
        water = integer(values["waterMassGrams"], 0, 3 * dry)
        if dry:
            lumber.append({"jobId": lot["jobId"], "boardThicknessMm": lot["boardThicknessMm"],
                           "dryWoodMassGrams": dry, "waterMassGrams": water})
    return {**target, "lumber": lumber}, {"facilityId": facility, "startAt": target["startAt"],
        "lumberLots": len(lumber), "dryWoodMassGrams": sum(row["dryWoodMassGrams"] for row in lumber),
        "waterMassGrams": sum(row["waterMassGrams"] for row in lumber)}


def pond_aerator_supply_to_oxygen(source, target, parameters):
    record(source, ("schema", "gridId", "waterBodyId", "busId", "startAt", "stepSeconds", "requestedW", "availableW"))
    step = integer(source["stepSeconds"], 1, 3600)
    duration = decimal(target.get("stepMinutes"), .1, 60) * 60
    if (source["schema"] != "panai.pond-aerator-grid-supply.v1" or source["waterBodyId"] != target["waterBodyId"]
            or "aerator" not in target or source["startAt"] != target.get("startAt") or duration != step):
        raise ValueError("Aerator grid supply must match the archived pond and oxygen clock")
    count = sum(period["steps"] for period in target["periods"])
    requested, available = source["requestedW"], source["availableW"]
    if not isinstance(requested, list) or not isinstance(available, list) or not 1 <= count == len(requested) == len(available) <= 256:
        raise ValueError("Aerator grid supply must cover every archived oxygen step")
    limits = [float(decimal(cap, 0, float(decimal(want, 0, 1e9)))) for want, cap in zip(requested, available, strict=True)]
    return {**target, "availableAeratorW": limits}, {"waterBodyId": source["waterBodyId"], "gridId": source["gridId"],
        "busId": source["busId"], "startAt": source["startAt"], "stepSeconds": step,
        "availableWh": math.fsum(limits) * step / 3600}


def wood_kiln_supply_config(parameters, target):
    record(parameters, (), ("minimumDryingTemperatureC",))
    if "minimumDryingTemperatureC" in parameters:
        decimal(parameters["minimumDryingTemperatureC"], 0, 100)
    record(target, ("schemaVersion", "facilityId"))
    integer(target["schemaVersion"], 1, 1)
    facility = target["facilityId"]
    if not isinstance(facility, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", facility):
        raise ValueError("Kiln replay requires a stable facility ID")
    return facility


def orchard_asset(target):
    orchard = target.get("orchardId")
    if not isinstance(orchard, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", orchard):
        raise ValueError("Orchard result transfer needs a stable orchard ID")
    return orchard


def orchard_weather_config(parameters, target):
    record(parameters, ())
    if "weather" in target:
        raise ValueError("Omit inline weather when binding orchard grid samples")
    return orchard_asset(target)


def site_weather_to_orchard(source, target, parameters):
    orchard = orchard_weather_config(parameters, target)
    record(source, ("schema", "frameId", "source", "startAt", "sampleClock", "sites"), ("windHeightM",))
    if source["schema"] != "panai.site-weather.v1" or not isinstance(source["sites"], dict) or orchard not in source["sites"]:
        raise ValueError("Weather grid must sample the same named orchard")
    clock = record(source["sampleClock"], ("firstOffsetMs", "stepMs", "count"))
    step = integer(clock["stepMs"], 60000, 3600000)
    if step % 1000:
        raise ValueError("Orchard weather requires whole-second steps")
    count = integer(clock["count"], 2, 256)
    site = record(source["sites"][orchard], ("xM", "yM", "samples"), ("windSamples",))
    rows = site["samples"]
    if not isinstance(rows, list) or len(rows) != count or any(not isinstance(row, list) or len(row) != 3 for row in rows):
        raise ValueError("Orchard weather needs a continuous vector for every sampled interval")
    start = datetime.fromisoformat(source["startAt"]) + timedelta(milliseconds=integer(clock["firstOffsetMs"], 0, 604800000))
    if start.utcoffset() != timedelta(0) or not source["startAt"].endswith("Z"):
        raise ValueError("Orchard weather must use UTC")
    start_at = start.isoformat().replace("+00:00", "Z")
    values = [float(decimal(row[0], 235, 350) - Decimal("273.15")) for row in rows]
    weather = {"startAt": start_at, "stepSeconds": step // 1000, "temperatureC": values}
    return {**target, "weather": weather}, {"orchardId": orchard, "frameId": source["frameId"], "count": count,
        "startAt": start_at, "stepSeconds": step // 1000, "timeRule": "left-held"}


def orchard_resume_config(parameters, target):
    record(parameters, ())
    if "checkpoint" in target:
        raise ValueError("Omit an inline checkpoint when resuming the saved orchard state")
    return orchard_asset(target)


def orchard_root_zone_window(target):
    start = target.get("startDate")
    if not isinstance(start, str) or not re.fullmatch(r"\d{4}-\d\d-\d\d", start):
        raise ValueError("Orchard root zone needs a UTC start date")
    return date.fromisoformat(start), integer(target.get("days"), 1, 730)


def root_zone_weather_config(parameters, target):
    record(parameters, ())
    if "weather" in target:
        raise ValueError("Omit manual weather when binding daily orchard forcing")
    return orchard_asset(target), *orchard_root_zone_window(target)


def daily_weather_to_orchard_root_zone(source, target, parameters):
    orchard, first, count = root_zone_weather_config(parameters, target)
    record(source, ("schema", "fieldId", "firstDate", "lastDate", "source", "daily"), ("dayBoundary",))
    daily = source["daily"]
    if (source["schema"] != "panai.field-weather.v1" or source["fieldId"] != orchard or
            source.get("dayBoundary") != "UTC" or not isinstance(daily, list) or not 1 <= len(daily) <= 730):
        raise ValueError("Root zone requires the same orchard's daily UTC weather")
    origin = date.fromisoformat(source["firstDate"])
    offset = (first - origin).days
    if ((origin + timedelta(days=len(daily) - 1)).isoformat() != source["lastDate"] or
            not 0 <= offset < offset + count <= len(daily)):
        raise ValueError("Weather forcing must cover every orchard root-zone day")
    weather = []
    for index, row in enumerate(daily[offset:offset + count]):
        if not isinstance(row, list) or len(row) != 4:
            raise ValueError("Invalid orchard weather forcing row")
        weather.append({"date": (first + timedelta(days=index)).isoformat(),
                        "rainMm": float(decimal(row[2], 0, 1000)), "referenceEtMm": float(decimal(row[3], 0, 30))})
    return {**target, "weather": weather}, {"orchardId": orchard, "dayBoundary": "UTC",
        "firstDate": weather[0]["date"], "lastDate": weather[-1]["date"], "weatherDays": count}


def root_zone_outlet_config(parameters, target):
    record(parameters, ("networkId", "junctionId"))
    junction, area = hydraulic_outlet_config({"junctionId": parameters["junctionId"], "areaM2": target.get("areaM2")},
                                             target, "irrigation")
    network = parameters["networkId"]
    if not isinstance(network, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", network):
        raise ValueError("Specify the orchard hydraulic network ID")
    return orchard_asset(target), network, junction, area, *orchard_root_zone_window(target)


def outlet_to_orchard_root_zone(source, target, parameters):
    orchard, network, junction, area, first, count = root_zone_outlet_config(parameters, target)
    rows = hydraulic_outlet_rows(source, junction)
    start, stop = (datetime.fromisoformat(source[key]) for key in ("startAt", "stopAt"))
    first_at = datetime.fromisoformat(first.isoformat() + "T00:00:00Z")
    after = first_at + timedelta(days=count)
    if (source["networkId"] != network or start.utcoffset() != timedelta(0) or stop.utcoffset() != timedelta(0) or
            start > first_at or stop < after):
        raise ValueError("Hydraulic run must cover every complete UTC day of the orchard window")
    depths, _ = delivered_depths(rows, area)
    selected = [(day, depth) for day, depth in depths if first.isoformat() <= day < after.date().isoformat()]
    values = [{"date": day, "depthMm": float(depth)} for day, depth in selected]
    return {**target, "irrigation": values}, {"orchardId": orchard, "networkId": network, "junctionId": junction,
        "dayBoundary": "UTC", "deliveredM3": float(sum(depth * area / 1000 for _, depth in selected)),
        "irrigationDays": len(values)}


def root_zone_phenology_config(parameters, target):
    rows = record(parameters, ("stages",))["stages"]
    if "coefficients" in target or not isinstance(rows, list) or not 1 <= len(rows) <= 26:
        raise ValueError("Provide orchard stage coefficients without a manual daily coefficient plan")
    table = {}
    for row in rows:
        record(row, ("stage", "basalCropCoefficient", "soilEvaporationCoefficient"))
        stage = row["stage"]
        if not isinstance(stage, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", stage) or stage in table:
            raise ValueError("Root-zone stage coefficients need unique stage IDs")
        table[stage] = (float(decimal(row["basalCropCoefficient"], 0, 2)),
                        float(decimal(row["soilEvaporationCoefficient"], 0, 2)))
    return orchard_asset(target), *orchard_root_zone_window(target), table


def orchard_plan_outlet_config(parameters, target):
    record(parameters, ("orchardId", "junctionId"))
    orchard, network, junction = parameters["orchardId"], target.get("networkId"), parameters["junctionId"]
    if not all(isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value)
               for value in (orchard, network, junction)):
        raise ValueError("Irrigation demand needs named orchard, network and junction assets")
    start = datetime.fromisoformat(target["startAt"])
    if (start.utcoffset() != timedelta(0) or start != start.replace(hour=0, minute=0, second=0, microsecond=0) or
            target.get("stepSeconds") != 86400):
        raise ValueError("Orchard demand transfer needs UTC midnight and daily hydraulic steps")
    steps = integer(target.get("steps"), 1, 730)
    if junction not in target.get("outlets", []):
        raise ValueError("Requested irrigation junction must be a published hydraulic outlet")
    nodes = target.get("junctions")
    if not isinstance(nodes, list):
        raise ValueError("Orchard demand transfer needs hydraulic junctions")
    selected = [row for row in nodes if isinstance(row, dict) and row.get("id") == junction]
    if len(selected) != 1 or "demandFactors" in selected[0]:
        raise ValueError("Provide one irrigation outlet without a manual demand pattern")
    nominal = decimal(selected[0].get("demandLps"), .000001, 10000)
    return orchard, network, junction, start.date(), steps, nominal


def orchard_plan_to_outlet_demand(source, target, parameters):
    orchard, network, junction, first, steps, nominal = orchard_plan_outlet_config(parameters, target)
    record(source, ("schema", "orchardId", "dayBoundary", "areaM2", "firstDate", "daily"))
    rows = source["daily"]
    if (source["schema"] != "panai.orchard-irrigation-plan.v1" or source["orchardId"] != orchard or
            source["dayBoundary"] != "UTC" or source["firstDate"] != first.isoformat() or
            not isinstance(rows, list) or len(rows) != steps):
        raise ValueError("Irrigation plan must match the entire hydraulic UTC window")
    factors = []
    planned = submitted = Decimal(0)
    for index, row in enumerate(rows):
        record(row, ("date", "volumeM3"))
        if row["date"] != (first + timedelta(days=index)).isoformat():
            raise ValueError("Irrigation plan dates must be continuous")
        amount = decimal(row["volumeM3"], 0, 1e10)
        accepted = min(amount, nominal * Decimal("86.4"))
        planned += amount
        submitted += accepted
        factors.append(float(accepted / (nominal * Decimal("86.4"))))
    nodes = [{**row, "demandFactors": factors} if row["id"] == junction else row for row in target["junctions"]]
    return {**target, "junctions": nodes}, {"orchardId": orchard, "networkId": network, "junctionId": junction,
        "firstDate": first.isoformat(), "days": steps, "requestedM3": float(planned),
        "submittedM3": float(submitted), "aboveOutletRatingM3": float(planned - submitted)}


def phenology_to_orchard_root_zone(source, target, parameters):
    orchard, first, count, table = root_zone_phenology_config(parameters, target)
    record(source, ("schema", "orchardId", "speciesId", "cultivarId", "startAt", "endAt", "chillHours",
                    "heatDegreeHours", "initialStage", "finalStage", "transitions", "frostEvents", "openFrost"),
           ("protection",))
    begin, end = (datetime.fromisoformat(source[key]) for key in ("startAt", "endAt"))
    start_at = datetime.fromisoformat(first.isoformat() + "T00:00:00Z")
    if (source["schema"] != "panai.orchard-phenology.v1" or source["orchardId"] != orchard or
            begin.utcoffset() != timedelta(0) or end.utcoffset() != timedelta(0) or
            begin > start_at or end < start_at + timedelta(days=count)):
        raise ValueError("Phenology must cover every complete UTC day of the selected orchard window")
    changes = source["transitions"]
    if not isinstance(changes, list) or len(changes) > 25:
        raise ValueError("Invalid orchard stage history")
    starting = source["initialStage"]
    timeline = [(begin, starting)]
    for entry in changes:
        record(entry, ("stage", "at"))
        moment = datetime.fromisoformat(entry["at"])
        if moment.utcoffset() != timedelta(0) or not timeline[-1][0] <= moment <= end:
            raise ValueError("Orchard stage transitions must be time-ordered UTC events")
        timeline.append((moment, entry["stage"]))
    if timeline[-1][1] != source["finalStage"]:
        raise ValueError("Orchard stage history disagrees with the terminal stage")
    index, plan = 0, []
    for day in range(count):
        at = start_at + timedelta(days=day)
        sunset = at + timedelta(days=1)
        basal = evaporation = 0.
        while at < sunset:
            while index + 1 < len(timeline) and timeline[index + 1][0] <= at:
                index += 1
            stage = timeline[index][1]
            if stage not in table:
                raise ValueError(f"Missing root-zone coefficients for stage {stage}")
            next_at = min(sunset, timeline[index + 1][0]) if index + 1 < len(timeline) else sunset
            fraction = (next_at - at).total_seconds() / 86400
            crop, soil = table[stage]
            basal += crop * fraction
            evaporation += soil * fraction
            at = next_at
        # Preserve the coefficient bounds despite round-off across intra-day transitions.
        plan.append([min(2., basal), min(2., evaporation)])
    return {**target, "coefficients": plan}, {"orchardId": orchard, "cultivarId": source["cultivarId"],
        "dayBoundary": "UTC", "firstDate": first.isoformat(), "days": count, "timeRule": "stage-duration-weighted"}


def orchard_resume(source, target, parameters):
    orchard = orchard_resume_config(parameters, target)
    record(source, ("schema", "orchardId", "modelSha256", "nextAt", "chillHours", "heatDegreeHours", "stageIndex", "openFrost"))
    if source["schema"] != "panai.orchard-checkpoint.v1" or source["orchardId"] != orchard:
        raise ValueError("Orchard continuation result must identify the same orchard")
    return {**target, "checkpoint": source}, {"orchardId": orchard, "nextAt": source["nextAt"],
                                             "modelSha256": source["modelSha256"]}


def orchard_wind_supply_config(parameters, target):
    record(parameters, ())
    record(target, ("schemaVersion", "orchardId"))
    integer(target["schemaVersion"], 1, 1)
    return orchard_asset(target)


def grid_supply_to_orchard_wind(source, target, parameters):
    record(source, ("schema", "gridId", "orchardId", "busId", "startAt", "stepSeconds", "requestedW", "availableW"))
    weather = target["weather"]
    step = integer(source["stepSeconds"], 60, 3600)
    if (source["schema"] != "panai.orchard-wind-grid-supply.v1" or source["orchardId"] != target["orchardId"] or
            "windMachine" not in target or step != weather["stepSeconds"] or
            datetime.fromisoformat(source["startAt"]) != datetime.fromisoformat(weather["startAt"])):
        raise ValueError("Wind machine grid offer must match the archived orchard and weather clock")
    requested, available = source["requestedW"], source["availableW"]
    if (not isinstance(requested, list) or not isinstance(available, list) or
            not 1 <= len(weather["temperatureC"]) == len(requested) == len(available) <= 256):
        raise ValueError("Wind machine offer must cover every orchard interval")
    limits = [float(decimal(cap, 0, float(decimal(want, 0, 1e6)))) for want, cap in zip(requested, available, strict=True)]
    return {**target, "availableWindMachineW": limits}, {"orchardId": source["orchardId"], "gridId": source["gridId"],
        "busId": source["busId"], "startAt": source["startAt"], "stepSeconds": step,
        "availableWh": math.fsum(limits) * step / 3600}


def grid_supply_to_wood_kiln(source, target, parameters):
    record(source, ("schema", "gridId", "facilityId", "busId", "startAt", "stepSeconds", "requestedW", "availableW"))
    step = integer(source["stepSeconds"], 30, 3600)
    if (source["schema"] != "panai.wood-kiln-grid-supply.v1" or source["facilityId"] != target["facilityId"] or
            "heater" not in target or source["startAt"] != target["startAt"] or step != target["stepSeconds"]):
        raise ValueError("Heater grid supply must match the archived kiln and heating clock")
    count = sum(phase["steps"] for phase in target["phases"])
    requested, available = source["requestedW"], source["availableW"]
    if not isinstance(requested, list) or not isinstance(available, list) or not 1 <= count == len(requested) == len(available) <= 256:
        raise ValueError("Grid supply must cover every kiln step")
    limits = [float(decimal(cap, 0, float(decimal(want, 0, 1e8)))) for want, cap in zip(requested, available, strict=True)]
    controls = ({"minimumDryingTemperatureC": parameters["minimumDryingTemperatureC"]}
                if "minimumDryingTemperatureC" in parameters else {})
    return {**target, **controls, "availableHeaterW": limits}, {"facilityId": source["facilityId"], "gridId": source["gridId"],
        "busId": source["busId"], "startAt": source["startAt"], "stepSeconds": step,
        "availableWh": math.fsum(limits) * step / 3600, **controls}


def fish_cohort_to_oxygen(source, target, parameters):
    water, group, start, phase, count, feed_start, feed_duration, respiration, feed_factor = (
        fish_oxygen_config(parameters, target))
    record(source, ("schema", "groupId", "speciesId", "dayBoundary", "startDate", "days"))
    if (source["schema"] != "panai.cohort-aquatic-load.v1" or source["groupId"] != group or
            source["speciesId"] != "fish" or source["dayBoundary"] != "UTC" or
            not isinstance(source["startDate"], str) or not re.fullmatch(r"\d{4}-\d\d-\d\d", source["startDate"])):
        raise ValueError("Expected a dated UTC fish cohort load")
    offset = (start.date() - date.fromisoformat(source["startDate"])).days
    if not isinstance(source["days"], list) or not 0 <= offset < offset + count <= len(source["days"]) <= 3650:
        raise ValueError("Fish cohort does not cover the complete UTC water window")
    demand_days = []
    for row in source["days"][offset:offset + count]:
        if not isinstance(row, list) or len(row) != 3:
            raise ValueError("Expected start biomass, end biomass and feed mass for each fish day")
        opening, closing, feed = (decimal(value, 0, limit) for value, limit in zip(row, (1e12, 1e12, 250e6)))
        demand_days.append([float(opening * respiration), float(closing * respiration), float(feed * feed_factor)])
    profile = {"groupId": group, "dayStartSeconds": phase, "feedingStartSeconds": feed_start,
               "feedingDurationSeconds": feed_duration, "days": demand_days}
    return {**target, "aquaticDemand": profile}, {"waterBodyId": water, "groupId": group, "speciesId": "fish",
        "firstDate": start.date().isoformat(), "dayCount": count, "dayBoundary": "UTC",
        "respirationGPerKgHour": float(respiration), "feedRelatedOxygenGPerKg": float(feed_factor),
        "feedingStartSeconds": feed_start, "feedingDurationSeconds": feed_duration}


def barn_state_config(parameters, target):
    record(parameters, ())
    if not isinstance(target, dict) or "initial" in target or not isinstance(target.get("barnId"), str):
        raise ValueError("Barn state continuation requires a barn template without initial conditions")
    power = target.get("ventilationPower", {})
    start = target.get("startAt", power.get("startAt") if isinstance(power, dict) else None)
    if not isinstance(start, str):
        raise ValueError("Barn continuation requires an explicit UTC start")
    envelope = record(target.get("envelope"), ("dryAirKg", "heatCapacityJK", "pressurePa", "conductanceWK"))
    if "airQuality" in target:
        record(target["airQuality"], ("animalCO2GramPerKgHour", "maximumCO2Ppm"))
    return target["barnId"], start, envelope


def barn_state_resume(source, target, parameters):
    barn, start, envelope = barn_state_config(parameters, target)
    record(source, ("schema", "barnId", "nextStartAt", "dryAirKg", "pressurePa", "heatCapacityJK",
                    "temperatureC", "humidityRatio", "co2Ppm"))
    if (source["schema"] != "panai.barn-state.v1" or source["barnId"] != barn or source["nextStartAt"] != start or
            any(source[key] != envelope[key] for key in ("dryAirKg", "pressurePa", "heatCapacityJK")) or
            (source["co2Ppm"] is not None) != ("airQuality" in target)):
        raise ValueError("Barn continuation must preserve identity, adjacent clock, storage and CO2 state")
    initial = {"temperatureC": float(decimal(source["temperatureC"], -60, 80)),
               "humidityRatio": float(decimal(source["humidityRatio"], 0, 1000))}
    if source["co2Ppm"] is not None:
        initial["co2Ppm"] = float(decimal(source["co2Ppm"], 0, 100000))
    return {**target, "initial": initial}, {"barnId": barn, "startAt": start, **initial}


def dewatering_mineral_config(parameters, target):
    record(parameters, ("domainId", "wellIds", "usableFraction"))
    water = target.get("water") if isinstance(target, dict) else None
    if not isinstance(water, dict) or "makeupAvailableM3h" in water or not isinstance(target.get("plantId"), str):
        raise ValueError("Dewatering transfer requires a wet plant without a manual makeup schedule")
    domain, wells = parameters["domainId"], parameters["wellIds"]
    if (not isinstance(domain, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", domain) or
            not isinstance(wells, list) or not 1 <= len(wells) <= 64 or
            not all(isinstance(name, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", name) for name in wells) or
            len(set(wells)) != len(wells)):
        raise ValueError("Dewatering transfer requires a domain and distinct extraction wells")
    return (target["plantId"], domain, integer(target.get("stepSeconds"), 1, 3600),
            integer(target.get("steps"), 1, 256), float(decimal(parameters["usableFraction"], 0, 1)))


def dewatering_to_mineral(source, target, parameters):
    plant, domain, step, steps, usable = dewatering_mineral_config(parameters, target)
    if not isinstance(source, dict) or source.get("schema") != "panai.groundwater-result.v1" or source.get("domainId") != domain:
        raise ValueError("Expected the selected MODFLOW extraction domain")
    extraction = record(source.get("dewateringPower"), ("startAt", "durationSeconds", "electricW",
                                                         "energyWh", "extractedVolumeM3", "pumps"))
    if extraction["startAt"] != target.get("startAt") or extraction["durationSeconds"] != step * steps:
        raise ValueError("Mine-water and processing clocks must have the same UTC start and duration")
    pumps = extraction["pumps"]
    if not isinstance(pumps, list) or not 1 <= len(pumps) <= 64:
        raise ValueError("MODFLOW result lacks the extraction well budget")
    rates = {}
    for pump in pumps:
        name = pump["wellId"]
        if not isinstance(name, str) or name in rates:
            raise ValueError("Expected unique MODFLOW extraction wells")
        rates[name] = float(decimal(pump["flowM3S"], 0, 100))
    if not math.isclose(math.fsum(rates.values()) * step * steps, float(decimal(extraction["extractedVolumeM3"], 0, 1e12)),
                        rel_tol=1e-9, abs_tol=1e-8):
        raise ValueError("MODFLOW extraction rates do not close with the reported water volume")
    wells = parameters["wellIds"]
    if not all(name in rates for name in wells):
        raise ValueError("Selected well did not publish a native extraction rate")
    flow = math.fsum(rates[name] for name in wells)
    if flow * usable * 3600 > 1e7:
        raise ValueError("Dewatering exceeds the mineral makeup flow contract")
    water = {**target["water"], "makeupAvailableM3h": [flow * usable * 3600] * steps}
    routed = flow * step * steps
    return {**target, "water": water}, {"plantId": plant, "domainId": domain, "wellIds": wells,
        "selectedExtractedM3": routed, "usableFraction": usable, "makeupAvailableM3": routed * usable,
        "startAt": extraction["startAt"], "stepSeconds": step}


def mineral_buffer_config(parameters, target):
    record(parameters, ())
    water = target.get("water") if isinstance(target, dict) else None
    if not isinstance(water, dict) or not isinstance(target.get("plantId"), str):
        raise ValueError("Mineral buffer continuation requires a wet process and a plant ID")
    buffer = record(water.get("buffer"), ("capacityM3", "returnDelaySteps"))
    return (target["plantId"], integer(target.get("stepSeconds"), 1, 3600),
            decimal(buffer["capacityM3"], .001, 1e9), integer(buffer["returnDelaySteps"], 1, 256))


def mineral_buffer_resume(source, target, parameters):
    plant, step, capacity, delay = mineral_buffer_config(parameters, target)
    record(source, ("schema", "plantId", "nextStartAt", "stepSeconds", "capacityM3", "returnDelaySteps",
                    "volumeM3", "inTransitM3"))
    if (source["schema"] != "panai.mineral-return-buffer.v1" or source["plantId"] != plant or
            source["nextStartAt"] != target.get("startAt") or source["stepSeconds"] != step or
            decimal(source["capacityM3"], .001, 1e9) != capacity or source["returnDelaySteps"] != delay):
        raise ValueError("Mineral buffer continuation must preserve plant, adjacent clock, capacity and delay")
    if not isinstance(source["inTransitM3"], list) or len(source["inTransitM3"]) != delay:
        raise ValueError("Mineral buffer checkpoint must contain the complete arrival queue")
    pending = [float(decimal(value, 0, 1e9)) for value in source["inTransitM3"]]
    volume = float(decimal(source["volumeM3"], 0, float(capacity)))
    water = target["water"]
    buffer = {**water["buffer"], "initialM3": volume, "initialInTransitM3": pending}
    return {**target, "water": {**water, "buffer": buffer}}, {
        "plantId": plant, "startAt": source["nextStartAt"], "stepSeconds": step,
        "initialM3": volume, "initialInTransitM3": math.fsum(pending)}


def mineral_supply_config(parameters, target):
    record(parameters, ())
    record(target, ("schemaVersion", "plantId"))
    if type(target["schemaVersion"]) is not int or target["schemaVersion"] != 1 or not isinstance(target["plantId"], str):
        raise ValueError("Provide the plant ID and schema version for mineral replay")
    return target["plantId"]


def mineral_supply_to_process(source, target, parameters):
    record(source, ("schema", "gridId", "plantId", "busId", "startAt", "stepSeconds", "requestedW", "availableW"))
    step, count = integer(target["stepSeconds"], 1, 3600), integer(target["steps"], 1, 256)
    if (source["schema"] != "panai.mineral-grid-supply.v1" or source["plantId"] != target["plantId"] or
            source["startAt"] != target["startAt"] or source["stepSeconds"] != step):
        raise ValueError("Grid supply must match the original mineral processing clock and plant")
    requested, available = source["requestedW"], source["availableW"]
    if (not isinstance(requested, list) or not isinstance(available, list) or not len(requested) == len(available) == count):
        raise ValueError("Mineral processing supply must cover every dispatch interval")
    limits = [float(decimal(cap, 0, float(decimal(want, 0, 1e9)))) for want, cap in zip(requested, available, strict=True)]
    return {**target, "availableGridW": limits}, {"gridId": source["gridId"], "plantId": source["plantId"],
        "busId": source["busId"], "startAt": source["startAt"], "stepSeconds": step,
        "supplyBudgetWh": math.fsum(limits) * step / 3600}


def milling_supply_config(parameters, target):
    record(parameters, (), ("minimumSpeedScale",))
    decimal(parameters.get("minimumSpeedScale", .25), .1, 1)
    record(target, ("schemaVersion", "machineId"))
    if type(target["schemaVersion"]) is not int or target["schemaVersion"] != 1 or not isinstance(target["machineId"], str):
        raise ValueError("Provide the machine ID and schema version for milling replay")
    return target["machineId"]


def milling_supply_to_machine(source, target, parameters):
    record(source, ("schema", "gridId", "machineId", "busId", "startAt", "stepSeconds", "requestedW", "availableW"))
    clock = record(target.get("electricalClock"), ("startAt", "stepSeconds", "steps"))
    step, count = integer(clock["stepSeconds"], 1, 3600), integer(clock["steps"], 1, 256)
    if (source["schema"] != "panai.milling-grid-supply.v1" or source["machineId"] != target.get("machineId") or
            source["startAt"] != clock["startAt"] or source["stepSeconds"] != step):
        raise ValueError("Grid supply must match the original milling clock and machine")
    requested, available = source["requestedW"], source["availableW"]
    if (not isinstance(requested, list) or not isinstance(available, list) or not len(requested) == len(available) == count):
        raise ValueError("Milling power supply must cover the dispatch intervals")
    limits = [float(decimal(cap, 0, float(decimal(want, 0, 1e9)))) for want, cap in zip(requested, available, strict=True)]
    supply = {"availableW": limits, "minimumSpeedScale": parameters.get("minimumSpeedScale", .25)}
    return {**target, "gridSupply": supply}, {"gridId": source["gridId"], "machineId": source["machineId"],
        "busId": source["busId"], "startAt": source["startAt"], "stepSeconds": step,
        "supplyBudgetWh": math.fsum(limits) * step / 3600}


def battery_cutoff_config(parameters, target):
    record(parameters, ())
    if (not isinstance(target, dict) or "pumpPowerCutoffSeconds" in target or
            not isinstance(target.get("pumps"), list) or not target["pumps"]):
        raise ValueError("Battery replay requires the original pumped network without a manual cutoff")
    return integer(target.get("stepSeconds"), 1, 86400) * integer(target.get("steps"), 1, 2000)


def battery_cutoff_to_network(source, target, parameters):
    horizon = battery_cutoff_config(parameters, target)
    record(source, ("schema", "batteryId", "requestedSeconds", "suppliedUntilSeconds", "termination",
                    "servedDischargeWh", "unservedDischargeWh"))
    if source["schema"] != "panai.battery-supply.v1" or source["requestedSeconds"] != horizon:
        raise ValueError("Battery supply timeline differs from the hydraulic replay")
    supplied = decimal(source["suppliedUntilSeconds"], 0, horizon)
    termination = source["termination"]
    if termination == "final time" and supplied == horizon:
        cutoff = None
    elif termination in ("event: Minimum voltage [V]", "event: PanAI bus undervoltage",
                         "event: undervoltage at step start"):
        cutoff = math.floor(supplied)
    else:
        raise ValueError("Expected a complete battery run or a native undervoltage event")
    effective = target if cutoff is None else {**target, "pumpPowerCutoffSeconds": cutoff}
    return effective, {"batteryId": source["batteryId"], "termination": termination,
                       "batterySuppliedUntilSeconds": float(supplied), "pumpPowerCutoffSeconds": cutoff,
                       "batteryServedWh": float(decimal(source["servedDischargeWh"], 0, 1e12)),
                       "batteryUnservedWh": float(decimal(source["unservedDischargeWh"], 0, 1e12)),
                       "eventTimeRule": "floor-to-native-hydraulic-second"}


def crop_weather_config(parameters, target):
    record(parameters, ())
    if not isinstance(target, dict) or "weather" in target:
        raise ValueError("Weather transfer requires a crop template without manual weather")
    field = target.get("fieldId")
    if not isinstance(field, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", field):
        raise ValueError("Weather transfer requires a stable field ID")
    return field


def weather_to_aquacrop(source, target, parameters):
    field = crop_weather_config(parameters, target)
    record(source, ("schema", "fieldId", "firstDate", "lastDate", "source", "daily"), ("dayBoundary",))
    if source["schema"] != "panai.field-weather.v1" or source["fieldId"] != field:
        raise ValueError("Weather forcing does not match the crop field")
    origin = record(source["source"], ("kind", "reference"))
    rows = source["daily"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= 730:
        raise ValueError("Weather forcing must contain 1 to 730 daily rows")
    first = date.fromisoformat(source["firstDate"])
    last = first + timedelta(days=len(rows) - 1)
    if last.isoformat() != source["lastDate"] or not first <= date.fromisoformat(target["plantingDate"]) <= last:
        raise ValueError("Weather and planting calendar coverage do not match")
    daily = []
    floor_days = 0
    for row in rows:
        if not isinstance(row, list) or len(row) != 4:
            raise ValueError("Invalid daily crop forcing row")
        low = float(decimal(row[0], -60, 65))
        high = float(decimal(row[1], low, 65))
        rain = float(decimal(row[2], 0, 1000))
        et = float(decimal(row[3], 0, 30))
        floor_days += et < .1
        daily.append([low, high, rain, max(.1, et)])
    effective = {**target, "weather": {"firstDate": first.isoformat(), "daily": daily}}
    return effective, {"fieldId": field, "firstDate": first.isoformat(), "lastDate": last.isoformat(),
                       "dayBoundary": source.get("dayBoundary", "unspecified"),
                       "weatherDays": len(daily), "sourceKind": origin["kind"], "sourceReference": origin["reference"],
                       "aquacropEtFloorDays": floor_days}


def circuit_heat_board_config(parameters, target):
    names = record(parameters, ("nodesByResistor",))["nodesByResistor"]
    board, nodes = target.get("boardId"), target.get("nodes")
    if ("heat" in target or not isinstance(board, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", board)
            or not isinstance(nodes, list) or not isinstance(names, dict) or not 1 <= len(names) <= 16):
        raise ValueError("Board heat transfer requires named thermal nodes and no manually entered heat")
    allowed = {item.get("id") for item in nodes if isinstance(item, dict)}
    if any(not isinstance(value, str) or value not in allowed for value in names.values()):
        raise ValueError("Assign each resistor to a declared thermal node")
    return board


def circuit_heat_to_board(source, target, parameters):
    board = circuit_heat_board_config(parameters, target)
    record(source, ("schema", "circuitId", "stepSeconds", "steps", "resistors"))
    rows, names = source["resistors"], parameters["nodesByResistor"]
    if (source["schema"] != "panai.circuit-resistor-heat.v1" or source["circuitId"] != board or
            not isinstance(rows, list) or len(rows) != len(names)):
        raise ValueError("Board heat requires all selected resistor loads from the original circuit")
    step = float(decimal(source["stepSeconds"], 1e-12, 1000))
    count = integer(source["steps"], 1, 256)
    histories = []
    seen = set()
    for row in rows:
        record(row, ("elementId", "resistanceOhm", "energyJ"))
        name, values = row["elementId"], row["energyJ"]
        if (not isinstance(name, str) or name not in names or name in seen or
                not isinstance(values, list) or len(values) != count):
            raise ValueError("Resistor heat mapping needs distinct IDs and a complete clock")
        seen.add(name)
        histories.append({"id": name, "nodeId": names[name],
                          "energyJ": [float(decimal(value, 0, 1e12)) for value in values]})
    heat = {"stepSeconds": step, "steps": count, "sources": histories}
    return {**target, "heat": heat}, {"boardId": board, "stepSeconds": step, "steps": count,
        "energyJ": math.fsum(value for row in histories for value in row["energyJ"]), "nodesByResistor": names}


def thermal_interlock_circuit_config(parameters, target):
    record(parameters, ("sourceIds", "transitionSeconds"), ("seriesSwitch",))
    source_ids, board = parameters["sourceIds"], target.get("circuitId")
    if (not isinstance(board, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", board) or
            {"acSweep", "thermalSourceSwitches"} & target.keys() or
            not isinstance(source_ids, list) or not 1 <= len(source_ids) <= 16 or
            not all(isinstance(name, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", name) for name in source_ids) or
            len(set(source_ids)) != len(source_ids)):
        raise ValueError("Thermal interlock needs a transient board and named DC sources")
    decimal(parameters["transitionSeconds"], 1e-12, 1000)
    decimal(target.get("stopSeconds"), 1e-12, 1000)
    elements = target.get("elements")
    if not isinstance(elements, list):
        raise ValueError("Specify the transient electrical elements to replay")
    matching = [element for element in elements if isinstance(element, dict) and element.get("id") in source_ids]
    if len(matching) != len(source_ids) or {element["id"] for element in matching} != set(source_ids):
        raise ValueError("Interlock replay needs every selected DC source once")
    for element in matching:
        record(element, ("kind", "id", "positive", "negative", "valueSI"))
        if element["kind"] not in ("V", "I"):
            raise ValueError("Interlock replay switches independent DC source amplitudes")
        decimal(element["valueSI"], -1e6, 1e6)
    if "seriesSwitch" in parameters:
        switch = record(parameters["seriesSwitch"], ("onResistanceOhm", "offResistanceOhm"))
        on = decimal(switch["onResistanceOhm"], 1e-9, 1e3)
        off = decimal(switch["offResistanceOhm"], 1e3, 1e15)
        if off <= on or any(element["kind"] != "V" for element in matching):
            raise ValueError("Series switching requires independent voltage sources and higher off resistance")
    return board


def thermal_interlock_to_circuit(source, target, parameters):
    board = thermal_interlock_circuit_config(parameters, target)
    record(source, ("schema", "boardId", "sensorNodeId", "tripC", "resetC", "restart", "minimumOffSteps",
                    "gatedSourceIds", "stepSeconds", "steps", "initialEnergized", "transitions", "suppressedHeatJ"))
    if source["schema"] != "panai.board-thermal-interlock.v1" or source["boardId"] != board:
        raise ValueError("Interlock output must come from the original thermal board")
    step = float(decimal(source["stepSeconds"], 1e-12, 1000))
    steps = integer(source["steps"], 1, 256)
    stop = target["stopSeconds"]
    rise = float(decimal(parameters["transitionSeconds"], 1e-12, 1000))
    if not math.isclose(step * steps, stop, rel_tol=1e-11, abs_tol=1e-15) or rise >= step:
        raise ValueError("Thermal clock must cover the electrical transient and each finite ramp must fit its step")
    events = source["transitions"]
    state = source["initialEnergized"]
    if type(state) is not bool or not isinstance(events, list) or len(events) > steps:
        raise ValueError("Invalid interlock state history")
    points = [[0, int(state)]]
    previous = 0
    count = 0
    for event in events:
        record(event, ("afterStep", "energized", "sensorTemperatureC"))
        index = integer(event["afterStep"], 1, steps)
        next_state = event["energized"]
        if index <= previous or type(next_state) is not bool or next_state == state:
            raise ValueError("Interlock transitions must be strictly ordered and alternate")
        if index < steps:
            start = index * step
            end = start + rise
            if not points[-1][0] < start < end < stop:
                raise ValueError("Transition precision is finer than the transient clock can represent")
            points.extend(([start, int(state)], [end, int(next_state)]))
            count += 1
        previous, state = index, next_state
    points.append([stop, points[-1][1]])
    evidence = {"boardId": board, "sensorNodeId": source["sensorNodeId"], "sourceIds": parameters["sourceIds"],
        "transitionSeconds": rise, "appliedTransitions": count, "initialEnergized": source["initialEnergized"]}
    if "seriesSwitch" in parameters:
        switches = [{"sourceId": name, "controlPoints": points, **parameters["seriesSwitch"]}
                    for name in parameters["sourceIds"]]
        return {**target, "thermalSourceSwitches": switches}, {**evidence, "mode": "series-switch"}
    sources = set(parameters["sourceIds"])
    elements = []
    for element in target["elements"]:
        if element["id"] in sources:
            value = element["valueSI"]
            points_for_source = [[t, value * gate] for t, gate in points]
            elements.append({key: val for key, val in element.items() if key != "valueSI"} |
                            {"points": points_for_source})
        else:
            elements.append(element)
    return {**target, "elements": elements}, {**evidence, "mode": "zeroed-source"}


def thermal_circuit_config(parameters, target):
    rows = record(parameters, ("resistors",))["resistors"]
    circuit = target.get("circuitId")
    if ("resistorTemperatures" in target or not isinstance(circuit, str) or
            not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", circuit) or not isinstance(rows, list) or not 1 <= len(rows) <= 16):
        raise ValueError("Specify a circuit and resistors without inline temperature overrides")
    seen = set()
    for row in rows:
        record(row, ("resistorId", "thermalNodeId", "referenceTemperatureC", "coefficientPerK"))
        resistor, node = row["resistorId"], row["thermalNodeId"]
        if (not all(isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value)
                    for value in (resistor, node)) or resistor in seen):
            raise ValueError("Provide distinct resistor IDs and stable thermal node IDs")
        seen.add(resistor)
        decimal(row["referenceTemperatureC"], -150, 2000)
        decimal(row["coefficientPerK"], -.05, .05)
    return circuit


def board_temperature_to_circuit(source, target, parameters):
    circuit = thermal_circuit_config(parameters, target)
    record(source, ("schema", "boardId", "stepSeconds", "steps", "ambientC", "nodes", "heatInputJ", "heatToAmbientJ",
                    "storedEnergyChangeJ", "energyBalanceErrorJ", "maximumStepBalanceErrorJ"))
    rows = source["nodes"]
    if (source["schema"] != "panai.board-thermal.v1" or source["boardId"] != circuit or
            not isinstance(rows, list) or not 1 <= len(rows) <= 64):
        raise ValueError("Temperature feedback requires the same board's thermal snapshot")
    nodes = {row["id"]: row for row in rows}
    if len(nodes) != len(rows):
        raise ValueError("Temperature feedback needs distinct thermal node IDs")
    adjusted = []
    for spec in parameters["resistors"]:
        node = nodes.get(spec["thermalNodeId"])
        if node is None:
            raise ValueError("Temperature feedback references an unknown thermal node")
        adjusted.append({key: value for key, value in spec.items() if key != "thermalNodeId"} |
                        {"temperatureC": float(decimal(node["finalC"], -150, 2000))})
    return {**target, "resistorTemperatures": adjusted}, {"circuitId": circuit,
        "temperatureSource": "terminal-sampled", "resistors": adjusted}


RESULT_ADAPTERS = {"harvest-batches": (harvest_config, harvest_batches),
                   "exchanger-outlet-to-manifold": (exchanger_manifold_config, exchanger_outlet_to_manifold),
                   "manifold-branch-to-inlet": (manifold_inlet_config, manifold_branch_to_inlet),
                   "manifold-branch-to-hot-inlet": (lambda p, t: manifold_exchanger_config("hot", p, t),
                                                     lambda s, t, p: manifold_branch_to_exchanger("hot", s, t, p)),
                   "manifold-branch-to-cold-inlet": (lambda p, t: manifold_exchanger_config("cold", p, t),
                                                      lambda s, t, p: manifold_branch_to_exchanger("cold", s, t, p)),
                   "pump-window-to-hot-inlet": (lambda p, t: pump_window_exchanger_config("hot", p, t),
                                                lambda s, t, p: pump_window_to_exchanger("hot", s, t, p)),
                   "pump-window-to-cold-inlet": (lambda p, t: pump_window_exchanger_config("cold", p, t),
                                                 lambda s, t, p: pump_window_to_exchanger("cold", s, t, p)),
                   "grid-supply-to-fluid-pump": (fluid_pump_supply_config, grid_supply_to_fluid_pump),
                   "hydraulic-process-to-heat": (hydraulic_process_heat_config, hydraulic_process_to_heat),
                   "hydraulic-heat-to-buffer": (hydraulic_heat_buffer_config, hydraulic_heat_to_buffer),
                   "thermal-buffer-resume": (thermal_buffer_resume_config, thermal_buffer_resume),
                   "buffer-shortfall-to-auxiliary-heat": (auxiliary_buffer_config, buffer_shortfall_to_auxiliary_heat),
                   "grid-supply-to-auxiliary-heat": (auxiliary_supply_config, grid_supply_to_auxiliary_heat),
                   "auxiliary-heat-to-network": (auxiliary_network_config, auxiliary_heat_to_network),
                   "hydraulic-heat-interval-to-hot-inlet": (lambda p, t: hydraulic_heat_exchanger_config("hot", p, t),
                                                           lambda s, t, p: hydraulic_heat_interval_to_exchanger("hot", s, t, p)),
                   "hydraulic-heat-interval-to-cold-inlet": (lambda p, t: hydraulic_heat_exchanger_config("cold", p, t),
                                                            lambda s, t, p: hydraulic_heat_interval_to_exchanger("cold", s, t, p)),
                   "thermal-interlock-to-circuit": (thermal_interlock_circuit_config, thermal_interlock_to_circuit),
                   "board-temperature-to-circuit": (thermal_circuit_config, board_temperature_to_circuit),
                   "circuit-heat-to-board": (circuit_heat_board_config, circuit_heat_to_board),
                   "tank-resume": (tank_resume_config, tank_resume),
                   "water-world-resume": (water_world_resume_config, water_world_resume),
                   "daily-water-to-irrigation": (daily_water_config, daily_water_to_irrigation),
                   "daily-water-to-irrigation-availability": (water_availability_config, water_to_irrigation_availability),
                   "outlet-to-irrigation": (hydraulic_irrigation_config, hydraulic_to_irrigation),
                   "chloride-to-irrigation": (chloride_irrigation_config, chloride_to_irrigation),
                   "soil-chloride-to-groundwater": (soil_recharge_config, soil_chloride_to_groundwater),
                   "outlet-to-irrigation-availability": (hydraulic_availability_config, hydraulic_to_availability),
                   "freshwater-temperature-to-saturation": (freshwater_config, freshwater_temperature),
                   "arrivals-to-operations": (arrival_config, arrivals_to_operations),
                   "flight-arrival-to-airport": (airport_arrival_config, flight_arrival_to_airport),
                   "rescue-to-operations": (arrival_config, rescue_to_operations),
                   "voyage-to-berth": (arrival_config, marine_to_berth),
                   "fmi-network-resume": (fmi_resume_config, fmi_resume_transfer),
                   "world-state-to-cosmos3": (cosmos_world_config, cosmos_world_transfer),
                   "immesh-to-gazebo": (immesh_to_gazebo_config, immesh_to_gazebo_transfer),
                   "gazebo-mesh-to-gaussian": (gazebo_mesh_to_gaussian_config, gazebo_mesh_to_gaussian_transfer),
                   "cross-solver-resume": (cross_solver_resume_config, cross_solver_resume_transfer),
                   "coupled-world-resume": (coupled_world_resume_config, coupled_world_resume_transfer),
                   "tide-to-berth": (tide_berth_config, tide_to_berth),
                   "coastal-wave-to-berth": (wave_berth_config, coastal_wave_to_berth),
                   "tide-to-coastal-wave": (coastal_tide_config, tide_to_coastal_wave),
                   "coastal-spectrum-to-voyage": (coastal_voyage_config, coastal_spectrum_to_voyage),
                   "rail-stop-to-operations": (rail_stop_config, rail_stop_to_operations),
                   "rail-fleet-to-operations": (rail_stop_config, rail_fleet_to_operations),
                   "rail-to-crowd": (rail_crowd_config, rail_to_crowd),
                   "rail-fleet-to-crowd": (rail_crowd_config, rail_to_crowd),
                   "crowd-clearance-to-rail-dwell": (crowd_dwell_config, crowd_clearance_to_dwell),
                   "pump-energy-to-battery": (pump_energy_config, pump_energy_to_battery),
                   "electrical-load-to-battery": (electrical_load_config, electrical_load_to_battery),
                   "orbit-array-to-battery": (orbit_array_battery_config, orbit_array_to_battery),
                   "orbit-irradiance-to-thermal": (spacecraft_thermal_config, orbit_irradiance_to_thermal),
                   "spacecraft-heater-to-battery": (spacecraft_heater_battery_config, spacecraft_heater_to_battery),
                   "orbit-array-to-shared-bus": (shared_array_config, orbit_array_to_shared_bus),
                   "spacecraft-heater-to-shared-bus": (shared_heater_config, spacecraft_heater_to_shared_bus),
                   "spacecraft-cutoff-to-thermal": (spacecraft_cutoff_config, spacecraft_cutoff_to_thermal),
                   "battery-selection-to-battery": (battery_selection_config, battery_selection_to_battery),
                   "cold-load-to-battery": (electrical_load_config, cold_load_to_battery),
                   "battery-supply-to-cold-storage": (cold_battery_replay_config, cold_battery_to_storage),
                   "electrical-load-to-grid": (electrical_load_grid_config, electrical_load_to_grid),
                   "airport-stand-to-grid": (airport_stand_grid_config, airport_stand_to_grid),
                   "electrical-load-to-shared-grid": (shared_load_grid_config, electrical_load_to_shared_grid),
                   "weather-to-solar-pv": (solar_weather_config, weather_to_solar),
                   "weather-to-wind-power": (wind_weather_config, weather_to_wind),
                   "pv-generation-to-grid": (pv_grid_config, pv_generation_to_grid),
                   "wind-generation-to-grid": (wind_grid_config, wind_generation_to_grid),
                   "drive-cycle-to-vehicle": (drive_cycle_config, drive_cycle_to_vehicle),
                   "route-to-cold-storage": (route_cold_config, route_to_cold_storage),
                   "road-weather-to-cold-storage": (road_weather_config, road_weather_to_storage),
                   "vehicle-arrival-to-charging": (vehicle_charging_config, vehicle_arrival_to_charging),
                   "grid-supply-to-charging": (charging_supply_config, charging_supply_to_station),
                   "grid-supply-to-cold-storage": (cold_supply_config, cold_supply_to_storage),
                   "grid-supply-to-milling": (milling_supply_config, milling_supply_to_machine),
                   "grid-supply-to-mineral": (mineral_supply_config, mineral_supply_to_process),
                   "mineral-buffer-resume": (mineral_buffer_config, mineral_buffer_resume),
                   "dewatering-to-mineral": (dewatering_mineral_config, dewatering_to_mineral),
                   "cohort-to-barn": (cohort_barn_config, cohort_to_barn),
                   "fish-cohort-to-oxygen": (fish_oxygen_config, fish_cohort_to_oxygen),
                   "grid-supply-to-pond-aerator": (pond_aerator_supply_config, pond_aerator_supply_to_oxygen),
                   "grid-supply-to-wood-kiln": (wood_kiln_supply_config, grid_supply_to_wood_kiln),
                   "site-weather-to-orchard": (orchard_weather_config, site_weather_to_orchard),
                   "orchard-state-resume": (orchard_resume_config, orchard_resume),
                   "daily-weather-to-orchard-root-zone": (root_zone_weather_config, daily_weather_to_orchard_root_zone),
                   "outlet-to-orchard-root-zone": (root_zone_outlet_config, outlet_to_orchard_root_zone),
                   "phenology-to-orchard-root-zone": (root_zone_phenology_config, phenology_to_orchard_root_zone),
                   "orchard-plan-to-outlet-demand": (orchard_plan_outlet_config, orchard_plan_to_outlet_demand),
                   "grid-supply-to-orchard-wind": (orchard_wind_supply_config, grid_supply_to_orchard_wind),
                   "forest-opening-stock": (forest_change_config, forest_opening_stock),
                   "forest-closing-stock": (forest_change_config, forest_closing_stock),
                   "forest-stock-to-timber-loading": (timber_loading_config, forest_stock_to_timber_loading),
                   "station-service-to-road-freight": (station_road_freight_config, station_service_to_road_freight),
                   "station-service-to-sawmill": (sawmill_intake_config, station_service_to_sawmill),
                   "sawmill-recovery-to-kiln": (recovery_kiln_config, sawmill_recovery_to_kiln),
                   "barn-state-resume": (barn_state_config, barn_state_resume),
                   "grid-supply-to-surface-pumps": (surface_pump_supply_config, surface_pump_supply),
                   "grid-supply-to-stormwater-pumps": (stormwater_pump_supply_config, stormwater_pump_supply),
                   "grid-supply-to-food-thermal": (food_supply_config, food_supply_to_process),
                   "grid-supply-to-hydraulic": (hydraulic_grid_config, hydraulic_grid_replay),
                   "stormwater-to-road-speed": (stormwater_road_config, stormwater_to_road_speed),
                   "stormwater-overflow-to-surface": (overflow_surface_config, overflow_to_surface),
                   "dem-to-surface": (dem_surface_config, dem_to_surface),
                   "dem-to-stormwater": (dem_stormwater_config, dem_to_stormwater),
                   "grid-supply-to-barn": (barn_supply_config, barn_supply_to_climate),
                   "grid-supply-to-mushroom-room": (mushroom_supply_config, mushroom_supply_to_room),
                   "mushroom-room-state-resume": (mushroom_state_config, mushroom_state_resume),
                   "site-weather-to-mushroom-room": (mushroom_weather_config, site_weather_to_mushroom_room),
                   "mushroom-condensate-to-tank": (mushroom_condensate_config, mushroom_condensate_to_tank),
                   "geology-grid-to-groundwater": (geology_grid_config, geology_grid_to_groundwater),
                   "groundwater-head-to-physicsnemo": (groundwater_head_config, groundwater_head_to_physicsnemo),
                   "thresholds-to-logic": (digital_threshold_config, digital_threshold_transfer),
                   "textile-batch-to-finishing": (textile_finishing_config, textile_batch_to_finishing),
                   "garment-to-inspection": (garment_inspection_config, garment_to_inspection),
                   "elbow-forward-to-inverse": (elbow_forward_replay_config, elbow_forward_replay),
                   "garment-inspection-to-production": (garment_production_config, garment_inspection_to_production),
                   "garment-revision-to-production": (garment_revision_production_config, garment_revision_to_production),
                   "garment-baseline-inspection": (garment_revision_config, garment_baseline_inspection),
                   "garment-candidate-inspection": (garment_revision_config, garment_candidate_inspection),
                   "textile-batch-to-cloth": (textile_batch_cloth_config, textile_batch_to_cloth),
                   "station-service-to-cold-storage": (cold_receiving_config, station_service_to_cold_storage),
                   "station-service-to-rail-loading": (rail_loading_config, station_service_to_rail),
                   "rail-freight-to-operations": (arrival_config, rail_freight_to_operations),
                   "grid-supply-to-rail": (rail_supply_config, rail_supply_to_power_replay),
                   "grid-supply-to-rail-fleet": (rail_fleet_supply_config, rail_fleet_supply_to_power_replay),
                   "station-service-to-shore-power": (shore_station_config, station_to_shore_load),
                   "grid-supply-to-shore-power": (shore_supply_config, shore_supply_replay),
                   "station-service-to-quay-crane": (quay_crane_station_config, station_to_quay_crane),
                   "grid-supply-to-quay-crane": (quay_crane_supply_config, quay_crane_supply_replay),
                   "crane-cargo-to-yard": (arrival_config, crane_cargo_to_yard),
                   "food-thermal-to-cold-storage": (food_cold_config, food_thermal_to_cold_storage),
                   "cold-cargo-to-storage": (cold_cargo_config, cold_cargo_to_storage),
                   "stream-to-hot-inlet": (lambda p, t: exchanger_stream_config("hot", p, t),
                                           lambda s, t, p: exchanger_stream_transfer("hot", s, t, p)),
                   "stream-to-cold-inlet": (lambda p, t: exchanger_stream_config("cold", p, t),
                                            lambda s, t, p: exchanger_stream_transfer("cold", s, t, p)),
                   "battery-cutoff-to-network": (battery_cutoff_config, battery_cutoff_to_network),
                   "weather-to-aquacrop": (crop_weather_config, weather_to_aquacrop)}
