"""WGS84 passage estimates with bounded propulsion and time-dependent sea states."""
from bisect import bisect_right
import csv
from datetime import datetime
import json
import math
from pathlib import Path
import re
import runpy

validation = runpy.run_path(str(Path(__file__).with_name("physical_ai_sumo.py")))
record, scalar, integer, unique_object = (
    validation[name] for name in ("record", "scalar", "integer", "unique_object")
)


def interpolate(value, inputs, outputs):
    i = bisect_right(inputs, value)
    if i == len(inputs):
        return outputs[-1]
    a, b = inputs[i-1], inputs[i]
    return outputs[i-1] + (value-a)*(outputs[i]-outputs[i-1])/(b-a)


def propulsion(spec):
    record(spec, ("maximumShaftPowerKW", "auxiliaryPowerKW", "shaftPowerCurve"))
    curve = spec["shaftPowerCurve"]
    if not isinstance(curve, list) or not 2 <= len(curve) <= 64:
        raise ValueError("Provide 2 to 64 speed–power curve points")
    points = []
    for row in curve:
        record(row, ("speedMps", "shaftPowerKW"))
        points.append((scalar(row["speedMps"], 0, 40), scalar(row["shaftPowerKW"], 0, 200000)))
    if points[0] != (0., 0.) or any(x >= u or y >= v for (x,y),(u,v) in zip(points, points[1:])):
        raise ValueError("A vessel curve must start at zero and increase in speed and power")
    return (*zip(*points), scalar(spec["maximumShaftPowerKW"], .1, 200000),
            scalar(spec["auxiliaryPowerKW"], 0, 20000))


def sea_periods(items, base_current, horizon):
    if not isinstance(items, list) or not 1 <= len(items) <= 256:
        raise ValueError("Provide 1 to 256 contiguous sea-state periods")
    starts, periods = [], []
    for item in items:
        record(item, ("startSeconds", "significantWaveHeightM", "peakPeriodSeconds", "waveFromDeg"),
               ("currentEastMps", "currentNorthMps"))
        stamp = scalar(item["startSeconds"], 0, horizon)
        if stamp >= horizon or (not starts and stamp != 0) or (starts and stamp <= starts[-1]):
            raise ValueError("Sea-state periods must start at zero and increase within the voyage horizon")
        starts.append(stamp)
        current = (scalar(item.get("currentEastMps", base_current[0]), -20, 20),
                   scalar(item.get("currentNorthMps", base_current[1]), -20, 20))
        periods.append((current, scalar(item["significantWaveHeightM"], 0, 25),
                        scalar(item["peakPeriodSeconds"], .1, 60), scalar(item["waveFromDeg"], 0, 360) % 360))
    return starts, periods


def axis(values, lower, upper, label):
    if not isinstance(values, list) or not 2 <= len(values) <= 24:
        raise ValueError(f"Wave response requires 2 to 24 {label} coordinates")
    result = [scalar(value, lower, upper) for value in values]
    if any(a >= b for a, b in zip(result, result[1:])):
        raise ValueError(f"Wave response {label} coordinates must be strictly increasing")
    return result


class WaveResponse:
    def __init__(self, config, maximum_speed):
        record(config, ("speedMps", "periodSeconds", "relativeWaveFromDeg",
                        "addedResistanceKNPerM2", "propulsiveEfficiency"))
        self.speeds = axis(config["speedMps"], 0, 40, "speed")
        self.periods = axis(config["periodSeconds"], .1, 60, "period")
        self.angles = axis(config["relativeWaveFromDeg"], 0, 180, "direction")
        if (self.speeds[0] != 0 or self.speeds[-1] < maximum_speed or self.angles[0] != 0 or self.angles[-1] != 180):
            raise ValueError("Wave response must cover ship speeds and angles from head to following seas")
        values = config["addedResistanceKNPerM2"]
        size = len(self.speeds) * len(self.periods) * len(self.angles)
        if not isinstance(values, list) or len(values) != size:
            raise ValueError("Wave resistance table must cover the speed, period and direction grid")
        self.values = [scalar(value, 0, 1e6) for value in values]
        self.efficiency = scalar(config["propulsiveEfficiency"], .01, 1)

    @staticmethod
    def weights(values, query):
        upper = min(len(values) - 1, bisect_right(values, query))
        lower = upper - 1
        ratio = (query - values[lower]) / (values[upper] - values[lower])
        return ((lower, 1 - ratio), (upper, ratio))

    def shaft_power(self, speed, period, heading, wave_from, height):
        angle = abs((wave_from - heading + 180) % 360 - 180)
        angular = self.weights(self.angles, angle)
        periods = self.weights(self.periods, period)
        speeds = self.weights(self.speeds, speed)
        nperiods, nangles = len(self.periods), len(self.angles)
        coefficient = math.fsum(self.values[(s * nperiods + p) * nangles + a] * sw * pw * aw
                                for s, sw in speeds for p, pw in periods for a, aw in angular)
        return coefficient * height**2 * speed / self.efficiency


def route(spec, geodesic, step, horizon):
    points = spec["waypoints"]
    conditions = spec["legs"]
    if (not isinstance(points, list) or not 2 <= len(points) <= 129 or
            not isinstance(conditions, list) or len(conditions) != len(points)-1):
        raise ValueError("Provide connected WGS84 waypoints and conditions for each leg")
    coords = []
    for point in points:
        record(point, ("latitudeDeg", "longitudeDeg"))
        coords.append((scalar(point["latitudeDeg"], -90, 90), scalar(point["longitudeDeg"], -180, 180)))
    rows = []
    frames = 0
    for index, (a,b,condition) in enumerate(zip(coords, coords[1:], conditions), 1):
        record(condition, ("throughWaterTargetMps", "currentEastMps", "currentNorthMps", "resistanceMultiplier"),
               ("seaState",))
        line = geodesic.InverseLine(*a, *b)
        length = line.s13
        if not math.isfinite(length) or length < 1:
            raise ValueError("Voyage legs must be at least one metre")
        slices = math.ceil(length / step)
        frames += slices
        currents = (scalar(condition["currentEastMps"], -20, 20), scalar(condition["currentNorthMps"], -20, 20))
        climate = sea_periods(condition["seaState"], currents, horizon) if "seaState" in condition else ([0], [(currents, 0., 0., 0.)])
        rows.append((index, line, slices, scalar(condition["throughWaterTargetMps"], .01, 40),
                     climate, scalar(condition["resistanceMultiplier"], .1, 10)))
    return coords[0], rows, frames


def steering(azimuth, speed, current):
    theta = math.radians(azimuth)
    east, north = current
    along = east * math.sin(theta) + north * math.cos(theta)
    across = east * math.cos(theta) - north * math.sin(theta)
    if abs(across) > speed:
        return None, None, "cross-current-outside-speed-envelope"
    through_along = math.sqrt(max(0., speed*speed-across*across))
    ground_speed = through_along+along
    if ground_speed <= 1e-9:
        return None, None, "adverse-current-no-progress"
    return ground_speed, (azimuth+math.degrees(math.atan2(-across, through_along))) % 360, None


def sea_operating_point(course, requested, current, height, period, wave_from, resistance, propulsion_data, response):
    speeds, powers, maximum, _ = propulsion_data
    speed_limit = interpolate(maximum / resistance, powers, speeds)
    top = min(speed_limit, requested)

    def trial(speed):
        ground, heading, reason = steering(course, speed, current)
        calm = interpolate(speed, speeds, powers) * resistance
        wave = response.shaft_power(speed, period, heading, wave_from, height) if height and not reason else 0.
        return speed, ground, heading, calm, wave, reason

    best = trial(top)
    if not height or best[-1] or best[3] + best[4] <= maximum:
        return best
    theta = math.radians(course)
    east, north = current
    across = east * math.cos(theta) - north * math.sin(theta)
    along = east * math.sin(theta) + north * math.cos(theta)
    minimum = min(top, math.hypot(across, max(0., 1e-9 - along)) + 1e-8)
    high = top
    for index in range(1, 49):
        speed = top - (top - minimum) * index / 48
        candidate = trial(speed)
        if not candidate[-1] and candidate[3] + candidate[4] <= maximum:
            low, best = speed, candidate
            break
        high = speed
    else:
        return top, None, None, 0., 0., "shaft-power-unavailable-in-sea-state"
    for _ in range(22):
        speed = (low + high) / 2
        candidate = trial(speed)
        if not candidate[-1] and candidate[3] + candidate[4] <= maximum:
            low, best = speed, candidate
        else:
            high = speed
    return best


def simulate_voyage(name, data, start, legs, horizon, writer, state_columns, frame_budget):
    speeds, powers, maximum, auxiliary = propulsion(data["propulsion"])
    propulsion_data = speeds, powers, maximum, auxiliary
    response = WaveResponse(data["waveResponse"], speeds[-1]) if "waveResponse" in data else None
    for _, _, _, _, (_, climates), _ in legs:
        for _, height, period, _ in climates:
            if height and (response is None or not response.periods[0] <= period <= response.periods[-1]):
                raise ValueError("Positive waves require a vessel response table that covers the forecast wave period")
    clock = departure = scalar(data["departSeconds"], 0, horizon)
    if departure >= horizon:
        raise ValueError("Vessel departure must precede the scenario end")
    position = start
    distance = shaft_energy = auxiliary_energy = wave_energy = 0.
    status = "arrived"
    for index, line, slices, requested, climate, resistance in legs:
        starts, periods = climate
        width = line.s13 / slices
        for part in range(slices):
            at, remaining = part * width, width
            course = line.Position(at + .5 * width)["azi2"] % 360
            while remaining > 0:
                series_index = bisect_right(starts, clock) - 1
                current, height, period, wave_from = periods[series_index]
                boundary = starts[series_index + 1] if series_index + 1 < len(starts) else horizon
                speed, ground, heading, calm, wave, reason = sea_operating_point(
                    course, requested, current, height, period, wave_from, resistance, propulsion_data, response)
                if reason:
                    status = reason
                    break
                planned = remaining / ground
                elapsed = min(planned, boundary - clock)
                if elapsed <= 0:
                    status = "outside-horizon"
                    break
                travelled = remaining if elapsed == planned else min(remaining, ground * elapsed)
                end = line.Position(at + travelled)
                position = end["lat2"], end["lon2"]
                frame_budget[0] -= 1
                if frame_budget[0] < 0:
                    raise ValueError("Voyage exceeds 50000 integrated route and sea-state intervals")
                extra = (height, period if period else "", wave_from if period else "", *current, wave) if state_columns else ()
                writer.writerow((name, index, clock, elapsed, travelled, *position, course, heading,
                                 speed, ground, calm + wave, auxiliary, *extra))
                clock = boundary if elapsed == boundary - clock else clock + elapsed
                remaining -= travelled
                at += travelled
                distance += travelled
                shaft_energy += (calm + wave) * elapsed / 3600
                wave_energy += wave * elapsed / 3600
                auxiliary_energy += auxiliary * elapsed / 3600
                if clock >= horizon and remaining > 0:
                    status = "outside-horizon"
                    break
            if status != "arrived":
                break
        if status != "arrived":
            break
    return {"voyageId": name, "assetId": data["assetId"], "facilityId": data["facilityId"],
            "departureSeconds": departure, "arrivalSeconds": clock if status=="arrived" else None,
            "arrivalMs": math.ceil(clock*1000) if status=="arrived" else None, "status": status,
            "distanceM": distance, "shaftEnergyKWh": shaft_energy, "auxiliaryEnergyKWh": auxiliary_energy,
            **({"waveAddedShaftEnergyKWh": wave_energy} if state_columns else {}),
            "lastPosition": {"latitudeDeg": position[0], "longitudeDeg": position[1]}}


def run_job(_backend, _device, request):
    from geographiclib.geodesic import Geodesic

    config = record(json.loads(request.read_bytes(), object_pairs_hook=unique_object),
                    ("schemaVersion", "startAt", "horizonSeconds", "integrationStepM", "voyages"), ("propulsion",))
    integer(config["schemaVersion"], 1, 1)
    stamp = config["startAt"]
    if not isinstance(stamp, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", stamp):
        raise ValueError("Voyage requires a UTC scenario start")
    datetime.fromisoformat(stamp)
    horizon = integer(config["horizonSeconds"], 1, 31536000)
    step = scalar(config["integrationStepM"], 100, 25000)
    voyages = config["voyages"]
    if not isinstance(voyages, dict) or not 1 <= len(voyages) <= 16:
        raise ValueError("Specify 1 to 16 named vessel voyages")
    seen = set()
    tracks, arrivals = [], []
    frames = 0
    frame_budget = [50000]
    state_columns = any(isinstance(voyage, dict) and isinstance(voyage.get("legs"), list) and
                        any(isinstance(leg, dict) and "seaState" in leg for leg in voyage["legs"])
                        for voyage in voyages.values())
    with Path("marine-track.csv").open("x", encoding="utf-8", newline="") as trace:
        writer = csv.writer(trace)
        extra = ("significantWaveHeightM", "peakPeriodSeconds", "waveFromDeg", "currentEastMps",
                 "currentNorthMps", "waveAddedShaftKW") if state_columns else ()
        writer.writerow(("voyageId","leg","startSeconds","intervalSeconds","distanceM","latitudeDeg","longitudeDeg",
                         "courseDeg","headingDeg","throughWaterMps","groundMps","shaftPowerKW","auxiliaryPowerKW", *extra))
        for name, data in voyages.items():
            record(data, ("assetId", "facilityId", "cargoMassGrams", "departSeconds", "waypoints", "legs"),
                   ("propulsion", "waveResponse", "draftM"))
            asset, port = data["assetId"], data["facilityId"]
            if (not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,47}", name) or
                    any(not isinstance(value,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value)
                        for value in (asset, port)) or asset in seen):
                raise ValueError("Use distinct vessel asset IDs and stable destination facility IDs")
            seen.add(asset)
            cargo = integer(data["cargoMassGrams"], 1, 10**12)
            start, legs, samples = route(data, Geodesic.WGS84, step, horizon)
            frames += samples
            if frames > 50000:
                raise ValueError("The voyage integration exceeds 50000 spatial intervals")
            vessel = {**data, "propulsion":data.get("propulsion",config.get("propulsion"))}
            outcome = simulate_voyage(name, vessel, start, legs, horizon, writer, state_columns, frame_budget)
            tracks.append(outcome)
            draft = {"draftM": scalar(data["draftM"], .1, 40)} if "draftM" in data else {}
            arrivals.append({"voyageId": name, "facilityId": port, "massGrams": cargo, "arrivalMs": outcome["arrivalMs"], **draft})
    with Path("marine-arrivals.json").open("x", encoding="utf-8") as stream:
        json.dump({"schema":"panai.marine-arrivals.v1","startAt":stamp,"horizonMs":horizon*1000,"cargo":arrivals},
                  stream, separators=(",",":"), allow_nan=False)
    return {"referenceFrame":"WGS84", "voyages":tracks, "arrivedVoyages":sum(row["arrivalMs"] is not None for row in arrivals),
            "plannedCargoMassGrams":sum(row["massGrams"] for row in arrivals),
            "arrivedCargoMassGrams":sum(row["massGrams"] for row in arrivals if row["arrivalMs"] is not None),
            "files":[request.name,"marine-track.csv","marine-arrivals.json"]}
