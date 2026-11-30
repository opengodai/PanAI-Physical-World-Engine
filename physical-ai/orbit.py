"""Propagate supplied Earth orbit elements and project civilian ground visibility."""

import csv
from datetime import datetime
import hashlib
from importlib.metadata import version
import json
import math
import os
from pathlib import Path
import re
import runpy


validation = runpy.run_path(str(Path(__file__).with_name("physical_ai_world.py")))
record, scalar, unique_object = (validation[name] for name in ("record", "scalar", "unique_object"))
DAY_SECONDS = 86400
MAX_EPOCH_OFFSET = 7 * DAY_SECONDS
EARTH_SHADOW_RADIUS_KM = 6378.137
SUN_RADIUS_KM = 695700.
AU_KM = 149597870.7
SOLAR_FLUX_ONE_AU_W_M2 = 1361.
OMM_NUMBERS = {
    "NORAD_CAT_ID": (1, 999999999),
    "EPHEMERIS_TYPE": (0, 0),
    "ELEMENT_SET_NO": (0, 99999),
    "REV_AT_EPOCH": (0, 999999),
    "MEAN_MOTION": (.01, 20),
    "ECCENTRICITY": (0, .9999999),
    "INCLINATION": (0, 180),
    "RA_OF_ASC_NODE": (0, 360),
    "ARG_OF_PERICENTER": (0, 360),
    "MEAN_ANOMALY": (0, 360),
    "BSTAR": (-10, 10),
    "MEAN_MOTION_DOT": (-10, 10),
    "MEAN_MOTION_DDOT": (-10, 10),
}


def integer(value, lower, upper):
    if type(value) is not int or not lower <= value <= upper:
        raise ValueError(f"Expected an integer in [{lower}, {upper}]")
    return value


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", value):
        raise ValueError("Expected a stable satellite or station ID")
    return value


def validate_tle(tle):
    from sgp4.earth_gravity import wgs72
    from sgp4.io import twoline2rv, verify_checksum

    if not isinstance(tle, list) or len(tle) != 2:
        raise ValueError("Provide both TLE lines")
    for index, line in enumerate(tle, 1):
        if (not isinstance(line, str) or not re.fullmatch(r"[ -~]{68}[0-9]", line) or
                not line.startswith(f"{index} ")):
            raise ValueError("TLE lines must be 69 ASCII characters with line number and checksum")
    if tle[0][2:7] != tle[1][2:7]:
        raise ValueError("TLE catalog identifiers must match")
    verify_checksum(*tle)
    twoline2rv(*tle, wgs72)


def normalize_omm(fields):
    if not isinstance(fields, dict):
        raise ValueError("Provide an OMM field object")
    for key, expected in {"CENTER_NAME": "EARTH", "REF_FRAME": "TEME", "TIME_SYSTEM": "UTC",
                          "MEAN_ELEMENT_THEORY": "SGP4"}.items():
        if fields.get(key, expected) != expected:
            raise ValueError(f"OMM {key} must be {expected}")
    epoch, designator, classification = (fields.get(key) for key in ("EPOCH", "OBJECT_ID", "CLASSIFICATION_TYPE"))
    if not isinstance(epoch, str) or not re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?Z?", epoch):
        raise ValueError("OMM EPOCH requires an ISO UTC timestamp with at most six fractional digits")
    if not isinstance(designator, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{3}[A-Z]{1,3}", designator):
        raise ValueError("OMM OBJECT_ID requires the international designator")
    if not isinstance(classification, str) or not re.fullmatch(r"[A-Z]", classification):
        raise ValueError("OMM CLASSIFICATION_TYPE requires a single uppercase letter")
    normalized = {"EPOCH": datetime.fromisoformat(epoch).replace(tzinfo=None).isoformat(timespec="microseconds"),
                  "OBJECT_ID": designator, "CLASSIFICATION_TYPE": classification}
    for key, (lower, upper) in OMM_NUMBERS.items():
        value = fields.get(key)
        if type(value) not in (str, int, float):
            raise ValueError(f"OMM {key} requires numeric data")
        try:
            value = float(value)
        except ValueError as error:
            raise ValueError(f"OMM {key} requires numeric data") from error
        if not lower <= value <= upper or (key in INTEGER_FIELDS and not value.is_integer()):
            raise ValueError(f"OMM {key} is outside its supported range")
        normalized[key] = int(value) if key in INTEGER_FIELDS else value
    return normalized


INTEGER_FIELDS = {"NORAD_CAT_ID", "EPHEMERIS_TYPE", "ELEMENT_SET_NO", "REV_AT_EPOCH"}


def load_satellite(elements, timescale):
    from sgp4 import omm
    from sgp4.api import Satrec
    from sgp4.conveniences import sat_epoch_datetime
    from skyfield.api import EarthSatellite

    if isinstance(elements, dict) and elements.keys() == {"tle"}:
        tle = elements["tle"]
        validate_tle(tle)
        sat = EarthSatellite(*tle, ts=timescale)
        source = "TLE"
    elif isinstance(elements, dict) and elements.keys() == {"omm"}:
        native = Satrec()
        omm.initialize(native, normalize_omm(elements["omm"]))
        sat = EarthSatellite.from_satrec(native, timescale)
        source = "OMM"
    else:
        raise ValueError("Provide exactly one TLE pair or OMM field object")
    return sat, sat_epoch_datetime(sat.model), source


def ground_stations(rows, geoid):
    if not isinstance(rows, list) or len(rows) > 8:
        raise ValueError("Provide up to eight ground stations")
    stations = {}
    for row in rows:
        record(row, ("id", "latitudeDeg", "longitudeDeg", "heightM", "minElevationDeg"))
        name = identifier(row["id"])
        if name in stations:
            raise ValueError("Ground station IDs must be distinct")
        point = geoid.latlon(scalar(row["latitudeDeg"], -90, 90), scalar(row["longitudeDeg"], -180, 180),
                             elevation_m=scalar(row["heightM"], -500, 9000))
        stations[name] = (point, scalar(row["minElevationDeg"], 0, 90))
    return stations


def visibility_windows(offsets, elevation, minimum):
    def crossing(index):
        weight = (minimum - elevation[index - 1]) / (elevation[index] - elevation[index - 1])
        return float(offsets[index - 1] + weight * (offsets[index] - offsets[index - 1]))

    windows = []
    start = float(offsets[0]) if elevation[0] >= minimum else None
    peak = float(elevation[0]) if start is not None else None
    starts_at_boundary = start is not None
    for index in range(1, len(offsets)):
        angle = float(elevation[index])
        if angle >= minimum:
            if start is None:
                start, peak = crossing(index), angle
                starts_at_boundary = False
            else:
                peak = max(peak, angle)
        elif start is not None:
            windows.append({"startOffsetSeconds": start, "endOffsetSeconds": crossing(index),
                            "peakSampleElevationDeg": peak, "startsAtBoundary": starts_at_boundary,
                            "endsAtBoundary": False})
            start = None
    if start is not None:
        windows.append({"startOffsetSeconds": start, "endOffsetSeconds": float(offsets[-1]),
                        "peakSampleElevationDeg": peak, "startsAtBoundary": starts_at_boundary,
                        "endsAtBoundary": True})
    return windows


def ground_track(longitude, latitude):
    segments = []
    current = [[float(longitude[0]), float(latitude[0])]]
    for lon, lat in zip(longitude[1:], latitude[1:]):
        endpoint = [float(lon), float(lat)]
        previous_lon, previous_lat = current[-1]
        delta = endpoint[0] - previous_lon
        if abs(delta) > 180:
            boundary = math.copysign(180, previous_lon)
            unwrapped = endpoint[0] + 2 * boundary
            fraction = (boundary - previous_lon) / (unwrapped - previous_lon) if unwrapped != previous_lon else 0
            cut_latitude = previous_lat + fraction * (endpoint[1] - previous_lat)
            cut = [boundary, cut_latitude]
            if cut != current[-1]:
                current.append(cut)
            if len(current) >= 2:
                segments.append(current)
            current = [[-boundary, cut_latitude]]
            if endpoint == current[-1]:
                continue
        current.append(endpoint)
    if len(current) >= 2:
        segments.append(current)
    return segments


def write_json(name, data):
    with Path(name).open("x", encoding="utf-8") as stream:
        json.dump(data, stream, allow_nan=False, separators=(",", ":"))


def visible_disk_fraction(earth_radius, sun_radius, separation):
    if separation >= earth_radius + sun_radius:
        return 1.
    if separation <= abs(earth_radius - sun_radius):
        return max(0., 1. - (min(earth_radius, sun_radius) / sun_radius) ** 2)
    e, s, d = earth_radius, sun_radius, separation
    e_angle = math.acos(max(-1., min(1., (d*d + e*e - s*s) / (2*d*e))))
    s_angle = math.acos(max(-1., min(1., (d*d + s*s - e*e) / (2*d*s))))
    triangle = math.sqrt(max(0., (-d+e+s) * (d+e-s) * (d-e+s) * (d+e+s))) / 2
    coverage = e*e*e_angle + s*s*s_angle - triangle
    return max(0., min(1., 1. - coverage / (math.pi * s*s)))


def shadow_windows(offsets, margin):
    windows = []
    inside = margin[0] < 0.
    opened = float(offsets[0]) if inside else None
    for left, right, y0, y1 in zip(offsets[:-1], offsets[1:], margin[:-1], margin[1:], strict=True):
        now = y1 < 0.
        if now != inside:
            crossing = float(left - y0 * (right - left) / (y1 - y0))
            if now:
                opened = crossing
            else:
                windows.append({"startOffsetSeconds": opened, "stopOffsetSeconds": crossing})
                opened = None
        inside = now
    if opened is not None:
        windows.append({"startOffsetSeconds": opened, "stopOffsetSeconds": float(offsets[-1])})
    return windows


def solar_illumination(config, asset, satellite, epoch, timescale, start, duration, orbit_step, np):
    from skyfield.api import load_file

    record(config, ("ephemerisSha256",), ("stepSeconds", "array"))
    step = integer(config.get("stepSeconds", min(orbit_step, 10)), 1, min(duration, 60))
    if math.ceil(duration / step) + 1 > 20001:
        raise ValueError("Solar illumination is limited to 20001 time samples")
    expected = config["ephemerisSha256"]
    if not isinstance(expected, str) or not re.fullmatch(r"[a-f0-9]{64}", expected):
        raise ValueError("Solar illumination requires the SHA-256 of a trusted local JPL SPK")
    path = Path(os.environ.get("PANAI_ORBIT_EPHEMERIS", ""))
    if not path.is_absolute() or not path.is_file() or not 0 < path.stat().st_size <= 512 * 1024 * 1024:
        raise ValueError("Set PANAI_ORBIT_EPHEMERIS to the absolute path of the bounded local JPL SPK file")
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
            raise ValueError("Local JPL ephemeris SHA-256 does not match the selected orbit case")
    offsets = np.asarray([*range(start, start + duration, step), start + duration], dtype=float)
    times = timescale.from_datetime(epoch) + offsets / DAY_SECONDS
    position = satellite.at(times)
    if any(position.message):
        raise ValueError("SGP4 rejected a solar illumination sample")
    ephemeris = load_file(str(path))
    try:
        sun_relative_earth = (ephemeris["sun"] - ephemeris["earth"]).at(times).position.km.T
    finally:
        ephemeris.close()
    to_earth = -position.position.km.T
    to_sun = sun_relative_earth + to_earth
    earth_distance, sun_distance = np.linalg.norm(to_earth, axis=1), np.linalg.norm(to_sun, axis=1)
    if (not np.isfinite(earth_distance).all() or not np.isfinite(sun_distance).all() or
            np.any(earth_distance <= EARTH_SHADOW_RADIUS_KM) or np.any(sun_distance <= SUN_RADIUS_KM) or
            np.any(earth_distance >= sun_distance)):
        raise ValueError("Solar illumination requires a finite Earth orbit outside the modeled Earth")
    earth_radius = np.arcsin(EARTH_SHADOW_RADIUS_KM / earth_distance)
    sun_radius = np.arcsin(SUN_RADIUS_KM / sun_distance)
    separation = np.arctan2(np.linalg.norm(np.cross(to_earth, to_sun), axis=1),
                            np.einsum("ij,ij->i", to_earth, to_sun))
    fraction = np.asarray([visible_disk_fraction(e, s, d)
                           for e, s, d in zip(earth_radius, sun_radius, separation, strict=True)])
    incident = SOLAR_FLUX_ONE_AU_W_M2 * (AU_KM / sun_distance) ** 2 * fraction
    shaded = shadow_windows(offsets, separation - earth_radius - sun_radius)
    umbra = shadow_windows(offsets, separation - earth_radius + sun_radius)
    report = {"schema": "panai.orbit-illumination.v1", "satelliteId": asset, "ephemerisSha256": expected,
              "shadowModel": "spherical-earth-apparent-disks", "crossingMethod": "linear-between-angular-samples",
              "stepSeconds": step, "sampleCount": len(offsets), "occultationWindows": shaded, "umbraWindows": umbra,
              "occultationSeconds": math.fsum(w["stopOffsetSeconds"] - w["startOffsetSeconds"] for w in shaded),
              "umbraSeconds": math.fsum(w["stopOffsetSeconds"] - w["startOffsetSeconds"] for w in umbra)}
    utc = times.utc_iso(places=6)
    report.update(startAt=utc[0], endAt=utc[-1], peakIncidentWPerM2=float(incident.max()))
    write_json("orbit-irradiance.json", {
        "schema": "panai.orbit-irradiance.v1", "satelliteId": asset, "ephemerisSha256": expected,
        "startAt": utc[0], "endAt": utc[-1],
        "fluenceWhPerM2": math.fsum((incident[:-1] + incident[1:]) * np.diff(offsets) / 7200),
        "samples": [[int(offset), float(flux)] for offset, flux in zip(offsets, incident, strict=True)]})
    columns = ["utc", "epochOffsetSeconds", "visibleSunFraction", "incidentWPerM2"]
    data = [utc, offsets.astype(int), fraction, incident]
    if "array" in config:
        array = record(config["array"], ("areaM2", "efficiency"))
        power = incident * scalar(array["areaM2"], .0001, 1e5) * scalar(array["efficiency"], .001, 1.)
        columns.append("availablePowerW")
        data.append(power)
        report["array"] = {"orientation": "ideal-sun-normal", "areaM2": array["areaM2"], "efficiency": array["efficiency"],
                           "peakPowerW": float(power.max()),
                           "availableWh": math.fsum((power[:-1] + power[1:]) * np.diff(offsets) / 7200)}
        write_json("orbit-array-power.json", {
            "schema": "panai.orbit-array-power.v1", "satelliteId": asset, "ephemerisSha256": expected,
            "startAt": utc[0], "endAt": utc[-1], "availableWh": report["array"]["availableWh"],
            "samples": [[int(offset), float(watts)] for offset, watts in zip(offsets, power, strict=True)]})
    with Path("orbit-illumination.csv").open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(columns)
        writer.writerows(zip(*data, strict=True))
    write_json("orbit-illumination.json", report)
    return report


def run_job(backend, device, request):
    import numpy as np
    from skyfield.api import load, wgs84
    from skyfield.sgp4lib import TEME

    job = json.loads(request.read_bytes(), object_pairs_hook=unique_object)
    record(job, ("schemaVersion", "satelliteId", "elements", "startOffsetSeconds", "durationSeconds", "stepSeconds"),
           ("stations", "solarIllumination"))
    integer(job["schemaVersion"], 1, 1)
    asset = identifier(job["satelliteId"])
    start = integer(job["startOffsetSeconds"], -MAX_EPOCH_OFFSET, MAX_EPOCH_OFFSET)
    duration = integer(job["durationSeconds"], 1, DAY_SECONDS)
    step = integer(job["stepSeconds"], 1, min(duration, 300))
    if start + duration > MAX_EPOCH_OFFSET or math.ceil(duration / step) + 1 > 20001:
        raise ValueError("Orbit is limited to seven days from the element epoch and 20001 samples")
    offsets = np.array([*range(start, start + duration, step), start + duration], dtype=float)
    stations = ground_stations(job.get("stations", []), wgs84)
    timescale = load.timescale(builtin=True)
    satellite, epoch, element_format = load_satellite(job["elements"], timescale)
    times = timescale.from_datetime(epoch) + offsets / DAY_SECONDS
    position = satellite.at(times)
    if any(position.message):
        index = next(index for index, message in enumerate(position.message) if message)
        raise ValueError(f"SGP4 rejected offset {offsets[index]:g} seconds: {position.message[index]}")
    inertial_position, inertial_velocity = position.frame_xyz_and_velocity(TEME)
    geographic = wgs84.geographic_position_of(position)
    latitude, longitude, height = geographic.latitude.degrees, geographic.longitude.degrees, geographic.elevation.m
    values = np.column_stack((1000 * inertial_position.km.T, 1000 * inertial_velocity.km_per_s.T,
                              latitude, longitude, height))
    if not np.isfinite(values).all():
        raise ValueError("Orbit propagation produced a nonfinite state")
    utc_labels = times.utc_iso(places=6)
    with Path("orbit-track.csv").open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("utc", "epochOffsetSeconds", "temeXM", "temeYM", "temeZM", "temeVxMps", "temeVyMps", "temeVzMps",
                         "latitudeDeg", "longitudeDeg", "ellipsoidHeightM"))
        writer.writerows((utc, int(offset), *state) for utc, offset, state in zip(utc_labels, offsets, values))
    write_json("orbit-ground-track.geojson", {"type": "Feature", "properties": {"satelliteId": asset},
               "geometry": {"type": "MultiLineString", "coordinates": ground_track(longitude, latitude)}})
    epoch_utc = epoch.isoformat(timespec="microseconds").replace("+00:00", "Z")
    summary = {"satelliteId": asset, "catalogNumber": satellite.model.satnum, "elementFormat": element_format,
               "elementEpoch": epoch_utc, "propagationGravityModel": "WGS72", "vectorFrame": "TEME",
               "groundFrame": "WGS84", "earthOrientation": "skyfield-builtin-approximate", "skyfieldVersion": version("skyfield"),
               "startAt": utc_labels[0], "endAt": utc_labels[-1], "stepSeconds": step, "sampleCount": len(offsets),
               "minimumEllipsoidHeightM": float(np.min(height)), "maximumEllipsoidHeightM": float(np.max(height))}
    station_results = []
    for name, (point, cutoff) in stations.items():
        elevation, _, _ = (position - point.at(times)).altaz()
        if not np.isfinite(elevation.degrees).all():
            raise ValueError(f"Orbit visibility produced a nonfinite elevation for {name}")
        station_results.append({"stationId": name, "minElevationDeg": cutoff,
                                "windows": visibility_windows(offsets, elevation.degrees, cutoff)})
    write_json("orbit-visibility.json", {"schema": "panai.orbit-visibility.v1", **summary,
               "crossingMethod": "linear-between-elevation-samples", "stations": station_results})
    files = [request.name, "orbit-track.csv", "orbit-ground-track.geojson", "orbit-visibility.json"]
    if "solarIllumination" in job:
        summary["illumination"] = solar_illumination(job["solarIllumination"], asset, satellite, epoch, timescale,
                                                     start, duration, step, np)
        files.extend(("orbit-illumination.csv", "orbit-illumination.json", "orbit-irradiance.json"))
        if "array" in summary["illumination"]:
            files.append("orbit-array-power.json")
    return {**summary, "stationCount": len(stations), "windowCount": sum(len(row["windows"]) for row in station_results),
            "files": files}
