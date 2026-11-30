"""Run civil flight from trim and qualify native ground contacts against a modeled runway."""

from bisect import bisect_right
import csv
from datetime import datetime
import json
import math
from pathlib import Path
import re
import runpy


validation = runpy.run_path(str(Path(__file__).with_name("physical_ai_world.py")))
record, scalar, unique_object = (validation[name] for name in ("record", "scalar", "unique_object"))
MODELS = {"c172p"}
STEPS_PER_SECOND = 50
METRES_PER_FOOT = 0.3048
MPS_PER_KNOT = 1852 / 3600
KG_PER_POUND = 0.45359237
WIND_AXES = ("north", "east", "down")
WIND_PROPERTIES = tuple(f"atmosphere/wind-{axis}-fps" for axis in WIND_AXES)
STATE = {
    "latitudeDeg": ("position/lat-geod-deg", 1),
    "longitudeDeg": ("position/long-gc-deg", 1),
    "altitudeM": ("position/h-sl-ft", METRES_PER_FOOT),
    "calibratedAirspeedMps": ("velocities/vc-kts", MPS_PER_KNOT),
    "trueAirspeedMps": ("velocities/vtrue-fps", METRES_PER_FOOT),
    "groundNorthMps": ("velocities/v-north-fps", METRES_PER_FOOT),
    "groundEastMps": ("velocities/v-east-fps", METRES_PER_FOOT),
    "groundDownMps": ("velocities/v-down-fps", METRES_PER_FOOT),
    "rollDeg": ("attitude/phi-deg", 1),
    "pitchDeg": ("attitude/theta-deg", 1),
    "headingDeg": ("attitude/psi-deg", 1),
    "angleOfAttackDeg": ("aero/alpha-deg", 1),
    "sideslipDeg": ("aero/beta-deg", 1),
    "fuelKg": ("propulsion/total-fuel-lbs", KG_PER_POUND),
    **{f"wind{axis.title()}Mps": (prop, METRES_PER_FOOT) for axis, prop in zip(WIND_AXES, WIND_PROPERTIES)},
}


def wind_profile(rows, duration):
    if not isinstance(rows, list) or not 1 <= len(rows) <= 256:
        raise ValueError("Provide 1 to 256 wind samples")
    times = []
    vectors = []
    keys = ("northMps", "eastMps", "downMps")
    for entry in rows:
        record(entry, ("atSeconds", *keys))
        time = scalar(entry["atSeconds"], 0, duration)
        if times and time <= times[-1]:
            raise ValueError("Wind times must strictly increase")
        times.append(time)
        vectors.append(tuple(scalar(entry[key], -50, 50) for key in keys))
    if times[0] != 0 or any(vectors[0]):
        raise ValueError("The wind profile must start from calm trim at time zero")
    return times, vectors


def apply_wind(model, time, times, vectors):
    right = bisect_right(times, time)
    vector = vectors[right - 1]
    if right < len(times):
        fraction = (time - times[right - 1]) / (times[right] - times[right - 1])
        vector = tuple(left + fraction * (end - left) for left, end in zip(vector, vectors[right]))
    for prop, value in zip(WIND_PROPERTIES, vector):
        model[prop] = value / METRES_PER_FOOT


def earth_fixed(latitude, longitude, height):
    lat, lon = map(math.radians, (latitude, longitude))
    eccentricity_squared = 6.6943799901413165e-3
    normal = 6378137 / math.sqrt(1 - eccentricity_squared * math.sin(lat)**2)
    return ((normal + height) * math.cos(lat) * math.cos(lon),
            (normal + height) * math.cos(lat) * math.sin(lon),
            (normal * (1 - eccentricity_squared) + height) * math.sin(lat))


class Runway:
    def __init__(self, spec):
        record(spec, ("airportId", "thresholdLatitudeDeg", "thresholdLongitudeDeg", "headingDeg", "elevationM",
                      "lengthM", "widthM"), ("maxTrackErrorDeg",))
        airport = spec["airportId"]
        if not isinstance(airport, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", airport):
            raise ValueError("Runway must identify a modeled airport asset")
        self.airport = airport
        lat = scalar(spec["thresholdLatitudeDeg"], -89, 89)
        lon = scalar(spec["thresholdLongitudeDeg"], -180, 180)
        self.heading = scalar(spec["headingDeg"], 0, 360) % 360
        self.elevation = scalar(spec["elevationM"], -500, 3400)
        self.length = scalar(spec["lengthM"], 100, 10000)
        self.width = scalar(spec["widthM"], 5, 200)
        self.track_error = scalar(spec.get("maxTrackErrorDeg", 20), .1, 45)
        self.origin = earth_fixed(lat, lon, self.elevation)
        lat, lon = map(math.radians, (lat, lon))
        self.east = (-math.sin(lon), math.cos(lon), 0.)
        self.north = (-math.sin(lat) * math.cos(lon), -math.sin(lat) * math.sin(lon), math.cos(lat))

    def contact(self, state):
        point = earth_fixed(state["latitudeDeg"], state["longitudeDeg"], state["altitudeM"])
        offset = [coordinate - origin for coordinate, origin in zip(point, self.origin, strict=True)]
        east = math.fsum(a * b for a, b in zip(offset, self.east, strict=True))
        north = math.fsum(a * b for a, b in zip(offset, self.north, strict=True))
        heading = math.radians(self.heading)
        along = east * math.sin(heading) + north * math.cos(heading)
        across = east * math.cos(heading) - north * math.sin(heading)
        ground_speed = math.hypot(state["groundEastMps"], state["groundNorthMps"])
        track = math.degrees(math.atan2(state["groundEastMps"], state["groundNorthMps"])) % 360
        error = abs((track - self.heading + 180) % 360 - 180)
        inside = 0 <= along <= self.length and abs(across) <= self.width / 2
        return {"alongM": along, "acrossM": across, "groundTrackDeg": track,
                "trackErrorDeg": error, "groundSpeedMps": ground_speed, "insideRunway": inside,
                "aligned": ground_speed > .1 and error <= self.track_error}


def initialize(jsbsim, name, initial, runway=None):
    record(initial, ("latitudeDeg", "longitudeDeg", "altitudeM", "calibratedAirspeedMps", "headingDeg"),
           ("flightPathDeg",) if runway else ())
    conditions = {
        "ic/lat-geod-deg": scalar(initial["latitudeDeg"], -89, 89),
        "ic/long-gc-deg": scalar(initial["longitudeDeg"], -180, 180),
        "ic/h-sl-ft": scalar(initial["altitudeM"], 100, 3500) / METRES_PER_FOOT,
        "ic/vc-kts": scalar(initial["calibratedAirspeedMps"], 27, 70) / MPS_PER_KNOT,
        "ic/psi-true-deg": scalar(initial["headingDeg"], 0, 360) % 360,
        "ic/gamma-deg": 0,
    }
    if runway:
        if "flightPathDeg" not in initial or conditions["ic/h-sl-ft"] * METRES_PER_FOOT < runway.elevation + 20:
            raise ValueError("Runway approach needs a prescribed descending trim and clearance above terrain")
        conditions["ic/gamma-deg"] = scalar(initial["flightPathDeg"], -8, -.1)
        conditions["ic/terrain-elevation-ft"] = runway.elevation / METRES_PER_FOOT
    model = jsbsim.FGFDMExec(None)
    model.set_debug_level(0)
    if not model.load_model(name):
        raise ValueError(f"The JSBSim runtime is missing its bundled {name} aircraft")
    model.set_dt(1 / STEPS_PER_SECOND)
    for prop, value in conditions.items():
        model[prop] = value
    if not model.run_ic():
        raise ValueError("JSBSim initial conditions failed")
    model["propulsion/set-running"] = -1
    try:
        model.do_trim(1)
    except jsbsim.TrimFailureError as error:
        raise ValueError("JSBSim could not trim at this altitude and calibrated airspeed") from error
    return model


def read_state(model, step):
    values = {key: model[prop] * factor for key, (prop, factor) in STATE.items()}
    if not all(math.isfinite(value) for value in values.values()):
        raise ValueError("The flight dynamics produced a nonfinite state")
    values["longitudeDeg"] = (values["longitudeDeg"] + 180) % 360 - 180
    values["headingDeg"] %= 360
    return {"timeSeconds": step / STEPS_PER_SECOND, **values}


def integrate(model, duration, sample_rate, times, vectors):
    steps = duration * STEPS_PER_SECOND
    stride = STEPS_PER_SECOND // sample_rate
    initial = read_state(model, 0)
    state = initial
    status = "duration-ended"
    samples = 1
    with Path("flight-track.csv").open("x", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=tuple(initial))
        writer.writeheader()
        writer.writerow(initial)
        for step in range(1, steps + 1):
            apply_wind(model, (step - .5) / STEPS_PER_SECOND, times, vectors)
            if not model.run():
                raise ValueError("JSBSim stopped before completing the integration step")
            grounded = model["gear/wow"] > 0
            if step % stride == 0 or step == steps or grounded:
                state = read_state(model, step)
                writer.writerow(state)
                samples += 1
            if grounded:
                status = "ground-contact"
                break
    return initial, state, status, samples


def run_job(backend, device, request):
    import jsbsim

    job = json.loads(request.read_bytes(), object_pairs_hook=unique_object)
    record(job, ("schemaVersion", "aircraftId", "aircraftModel", "startAt", "durationSeconds", "sampleHz",
                 "initial", "wind"), ("runway",))
    name, asset, start = (job[key] for key in ("aircraftModel", "aircraftId", "startAt"))
    duration, sample_rate = job["durationSeconds"], job["sampleHz"]
    if type(job["schemaVersion"]) is not int or job["schemaVersion"] != 1:
        raise ValueError("Expected flight scenario schema version 1")
    if not isinstance(name, str) or name not in MODELS:
        raise ValueError("Choose an available bundled civil aircraft model")
    if not isinstance(asset, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", asset):
        raise ValueError("A flight requires a stable aircraft ID")
    if not isinstance(start, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", start):
        raise ValueError("Start time must be a whole UTC second")
    datetime.fromisoformat(start)
    if (type(duration) is not int or not 1 <= duration <= 900 or type(sample_rate) is not int or
            sample_rate not in {1, 2, 5, 10}):
        raise ValueError("Use an integer duration from 1 to 900 seconds and a sample rate of 1, 2, 5 or 10 Hz")
    times, vectors = wind_profile(job["wind"], duration)
    runway = Runway(job["runway"]) if "runway" in job else None
    model = initialize(jsbsim, name, job["initial"], runway)
    initial, final, status, samples = integrate(model, duration, sample_rate, times, vectors)
    state = {"schema": "panai.flight-state.v1", "aircraftId": asset, "aircraftModel": name,
             "referenceFrame": "WGS84", "altitudeDatum": "jsbsim-sea-level", "startAt": start,
             "stepSeconds": 1 / STEPS_PER_SECOND, "status": status, "sampleCount": samples,
             "initial": initial, "final": final, "fuelUsedKg": initial["fuelKg"] - final["fuelKg"]}
    with Path("flight-state.json").open("x", encoding="utf-8") as stream:
        json.dump(state, stream, allow_nan=False)
    files = [request.name, "flight-track.csv", "flight-state.json"]
    if runway:
        contact = runway.contact(final) if status == "ground-contact" else None
        confirmed = contact is not None and contact["insideRunway"] and contact["aligned"]
        arrival = {"schema": "panai.flight-airport-arrival.v1", "aircraftId": asset, "airportId": runway.airport,
                   "startAt": start, "horizonMs": duration * 1000,
                   "arrivalMs": round(final["timeSeconds"] * 1000) if confirmed else None,
                   "status": "runway-contact" if confirmed else ("contact-rejected" if contact else "no-contact"),
                   "contact": contact}
        filename = "flight-airport-arrival.json"
        Path(filename).write_text(json.dumps(arrival, allow_nan=False, separators=(",", ":")), encoding="utf-8")
        files.append(filename)
        state["airportArrival"] = arrival
    return {**state, "files": files}
