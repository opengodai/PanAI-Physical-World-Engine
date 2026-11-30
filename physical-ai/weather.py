"""Gridded weather sampling and daily FAO-56 field forcing."""
import csv
from datetime import date, datetime, timedelta
import json
import math
from pathlib import Path
import re
import runpy

validation = runpy.run_path(str(Path(__file__).with_name("physical_ai_tank_loop.py")))
record, scalar, integer, unique_object = (
    validation[key] for key in ("record", "scalar", "integer", "unique_object")
)


def saturation(celsius):
    return .6108 * math.exp(17.27 * celsius / (celsius + 237.3))


def vapour_pressure(data, low, high):
    if not isinstance(data, dict):
        raise ValueError("Expected humidity data")
    if data.keys() == {"dewPointC"}:
        actual = saturation(scalar(data["dewPointC"], -80, high))
    elif data.keys() == {"minPercent", "maxPercent"}:
        rh_min = scalar(data["minPercent"], 0, 100)
        rh_max = scalar(data["maxPercent"], rh_min, 100)
        actual = (saturation(low) * rh_max + saturation(high) * rh_min) / 200
    else:
        record(data, ("vapourPressureKPa",))
        actual = scalar(data["vapourPressureKPa"], 0, 25)
    ceiling = (saturation(low) + saturation(high)) / 2
    if actual > ceiling:
        raise ValueError("Actual vapour pressure exceeds the daily saturation pressure")
    return actual, ceiling-actual


def solar_geometry(day, latitude):
    annual = 2 * math.pi * day.timetuple().tm_yday / 365
    distance = 1 + .033 * math.cos(annual)
    declination = .409 * math.sin(annual - 1.39)
    argument = -math.tan(latitude) * math.tan(declination)
    sunset = math.acos(min(1., max(-1., argument)))
    incoming = 24 * 60 / math.pi * .0820 * distance * (
        sunset * math.sin(latitude) * math.sin(declination) +
        math.cos(latitude) * math.cos(declination) * math.sin(sunset))
    return max(0., incoming), 24 * sunset / math.pi


def radiation(data, day, latitude, elevation, low, high, vapour):
    extraterrestrial, light = solar_geometry(day, latitude)
    if not isinstance(data, dict):
        raise ValueError("Expected a net, shortwave or sunshine radiation input")
    if data.keys() == {"netMjM2"}:
        return scalar(data["netMjM2"], -30, 60), extraterrestrial, light, "net"
    clear = (.75 + .00002 * elevation) * extraterrestrial
    if clear < 1e-6:
        raise ValueError("Use measured net radiation when daylight is too low to estimate longwave radiation")
    if data.keys() == {"shortwaveMjM2"}:
        short = scalar(data["shortwaveMjM2"], 0, 65)
        method = "shortwave"
    else:
        record(data, ("sunshineHours",))
        hours = scalar(data["sunshineHours"], 0, light)
        short = (.25 + .5 * hours / light) * extraterrestrial
        method = "sunshine"
    cloud = max(0., 1.35 * min(short / clear, 1.) - .35)
    long = 4.903e-9 * ((low + 273.16)**4 + (high + 273.16)**4) / 2
    long *= max(0., .34 - .14 * math.sqrt(vapour)) * cloud
    return .77 * short - long, extraterrestrial, light, method


def validate_period(period):
    record(period, ("days", "minC", "maxC", "rainMm", "humidity", "windMps", "radiation"), ("soilHeatFluxMjM2",))
    low = scalar(period["minC"], -60, 65)
    high = scalar(period["maxC"], low, 65)
    rain = scalar(period["rainMm"], 0, 1000)
    vapour, deficit = vapour_pressure(period["humidity"], low, high)
    wind = scalar(period["windMps"], 0, 75)
    flux = scalar(period.get("soilHeatFluxMjM2", 0), -30, 30)
    return low, high, rain, vapour, deficit, wind, flux


def weather_grid(request):
    import numpy as np
    from scipy.interpolate import RegularGridInterpolator

    job = record(json.loads(request.read_bytes(), object_pairs_hook=unique_object),
                 ("schemaVersion", "frameId", "source", "startAt", "grid", "sampleClock", "sites"))
    integer(job["schemaVersion"], 1, 1)
    frame = job["frameId"]
    provenance = job["source"]
    start = job["startAt"]
    if (not isinstance(frame, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", frame) or
            not isinstance(provenance, str) or not 1 <= len(provenance.strip()) <= 256):
        raise ValueError("Grid weather requires a projected frame ID and source reference")
    if not isinstance(start, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", start):
        raise ValueError("Grid weather requires a whole-second UTC origin")
    grid = record(job["grid"], ("offsetMs", "yM", "xM", "values"), ("wind",))

    def axis(name, read):
        values = grid[name]
        if not isinstance(values, list) or not 2 <= len(values) <= 64:
            raise ValueError("Weather grid axes require 2 to 64 coordinates")
        parsed = [read(value) for value in values]
        if any(left >= right for left, right in zip(parsed, parsed[1:])):
            raise ValueError("Weather grid axes must be strictly increasing")
        return parsed

    coordinates = (axis("offsetMs", lambda t: integer(t, 0, 604800000)),
                   axis("yM", lambda p: scalar(p, -1e8, 1e8)), axis("xM", lambda p: scalar(p, -1e8, 1e8)))
    shape = tuple(map(len, coordinates))
    values = grid["values"]
    if not isinstance(values, list) or not len(values) == math.prod(shape) <= 4096:
        raise ValueError("Provide one weather vector per grid cell in time, y, x order")
    vectors = []
    for row in values:
        if not isinstance(row, list) or len(row) != 3:
            raise ValueError("Grid cells require air temperature K, RH fraction and shortwave W/m²")
        vectors.append([scalar(row[0], 235, 350), scalar(row[1], 0, 1), scalar(row[2], 0, 2000)])
    wind_height = None
    if "wind" in grid:
        wind = record(grid["wind"], ("heightM", "values"))
        wind_height = scalar(wind["heightM"], .5, 500)
        rows = wind["values"]
        if not isinstance(rows, list) or len(rows) != len(vectors):
            raise ValueError("Provide one wind vector per weather grid cell")
        for vector, row in zip(vectors, rows, strict=True):
            if not isinstance(row, list) or len(row) != 3:
                raise ValueError("Wind grid cells require east and north speed and air pressure")
            vector.extend((scalar(row[0], -100, 100), scalar(row[1], -100, 100), scalar(row[2], 40000, 115000)))
    field = np.asarray(vectors)
    lower, upper = field.min(axis=0), field.max(axis=0)
    interpolate = RegularGridInterpolator(coordinates, field.reshape(*shape, field.shape[1]), bounds_error=True)
    clock = record(job["sampleClock"], ("firstOffsetMs", "stepMs", "count"))
    first = integer(clock["firstOffsetMs"], 0, 604800000)
    step = integer(clock["stepMs"], 1, 86400000)
    count = integer(clock["count"], 2, 256)
    offsets = [first + index * step for index in range(count)]
    if offsets[0] < coordinates[0][0] or offsets[-1] > coordinates[0][-1]:
        raise ValueError("Requested observation window is outside the weather grid")
    datetime.fromisoformat(start) + timedelta(milliseconds=offsets[-1])
    sites = job["sites"]
    if not isinstance(sites, list) or not 1 <= len(sites) <= 64 or len(sites) * count > 2048:
        raise ValueError("Weather sampling supports up to 2048 site and time pairs")
    outputs = {}
    for site in sites:
        record(site, ("id", "xM", "yM"))
        name = site["id"]
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", name) or name in outputs:
            raise ValueError("Weather sites need distinct stable identifiers")
        x = scalar(site["xM"], coordinates[2][0], coordinates[2][-1])
        y = scalar(site["yM"], coordinates[1][0], coordinates[1][-1])
        samples = np.clip(interpolate([(time, y, x) for time in offsets]), lower, upper)
        outputs[name] = {"xM": x, "yM": y, "samples": samples[:, :3].tolist()}
        if wind_height is not None:
            outputs[name]["windSamples"] = samples[:, 3:].tolist()
    result = {"schema": "panai.site-weather.v1", "frameId": frame, "source": provenance,
              "startAt": start, "sampleClock": clock, "sites": outputs}
    if wind_height is not None:
        result["windHeightM"] = wind_height
    filename = "site-weather.json"
    Path(filename).write_text(json.dumps(result, allow_nan=False, separators=(",", ":")), encoding="utf-8")
    return {"frameId": frame, "source": provenance, "sites": len(outputs), "sampleCount": count,
            "files": [request.name, filename]}


def run_job(_backend, _device, request):
    if _backend == "weather-grid":
        return weather_grid(request)
    job = record(json.loads(request.read_bytes(), object_pairs_hook=unique_object),
                 ("schemaVersion", "fieldId", "site", "firstDate", "periods", "source"), ("dayBoundary",))
    integer(job["schemaVersion"], 1, 1)
    field = job["fieldId"]
    first = job["firstDate"]
    if not isinstance(field, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", field):
        raise ValueError("Expected a stable field ID")
    if not isinstance(first, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", first):
        raise ValueError("Expected an ISO calendar date")
    start_day = date.fromisoformat(first)
    day_boundary = job.get("dayBoundary", "unspecified")
    if day_boundary not in ("UTC", "unspecified"):
        raise ValueError("Expected UTC or unspecified weather day boundary")
    source = record(job["source"], ("kind", "reference"))
    if (source["kind"] not in ("measured", "synthetic", "published", "forecast") or
            not isinstance(source["reference"], str) or not source["reference"].strip() or len(source["reference"]) > 512):
        raise ValueError("Weather input needs source provenance")
    site = record(job["site"], ("latitudeDeg", "elevationM", "windHeightM"))
    latitude = math.radians(scalar(site["latitudeDeg"], -90, 90))
    elevation = scalar(site["elevationM"], -500, 7500)
    height = scalar(site["windHeightM"], .5, 30)
    wind_factor = 4.87 / math.log(67.8 * height - 5.42) if height != 2 else 1.
    pressure = 101.3 * ((293 - .0065 * elevation) / 293)**5.26
    psychrometric = .000665 * pressure
    periods = job["periods"]
    if not isinstance(periods, list) or not 1 <= len(periods) <= 730:
        raise ValueError("Expected 1 to 730 daily weather periods")
    daily = []
    floor_days = 0
    with Path("weather-daily.csv").open("x", encoding="utf-8", newline="") as output:
        writer = csv.writer(output)
        writer.writerow(["date", "minC", "maxC", "rainMm", "actualVapourKPa", "vapourDeficitKPa", "wind2mMps",
                         "effectiveWind2mMps", "daylightHours", "extraterrestrialMjM2", "netRadiationMjM2",
                         "soilHeatFluxMjM2", "radiationMethod", "radiationEtMm", "aerodynamicEtMm", "referenceEtMm"])
        for period in periods:
            low, high, rain, vapour, deficit, wind, flux = validate_period(period)
            days = integer(period["days"], 1, 730-len(daily))
            mean = (low + high) / 2
            slope = 4098 * saturation(mean) / (mean + 237.3)**2
            wind2 = wind * wind_factor
            effective_wind = max(.5, wind2)
            denominator = slope + psychrometric * (1 + .34 * effective_wind)
            aerodynamic = psychrometric * 900 / (mean + 273) * effective_wind * deficit / denominator
            floor_days += days if wind2 < .5 else 0
            for _ in range(days):
                day = start_day + timedelta(days=len(daily))
                net, extra, light, method = radiation(period["radiation"], day, latitude, elevation, low, high, vapour)
                radiation_et = .408 * slope * (net - flux) / denominator
                et = max(0., radiation_et + aerodynamic)
                writer.writerow([day.isoformat(), low, high, rain, vapour, deficit, wind2, effective_wind, light,
                                 extra, net, flux, method, radiation_et, aerodynamic, et])
                daily.append([low, high, rain, et])
    result = {"schema": "panai.field-weather.v1", "fieldId": field, "firstDate": first,
              "lastDate": day.isoformat(), "dayBoundary": day_boundary, "source": source, "daily": daily}
    with Path("crop-forcing.json").open("x", encoding="utf-8") as stream:
        json.dump(result, stream, allow_nan=False, separators=(",", ":"))
    return {"fieldId": field, "firstDate": first, "lastDate": day.isoformat(), "source": source,
            "dayBoundary": day_boundary,
            "dailySamples": len(daily), "windFloorDays": floor_days, "pressureKPa": pressure,
            "referenceEtTotalMm": math.fsum(row[3] for row in daily), "rainTotalMm": math.fsum(row[2] for row in daily),
            "files": [request.name, "weather-daily.csv", "crop-forcing.json"]}
