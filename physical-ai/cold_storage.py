"""Cold-room air, cargo and refrigeration energy on a shared phase clock."""

import csv
from datetime import datetime
from decimal import Decimal
import json
import math
from pathlib import Path
import re
import runpy


validation = runpy.run_path(str(Path(__file__).with_name("physical_ai_world.py")))
record, scalar, unique_object = (validation[name] for name in ("record", "scalar", "unique_object"))


def above_seconds(start, end, threshold, duration):
    if min(start, end) > threshold:
        return duration
    if max(start, end) <= threshold:
        return 0.
    return duration * (max(start, end) - threshold) / abs(end - start)


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
        raise ValueError("Expected a stable cold-store, phase or cargo ID")
    return value


def read_cargo(items):
    if not isinstance(items, list) or len(items) > 16:
        raise ValueError("Provide up to 16 cargo lots")
    result = {}
    for item in items:
        record(item, ("id", "massKg", "cpJKgK", "airToCargoWK", "initialK", "reportAboveK"), ("loadAtMs",))
        name = identifier(item["id"])
        if name in result:
            raise ValueError(f"Duplicate cold-storage cargo {name}")
        initial = scalar(item["initialK"], 235, 325)
        mass = scalar(item["massKg"], .01, 1e6)
        at = item.get("loadAtMs", 0)
        if type(at) is not int or not 0 <= at <= 604800000:
            raise ValueError("Cargo load time requires nonnegative milliseconds")
        specific_heat = scalar(item["cpJKgK"], 100, 10000)
        result[name] = {"capacity": mass * specific_heat, "cpJKgK": specific_heat,
                        "transfer": scalar(item["airToCargoWK"], .001, 1e6),
                        "initialK": initial, "temperatureK": initial, "peakK": initial, "secondsAbove": 0.,
                        "threshold": scalar(item["reportAboveK"], 235, 325), "loadAt": at / 1000, "massKg": mass}
    return result


def phases_from(items, humid, pressure):
    if not isinstance(items, list) or not 1 <= len(items) <= 64:
        raise ValueError("Provide 1 to 64 consecutive cold-storage phases")
    phases, names = [], set()
    for item in items:
        record(item, ("id", "durationSeconds", "ambientK", "ambientRH", "doorDryAirKgS", "refrigerationAvailable"))
        name = identifier(item["id"])
        if name in names or type(item["refrigerationAvailable"]) is not bool:
            raise ValueError("Use unique phase IDs and boolean refrigeration availability")
        names.add(name)
        ambient = scalar(item["ambientK"], 235, 350)
        rh = scalar(item["ambientRH"], 0, 1)
        phase = {"id": name, "seconds": scalar(item["durationSeconds"], .01, 604800),
                 "ambient": ambient, "door": scalar(item["doorDryAirKgS"], 0, 100),
                 "available": item["refrigerationAvailable"],
                 "enthalpy": humid("H", "P", pressure, "T", ambient, "R", rh)}
        phases.append(phase)
    if math.fsum(phase["seconds"] for phase in phases) > 604800:
        raise ValueError("Limit the cold-storage schedule to one week")
    return phases


def phase_bounds_ms(phases):
    ends = [0]
    for phase in phases:
        span = Decimal(str(phase["seconds"])) * 1000
        if span != span.to_integral_value():
            raise ValueError("Transport and receiving phase durations must use whole milliseconds")
        ends.append(ends[-1] + int(span))
    return ends


def expand_road_weather(boundaries, weather, origin, start, pressure, humid):
    record(weather, ("startAt", "sampleClock", "roads"))
    if weather["startAt"] != origin or not isinstance(origin, str) or not isinstance(weather["roads"], dict):
        raise ValueError("Road weather must share the transport UTC scenario origin")
    clock = record(weather["sampleClock"], ("firstOffsetMs", "stepMs", "count"))
    first, step, count = (clock[key] for key in ("firstOffsetMs", "stepMs", "count"))
    if (any(type(value) is not int for value in (first, step, count)) or
            not 0 <= first <= 604800000 or not 1 <= step <= 86400000 or not 2 <= count <= 256):
        raise ValueError("Invalid road weather sample clock")
    output, cache, cursor = [], {}, 0
    for boundary, thermal in boundaries:
        if not thermal:
            output.append((boundary, thermal))
            cursor = boundary
            continue
        road = thermal["roadId"]
        rows = weather["roads"].get(road)
        if (not isinstance(rows, list) or len(rows) != count or start + cursor < first or
                start + boundary > first + (count - 1) * step):
            raise ValueError("Weather samples must cover the complete moving and stopped route")
        while cursor < boundary:
            index = (start + cursor - first) // step
            key = (road, index)
            if key not in cache:
                row = rows[index]
                if not isinstance(row, list) or len(row) != 3:
                    raise ValueError("Invalid road weather boundary vector")
                ambient, rh, solar = (scalar(row[0], 235, 350), scalar(row[1], 0, 1), scalar(row[2], 0, 1e6))
                cache[key] = {"ambient": ambient, "enthalpy": humid("H", "P", pressure, "T", ambient, "R", rh),
                              "solar": solar}
            end = min(boundary, first + (index + 1) * step - start)
            output.append((end, {**thermal, **cache[key]}))
            cursor = end
    return output


def route_phases(phases, route, pressure, humid, job):
    start = job.get("scenarioStartMs")
    record(route, ("storeId", "vehicleId", "facilityId", "scenarioDepartureMs", "scenarioArrivalMs",
                   "stationaryTravelMs", "departureOffsetMs", "roads", "segments"))
    departure = route["departureOffsetMs"]
    if type(start) is not int or route["storeId"] != job["storeId"] or type(departure) is not int or departure < 0:
        raise ValueError("Route study requires a compatible container and scenario clock")
    ends = phase_bounds_ms(phases)
    segments = route["segments"]
    if not isinstance(segments, list) or not 1 <= len(segments) <= 2400:
        raise ValueError("Route study requires a bounded observed thermal schedule")
    roads = route["roads"]
    if not isinstance(roads, list) or not 1 <= len(roads) <= 256:
        raise ValueError("Route study requires thermal conditions by road")
    climate = []
    for road in roads:
        record(road, ("roadId", "ambientK", "ambientRH", "solarAbsorbedW"), ("speedExchangeWKPerMps",))
        ambient = scalar(road["ambientK"], 235, 350)
        rh = scalar(road["ambientRH"], 0, 1)
        climate.append({"ambient": ambient, "enthalpy": humid("H", "P", pressure, "T", ambient, "R", rh),
                        "solar": scalar(road["solarAbsorbedW"], 0, 1e6), "roadId": identifier(road["roadId"])})
    cursor, phase_index, output = 0, 0, []
    boundaries = [(departure, {})] if departure else []
    previous = departure
    for item in segments:
        if not isinstance(item, list) or len(item) != 3:
            raise ValueError("Route segments require an end time, road index and exchange coefficient")
        end, road, exchange = item
        if type(end) is not int or not previous < end <= ends[-1]:
            raise ValueError("Road exposure intervals must fit the transport schedule")
        if type(road) is not int or not 0 <= road < len(climate):
            raise ValueError("Route segment requires a known road")
        boundaries.append((end, {**climate[road], "additionalExchange": scalar(exchange, 0, 900000)}))
        previous = end
    if (route["scenarioDepartureMs"] != start + departure or route["scenarioArrivalMs"] != start + previous or
            type(route["stationaryTravelMs"]) is not int or not 0 <= route["stationaryTravelMs"] <= previous - departure):
        raise ValueError("Transport exposure timestamps must match the native trip")
    if "routeWeather" in job:
        boundaries = expand_road_weather(boundaries, job["routeWeather"], job.get("scenarioOriginAt"),
                                         start, pressure, humid)
    for boundary, thermal in boundaries:
        while cursor < boundary:
            end = min(boundary, ends[phase_index + 1])
            output.append({**phases[phase_index], **thermal, "seconds": (end - cursor) / 1000})
            cursor = end
            if cursor == ends[phase_index + 1]:
                phase_index += 1
    return output


def receiving_phases(phases, cargo, receiving):
    if receiving is None:
        if any(item["loadAt"] for item in cargo.values()):
            raise ValueError("Delayed cargo entries require receiving events")
        return phases
    record(receiving, ("doorDryAirKgS", "doorWindows", "cargo"))
    door = scalar(receiving["doorDryAirKgS"], 0, 100)
    windows = receiving["doorWindows"]
    if not isinstance(windows, list) or len(windows) > 512:
        raise ValueError("Provide a bounded list of open door intervals")
    ends = phase_bounds_ms(phases)
    horizon = ends[-1]
    changes = set(ends)
    last = -1
    for window in windows:
        if (not isinstance(window, list) or len(window) != 2 or any(type(tick) is not int for tick in window)
                or not max(0, last) <= window[0] < window[1] <= horizon):
            raise ValueError("Door windows must be ordered and inside the cold-storage clock")
        changes.update(window)
        last = window[1]
    for item in cargo.values():
        load = round(item["loadAt"] * 1000)
        if load >= horizon:
            raise ValueError("Cargo must enter before the cold-storage window ends")
        changes.add(load)
    ordered = sorted(changes)
    split = []
    phase_index = door_index = 0
    for start, end in zip(ordered, ordered[1:]):
        while start >= ends[phase_index + 1]:
            phase_index += 1
        while door_index < len(windows) and start >= windows[door_index][1]:
            door_index += 1
        previous = phases[phase_index]
        opened = door_index < len(windows) and windows[door_index][0] <= start < windows[door_index][1]
        split.append({**previous, "seconds": (end - start) / 1000, "start": start / 1000,
                      "door": max(previous["door"], door) if opened else previous["door"]})
    return split


def clock_layout(spec, duration):
    record(spec, ("startAt", "stepSeconds"))
    start, step = spec["startAt"], spec["stepSeconds"]
    if not isinstance(start, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", start):
        raise ValueError("Cold-storage electrical startAt must be UTC with whole seconds")
    datetime.fromisoformat(start)
    if type(step) is not int or not 1 <= step <= 3600:
        raise ValueError("Electrical interval must be a whole number of seconds in [1, 3600]")
    horizon = round(duration)
    if not math.isclose(duration, horizon, abs_tol=1e-7, rel_tol=0) or horizon % step:
        raise ValueError("Cold-storage duration must align with the electrical interval")
    count = horizon // step
    if not 1 <= count <= 256:
        raise ValueError("Provide 1 to 256 cold-storage electrical intervals")
    return start, step, horizon, count


def clock_phases(phases, step):
    split = []
    time = 0.
    for phase in phases:
        start = phase.get("start", time)
        time = start + phase["seconds"]
        boundary = round(time / step) * step
        if math.isclose(time, boundary, abs_tol=1e-9, rel_tol=0):
            time = boundary
        while start < time:
            slot = int(start // step)
            end = min(time, (slot + 1) * step)
            split.append({**phase, "start": start, "seconds": end - start, "slot": slot})
            start = end
    return split


def thermal_steps(begin, duration, count, cutoff):
    nominal = duration / count
    start = begin
    for index in range(count):
        end = begin + (index + 1) * nominal
        if start < cutoff < end:
            yield start, cutoff, nominal
            start = cutoff
        yield start, end, nominal
        start = end


def simulate(job, humid):
    room = record(job["room"], ("initialK", "thermalCapacityJK", "heatLeakWK", "relativeHumidity", "pressurePa"))
    control = record(job["refrigeration"], ("cutInK", "cutOutK", "coolingCapacityW", "cop", "standbyW"))
    pressure = scalar(room["pressurePa"], 70000, 120000)
    room_k = initial_room = scalar(room["initialK"], 235, 325)
    capacity = scalar(room["thermalCapacityJK"], 100, 1e12)
    leak = scalar(room["heatLeakWK"], 0, 1e7)
    rh = scalar(room["relativeHumidity"], 0, 1)
    out = scalar(control["cutOutK"], 235, 320)
    cut_in = scalar(control["cutInK"], out + .001, 325)
    limit = scalar(control["coolingCapacityW"], 1, 1e8)
    cop = scalar(control["cop"], .1, 30)
    standby = scalar(control["standbyW"], 0, 1e7)
    nominal = scalar(job["maxStepSeconds"], .01, 900)
    initial_cargo = job["cargo"]
    receiving = job.get("receiving")
    if not isinstance(initial_cargo, list) or any(isinstance(item, dict) and "loadAtMs" in item for item in initial_cargo):
        raise ValueError("Initial cargo must be a list of lots present at time zero")
    if "receiving" in job:
        record(receiving, ("doorDryAirKgS", "doorWindows", "cargo"))
        if not isinstance(receiving["cargo"], list) or any(not isinstance(item, dict) or "loadAtMs" not in item
                                                         for item in receiving["cargo"]):
            raise ValueError("Receiving cargo requires a load timestamp for every lot")
        cargo = read_cargo([*initial_cargo, *receiving["cargo"]])
    else:
        cargo = read_cargo(initial_cargo)
    phases = phases_from(job["phases"], humid, pressure)
    route = job.get("routeExposure")
    if "routeExposure" in job:
        phases = route_phases(phases, route, pressure, humid, job)
    elif "routeWeather" in job:
        raise ValueError("Road weather requires native route exposure")
    phases = receiving_phases(phases, cargo, receiving)
    cutoff = math.inf
    if "batterySupply" in job:
        if "gridSupply" in job or job.get("exportBatteryLoad"):
            raise ValueError("Battery cutoff replay requires a single supply and cannot export a baseline load")
        battery = record(job["batterySupply"], ("cutoffSeconds", "deliveredWh"))
        cutoff = scalar(battery["cutoffSeconds"], 0, math.fsum(phase["seconds"] for phase in phases) + 1e-7)
        delivered_wh = scalar(battery["deliveredWh"], 0, 1e12)
    budget = None
    input_cap = math.inf
    if "electricalClock" in job:
        _, step, _, slot_count = clock_layout(job["electricalClock"], math.fsum(phase["seconds"] for phase in phases))
        phases = clock_phases(phases, step)
    if "gridSupply" in job:
        if "electricalClock" not in job:
            raise ValueError("Cold-storage grid replay requires the original electrical clock")
        model = record(job["gridSupply"], ("intervalWh",), ("maxInputW",))
        if not isinstance(model["intervalWh"], list) or len(model["intervalWh"]) != slot_count:
            raise ValueError("Grid supply must have one energy budget per electrical interval")
        budget = [scalar(value, 0, 1e9) * 3600 for value in model["intervalWh"]]
        remaining = budget.copy()
        if "maxInputW" in model:
            input_cap = scalar(model["maxInputW"], 0, 1e9)
    conductance = max(.001, leak + max(phase.get("additionalExchange", 0.) for phase in phases) +
                      math.fsum(item["transfer"] for item in cargo.values()) +
                      1500 * max(phase["door"] for phase in phases))
    dt_limit = min(nominal, .15 * capacity / conductance,
                   min((.15 * item["capacity"] / item["transfer"] for item in cargo.values()), default=nominal))
    counts = [math.ceil(phase["seconds"] / dt_limit) for phase in phases]
    if sum(counts) > 24000:
        raise ValueError("Cold-storage schedule requires more than 24000 integration steps")
    time = door_j = wall_j = solar_j = cooling_j = electrical_j = 0.
    active = initial_room >= cut_in
    room_low = room_high = initial_room
    limited_steps = 0
    with Path("cold-storage-state.csv").open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("elapsedSeconds", "dtSeconds", "phase", "roomK", "doorHeatW", "wallHeatW",
                         "coolingW", "electricW", *(f"cargoK:{name}" for name in cargo),
                         *(("roadId", "solarHeatW", "ambientK") if route else ())))
        writer.writerow((0, 0, "", room_k, 0, 0, 0, 0,
                         *(item["temperatureK"] if item["loadAt"] == 0 else None for item in cargo.values()),
                         *(("", 0, None) if route else ())))
        for phase, count in zip(phases, counts, strict=True):
            begin = phase.get("start", time)
            present = [item for item in cargo.values() if item["loadAt"] <= begin]
            for start, end, nominal_dt in thermal_steps(begin, phase["seconds"], count, cutoff):
                dt = end - start
                available = phase["available"] and start < cutoff
                wall = (leak + phase.get("additionalExchange", 0.)) * (phase["ambient"] - room_k)
                solar = phase.get("solar", 0.)
                door = 0.
                if phase["door"]:
                    room_enthalpy = humid("H", "P", pressure, "T", room_k, "R", rh)
                    door = phase["door"] * (phase["enthalpy"] - room_enthalpy)
                exchanges = [item["transfer"] * (item["temperatureK"] - room_k) for item in present]
                heat = wall + solar + door + math.fsum(exchanges)
                if not available or room_k <= out + 1e-9:
                    active = False
                elif room_k >= cut_in:
                    active = True
                cooling = min(limit, max(0., heat + (room_k - out) * capacity / nominal_dt)) if active else 0.
                idle = standby if available else 0.
                requested = cooling / cop + idle
                if budget is not None:
                    slot = phase["slot"]
                    permitted = min(input_cap, remaining[slot] / dt)
                    idle = min(idle, permitted)
                    cooling = min(cooling, (permitted - idle) * cop)
                electric = cooling / cop + idle
                if budget is not None:
                    remaining[slot] = max(0., remaining[slot] - electric * dt)
                    limited_steps += electric + 1e-7 < requested
                room_k += (heat - cooling) * dt / capacity
                room_low, room_high = min(room_low, room_k), max(room_high, room_k)
                for item, exchange in zip(present, exchanges, strict=True):
                    previous = item["temperatureK"]
                    updated = previous - exchange * dt / item["capacity"]
                    item["temperatureK"] = updated
                    item["peakK"] = max(item["peakK"], updated)
                    item["secondsAbove"] += above_seconds(previous, updated, item["threshold"], dt)
                if not 235 <= room_k <= 350:
                    raise ValueError("Room temperature left the supported cold-storage model range")
                door_j += door * dt
                wall_j += wall * dt
                solar_j += solar * dt
                cooling_j += cooling * dt
                electrical_j += electric * dt
                time = end
                writer.writerow((time, dt, phase["id"], room_k, door, wall, cooling, electric,
                                 *(item["temperatureK"] if item["loadAt"] <= begin else None for item in cargo.values()),
                                 *((phase.get("roadId", ""), solar, phase["ambient"]) if route else ())))
    storage_j = capacity * (room_k - initial_room) + math.fsum(
        item["capacity"] * (item["temperatureK"] - item["initialK"]) for item in cargo.values())
    residual = wall_j + solar_j + door_j - cooling_j - storage_j
    if not math.isfinite(residual) or abs(residual) > max(1e-4, (abs(wall_j)+solar_j+abs(door_j)+cooling_j) * 1e-9):
        raise ValueError("Cold-storage energy balance did not close")
    supply = {}
    if budget is not None:
        used = math.fsum(allocated - left for allocated, left in zip(budget, remaining, strict=True))
        if not math.isclose(used, electrical_j, rel_tol=1e-9, abs_tol=1e-6):
            raise ValueError("Cold-storage grid replay did not close its electrical budget")
        supply["gridReplay"] = {"budgetWh": math.fsum(budget) / 3600, "usedWh": used / 3600,
                                "unusedWh": math.fsum(remaining) / 3600, "limitedSteps": limited_steps}
    if "batterySupply" in job:
        used_wh = electrical_j / 3600
        if not math.isclose(used_wh, delivered_wh, rel_tol=1e-7, abs_tol=1e-6):
            raise ValueError("Cold-storage replay draw did not match battery-delivered energy")
        supply["batteryReplay"] = {"cutoffSeconds": cutoff, "deliveredWh": delivered_wh, "usedWh": used_wh}
    if route:
        supply["route"] = {key: value for key, value in route.items() if key not in ("roads", "segments")}
        supply["solarHeatKWh"] = solar_j / 3600000
    if "routeWeather" in job:
        weather = job["routeWeather"]
        supply["roadWeather"] = {"scenarioOriginAt": weather["startAt"], "sampleClock": weather["sampleClock"]}
    return {"durationSeconds": time, "roomFinalK": room_k, "roomMinimumK": room_low, "roomMaximumK": room_high, **supply,
            "doorHeatKWh": door_j / 3600000, "wallHeatKWh": wall_j / 3600000,
            "usefulCoolingKWh": cooling_j / 3600000, "electricKWh": electrical_j / 3600000,
            "storedEnergyChangeKWh": storage_j / 3600000, "energyResidualJ": residual, "intervalCount": sum(counts),
            "cargo": [{"id": name, "loadedAtSeconds": item["loadAt"], "massKg": item["massKg"],
                       "cpJKgK": item["cpJKgK"], "initialK": item["initialK"],
                       "finalK": item["temperatureK"], "peakK": item["peakK"],
                       "reportAboveK": item["threshold"], "secondsAbove": item["secondsAbove"]}
                      for name, item in cargo.items()]}


def electrical_profile(store, spec, summary):
    start, step, horizon, count = clock_layout(spec, summary["durationSeconds"])
    energies, peaks = [0.] * count, [0.] * count
    previous = 0.
    with Path("cold-storage-state.csv").open(newline="", encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            watts, end = float(row["electricW"]), float(row["elapsedSeconds"])
            # The last integration timestamp can differ from the declared horizon by roundoff.
            end = min(end, horizon)
            boundary = round(end / step) * step
            if math.isclose(end, boundary, abs_tol=1e-9, rel_tol=0):
                end = boundary
            if not math.isclose(end - previous, float(row["dtSeconds"]), abs_tol=1e-7, rel_tol=0):
                raise ValueError("Cold-storage electrical samples do not follow their integration intervals")
            while previous < end:
                index = min(count - 1, int(previous // step))
                right = min(end, (index + 1) * step)
                energies[index] += watts * (right - previous)
                peaks[index] = max(peaks[index], watts)
                previous = right
    energy = math.fsum(energies) / 3600
    if (not math.isclose(previous, horizon, abs_tol=1e-7, rel_tol=0) or
            not math.isclose(summary["electricKWh"] * 1000, energy, abs_tol=1e-7, rel_tol=1e-9)):
        raise ValueError("Cold-storage electric interval energy does not close with the thermal run")
    intervals = [[index * step, step, value / step] for index, value in enumerate(energies)]
    load = {"schema": "panai.electrical-load.v1", "sourceKind": "cold-storage", "sourceId": store,
            "startAt": start, "horizonSeconds": horizon, "energyWh": energy, "intervals": intervals}
    Path("cold-storage-electrical-load.json").write_text(json.dumps(load, allow_nan=False), encoding="utf-8")
    with Path("cold-storage-power-profile.csv").open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("startSeconds", "durationSeconds", "meanW", "peakW"))
        writer.writerows((*interval, peak) for interval, peak in zip(intervals, peaks, strict=True))
    return {"startAt": start, "stepSeconds": step, "intervalCount": count, "demandWh": energy,
            "peakW": max(peaks), "dispatchPeakMeanW": max(row[2] for row in intervals)}


def run_job(backend, device, request):
    from CoolProp.CoolProp import HAPropsSI

    job = json.loads(request.read_bytes(), object_pairs_hook=unique_object)
    record(job, ("schemaVersion", "storeId", "room", "refrigeration", "cargo", "phases", "maxStepSeconds"),
           ("receiving", "electricalClock", "gridSupply", "scenarioStartMs", "exportBatteryLoad", "batterySupply",
            "routeExposure", "routeWeather", "scenarioOriginAt"))
    if type(job["schemaVersion"]) is not int or job["schemaVersion"] != 1:
        raise ValueError("Expected cold-storage schema version 1")
    if type(job.get("exportBatteryLoad", False)) is not bool or (job.get("exportBatteryLoad") and "gridSupply" in job):
        raise ValueError("Battery load export requires an unrestricted refrigeration baseline")
    origin = job.get("scenarioOriginAt")
    if "scenarioOriginAt" in job:
        if (not isinstance(origin, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", origin) or
                "scenarioStartMs" not in job):
            raise ValueError("Cold-chain UTC origin requires an explicit scenario start")
        datetime.fromisoformat(origin)
    summary = {"schema": "panai.cold-storage-result.v1", "storeId": identifier(job["storeId"]), **simulate(job, HAPropsSI)}
    if "scenarioStartMs" in job:
        start = job["scenarioStartMs"]
        duration = (Decimal(summary["route"]["scenarioArrivalMs"] - start) if "route" in summary else
                    sum(Decimal(str(phase["durationSeconds"])) for phase in job["phases"]) * 1000)
        if type(start) is not int or not 0 <= start <= 31536000000 or duration != duration.to_integral_value():
            raise ValueError("Cold-chain scenario clock requires integer millisecond start and duration")
        summary.update(scenarioStartMs=start, scenarioEndMs=start + int(duration))
    if origin is not None:
        summary["scenarioOriginAt"] = origin
    files = [request.name, "cold-storage-state.csv", "cold-storage-summary.json"]
    if "electricalClock" in job:
        summary["electricalProfile"] = electrical_profile(summary["storeId"], job["electricalClock"], summary)
        files.extend(("cold-storage-electrical-load.json", "cold-storage-power-profile.csv"))
    if job.get("exportBatteryLoad"):
        filename = "cold-storage-battery-load.json"
        Path(filename).write_text(json.dumps(battery_load(summary), allow_nan=False), encoding="utf-8")
        files.append(filename)
    Path("cold-storage-summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False), encoding="utf-8")
    return {**summary, "files": files}


def battery_load(summary):
    blocks = []
    with Path("cold-storage-state.csv").open(newline="", encoding="utf-8") as stream:
        rows = csv.DictReader(stream)
        next(rows)
        for row in rows:
            end, watts = float(row["elapsedSeconds"]), float(row["electricW"])
            if blocks and blocks[-1][1] == watts:
                blocks[-1][0] = end
            else:
                blocks.append([end, watts])
    start = 0.
    periods = []
    for end, watts in blocks:
        periods.append({"durationSeconds": end - start, "powerW": watts})
        start = end
    if not 1 <= len(periods) <= 128 or any(row["durationSeconds"] < .1 for row in periods):
        raise ValueError("Battery export requires at most 128 power periods of at least 0.1 seconds")
    energy = math.fsum(row["durationSeconds"] * row["powerW"] for row in periods) / 3600
    if not math.isclose(energy, summary["electricKWh"] * 1000, rel_tol=1e-9, abs_tol=1e-7):
        raise ValueError("Battery load energy does not match the cold-storage result")
    return {"schema": "panai.cold-battery-load.v1", "storeId": summary["storeId"], "durationSeconds": start,
            "energyWh": energy, "periods": periods}
