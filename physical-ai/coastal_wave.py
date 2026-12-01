"""Linear wave shoaling and refraction along parallel depth contours."""
import csv
from datetime import datetime, timedelta
import json
import math
from pathlib import Path
import runpy
import re

common = runpy.run_path(str(Path(__file__).with_name("physical_ai_world.py")))
record, scalar, unique = (common[key] for key in ("record", "scalar", "unique_object"))
GRAVITY = 9.80665


def dispersion(period, depth):
    omega = math.tau / period
    deep_k = omega ** 2 / GRAVITY
    low, high = deep_k, deep_k + omega / math.sqrt(GRAVITY * depth)
    for _ in range(65):
        mid = (low + high) / 2
        if mid * math.tanh(mid * depth) < deep_k:
            low = mid
        else:
            high = mid
    wave_number = (low + high) / 2
    phase = omega / wave_number
    twice_kh = 2 * wave_number * depth
    factor = twice_kh / math.sinh(twice_kh) if twice_kh < 700 else 0.
    return wave_number, phase, .5 * phase * (1 + factor)


def parse_case(job):
    record(job, ("schemaVersion", "transectId", "depthProfile"),
           ("offshoreWave", "offshoreSpectrum", "breakingHeightRatio", "datum", "startAt", "tide"))
    if type(job["schemaVersion"]) is not int or job["schemaVersion"] != 1:
        raise ValueError("Expected coastal wave schema version 1")
    asset = job["transectId"]
    if not isinstance(asset, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", asset):
        raise ValueError("Expected a stable transect ID")
    if ("offshoreWave" in job) == ("offshoreSpectrum" in job):
        raise ValueError("Provide exactly one of offshoreWave and offshoreSpectrum")
    raw_profile = job["depthProfile"]
    if not isinstance(raw_profile, list) or not 2 <= len(raw_profile) <= 1024:
        raise ValueError("Provide 2 to 1024 offshore-to-shore stations")
    profile = []
    for item in raw_profile:
        record(item, ("distanceM", "depthM"))
        position, depth = scalar(item["distanceM"], 0., 1e7), scalar(item["depthM"], .05, 1e4)
        if profile and position <= profile[-1][0]:
            raise ValueError("Station distances must strictly increase toward shore")
        profile.append((position, depth))

    breaker = scalar(job.get("breakingHeightRatio", .78), .1, 1.)
    if "offshoreSpectrum" in job:
        return profile, (*parse_spectrum(job["offshoreSpectrum"]), breaker)
    source = record(job["offshoreWave"], ("periodSeconds", "heightM", "angleFromShoreNormalDeg"))
    return profile, (scalar(source["periodSeconds"], .25, 40.), scalar(source["heightM"], 0., 20.),
                     math.radians(scalar(source["angleFromShoreNormalDeg"], -85., 85.)), breaker)


def parse_spectrum(source):
    record(source, ("angleFromShoreNormalDeg", "bins"))
    raw = source["bins"]
    if not isinstance(raw, list) or not 2 <= len(raw) <= 64:
        raise ValueError("Provide 2 to 64 incident spectral bins")
    bins = []
    previous_edge = 0.
    for item in raw:
        record(item, ("lowerHz", "upperHz", "densityM2PerHz"))
        lower = scalar(item["lowerHz"], .025, 4.)
        upper = scalar(item["upperHz"], lower + 1e-6, 4.)
        if lower < previous_edge:
            raise ValueError("Spectral frequency bands must be ordered and non-overlapping")
        density = scalar(item["densityM2PerHz"], 0., 1e5)
        bins.append(((lower + upper) / 2, upper - lower, density))
        previous_edge = upper
    variance = math.fsum(width * density for _, width, density in bins)
    if variance > 25.:
        raise ValueError("Incident significant wave height must be at most 20 m")
    return bins, math.radians(scalar(source["angleFromShoreNormalDeg"], -85., 85.))


def propagate_spectrum(profile, bins, direction, breaker):
    offshore_variances = [width * density for _, width, density in bins]
    if 4 * math.sqrt(math.fsum(offshore_variances)) > breaker * profile[0][1]:
        raise ValueError("Incident significant wave height exceeds the offshore breaking limit")
    invariants, fluxes = [], []
    energy_per_variance = 1025 * GRAVITY
    for frequency, width, density in bins:
        _, phase, group = dispersion(1 / frequency, profile[0][1])
        invariants.append(math.sin(direction) / phase)
        fluxes.append(energy_per_variance * density * width * group * math.cos(direction))

    rows = []
    for station, (position, depth) in enumerate(profile):
        if station == 0:
            angles = [direction] * len(bins)
            variances = offshore_variances
        else:
            angles, variances = [], []
            for (frequency, _, _), invariant, flux in zip(bins, invariants, fluxes, strict=True):
                _, phase, group = dispersion(1 / frequency, depth)
                sine = invariant * phase
                if flux and abs(sine) >= 1:
                    raise ValueError("Spectral wave ray turns outside the shoreward propagation domain")
                angle = math.asin(sine) if flux else 0.
                angles.append(angle)
                variances.append(flux / (energy_per_variance * group * math.cos(angle)))
        variance = math.fsum(variances)
        limit = (breaker * depth / 4) ** 2
        scale = limit / variance if station and variance > limit else 1.
        densities = [value / band[1] for value, band in zip(variances, bins, strict=True)]
        peak = max(range(len(bins)), key=densities.__getitem__)
        total = math.fsum(fluxes)
        rows.append({"distanceM": position, "depthM": depth,
                     "significantWaveHeightM": 4 * math.sqrt(variance * scale),
                     "peakPeriodSeconds": 1 / bins[peak][0] if variance else None,
                     "peakAngleFromShoreNormalDeg": math.degrees(angles[peak]) if variance else None,
                     "normalFluxWPerM": total * scale, "breakingLossWPerM": total * (1 - scale),
                     **{f"band{index}DensityM2PerHz": value * scale
                        for index, value in enumerate(densities, 1)}})
        fluxes = [flux * scale for flux in fluxes]
    return rows


def propagate(profile, period, height, direction, breaker):
    _, offshore_phase, offshore_group = dispersion(period, profile[0][1])
    invariant = math.sin(direction) / offshore_phase
    offshore_transport = height ** 2 * offshore_group * math.cos(direction)
    if height > breaker * profile[0][1]:
        raise ValueError("The incident wave exceeds the specified breaking limit at the offshore boundary")
    transport = offshore_transport
    rows = []
    for position, depth in profile:
        number, phase, group = dispersion(period, depth)
        sine = invariant * phase
        if abs(sine) >= 1:
            raise ValueError("Wave ray turns outside the shoreward propagation domain")
        angle = math.asin(sine)
        normal_group = group * math.cos(angle)
        incident_height = math.sqrt(transport / normal_group)
        wave_height = min(incident_height, breaker * depth)
        next_transport = breaker ** 2 * depth ** 2 * normal_group if wave_height < incident_height else transport
        rows.append({"distanceM": position, "depthM": depth, "angleDeg": math.degrees(angle),
                     "waveHeightM": wave_height, "wavelengthM": math.tau / number,
                     "phaseSpeedMps": phase, "groupSpeedMps": group,
                     "normalFluxWPerM": 1025 * GRAVITY / 8 * next_transport,
                     "breakingLossWPerM": 1025 * GRAVITY / 8 * (transport - next_transport)})
        transport = next_transport
    return rows


def solve(job):
    profile, wave = parse_case(job)
    model = propagate_spectrum if "offshoreSpectrum" in job else propagate
    return model(profile, *wave)


def summarize(rows):
    incoming, outgoing = rows[0]["normalFluxWPerM"], rows[-1]["normalFluxWPerM"]
    loss = math.fsum(row["breakingLossWPerM"] for row in rows)
    terminal = rows[-1]
    state = ({key: terminal[key] for key in ("significantWaveHeightM", "peakPeriodSeconds", "peakAngleFromShoreNormalDeg")}
             if "significantWaveHeightM" in terminal else
             {"shorewardWaveHeightM": terminal["waveHeightM"], "shorewardAngleDeg": terminal["angleDeg"]})
    return {"stationCount": len(rows), "offshoreFluxWPerM": incoming, "shorewardFluxWPerM": outgoing,
            "breakingLossWPerM": loss, "fluxResidualWPerM": incoming - outgoing - loss, **state,
            "firstBreakingDistanceM": next((row["distanceM"] for row in rows if row["breakingLossWPerM"] > 0), None)}


def tide_series(job, profile, model, wave):
    tide = record(job["tide"], ("facilityId", "datum", "startAt", "samples"))
    if job.get("datum") != tide["datum"] or job.get("startAt") != tide["startAt"]:
        raise ValueError("Tide and transect must use the same vertical datum and UTC origin")
    origin = datetime.fromisoformat(tide["startAt"])
    samples = tide["samples"]
    bin_count = len(wave[0]) if model is propagate_spectrum else 1
    if (not isinstance(samples, list) or not 2 <= len(samples) <= 1025 or
            len(profile) * len(samples) * bin_count > 200000):
        raise ValueError("Tide forcing exceeds the transect sampling budget")
    previous = -1
    for sample in samples:
        if not isinstance(sample, list) or len(sample) != 2:
            raise ValueError("Expected a tidal sample with elapsed milliseconds and level")
        offset, level = sample
        if type(offset) is not int or not previous < offset <= 604800000 or (previous < 0 and offset != 0):
            raise ValueError("Tidal sample offsets must start at zero and strictly increase")
        previous = offset
        level = scalar(level, -200., 200.)
        actual = [(distance, depth + level) for distance, depth in profile]
        wet = []
        for distance, depth in actual:
            if depth < .05:
                break
            wet.append((distance, depth))
        if not wet:
            raise ValueError(f"Offshore boundary falls below the modeled minimum depth at {offset} ms")
        try:
            rows = model(wet, *wave)
        except ValueError as error:
            raise ValueError(f"Tidal sample {offset} ms: {error}") from error
        timestamp = (origin + timedelta(milliseconds=offset)).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        clock = {"utc": timestamp, "elapsedMs": offset, "waterLevelAboveDatumM": level}
        summary = {**clock, **summarize(rows), "lastWetDistanceM": rows[-1]["distanceM"],
                   "firstExcludedDistanceM": actual[len(wet)][0] if len(wet) < len(actual) else None}
        yield clock, rows, summary


def geographic_stations(raw):
    from geographiclib.geodesic import Geodesic

    if not isinstance(raw, list) or not 2 <= len(raw) <= 1024:
        raise ValueError("Provide 2 to 1024 WGS84 offshore-to-shore stations")
    locations, profile = {}, []
    previous, distance = None, 0.
    for row in raw:
        record(row, ("latitudeDeg", "longitudeDeg", "depthM"))
        lat = scalar(row["latitudeDeg"], -90., 90.)
        lon = scalar(row["longitudeDeg"], -180., 180.)
        if previous is not None:
            distance += Geodesic.WGS84.Inverse(*previous, lat, lon)["s12"]
        locations[distance] = {"latitudeDeg": lat, "longitudeDeg": lon}
        profile.append({"distanceM": distance, "depthM": row["depthM"]})
        previous = lat, lon
    return profile, locations


def run_job(backend, _device, request):
    job = json.loads(request.read_bytes(), object_pairs_hook=unique)
    locations = {}
    if backend == "geodesic-coastal-wave":
        job["depthProfile"], locations = geographic_stations(job["depthProfile"])
    profile, wave = parse_case(job)
    spectral = "offshoreSpectrum" in job
    model = propagate_spectrum if spectral else propagate
    schema = "panai.coastal-spectrum" if spectral else "panai.coastal-wave"
    summary = {"schema": schema + ".v1", "transectId": job["transectId"],
               "model": ("linear-spectral-parallel-contours-depth-limited" if spectral else
                         "linear-parallel-contours-depth-limited")}
    if spectral:
        summary.update(frequencyBands=[{"lowerHz": band["lowerHz"], "upperHz": band["upperHz"]}
                                       for band in job["offshoreSpectrum"]["bins"]],
                       breakingHeightRatio=wave[-1])
    if locations:
        summary.update(referenceFrame="wgs84", offshoreStation=locations[profile[0][0]],
                       terminalStation=locations[profile[-1][0]], transectLengthM=profile[-1][0])
    table, report = "coastal-wave.csv", "coastal-wave-summary.json"
    files = [request.name, table, report]
    with Path(table).open("x", newline="", encoding="utf-8") as stream:
        if "tide" in job:
            samples, writer = [], None
            for clock, rows, response in tide_series(job, profile, model, wave):
                if locations:
                    for row in rows:
                        row.update(locations[row["distanceM"]])
                if writer is None:
                    writer = csv.DictWriter(stream, fieldnames=[*clock, *rows[0]])
                    writer.writeheader()
                writer.writerows({**clock, **row} for row in rows)
                samples.append(response)
            tide = job["tide"]
            summary.update({key: tide[key] for key in ("facilityId", "datum", "startAt")})
            summary.update(tideSampleCount=len(samples), stationCount=len(profile),
                           maximumFluxResidualWPerM=max(abs(row["fluxResidualWPerM"]) for row in samples))
            tide_report = "coastal-wave-tide.json"
            with Path(tide_report).open("x", encoding="utf-8") as output:
                json.dump({**summary, "schema": schema + "-tide.v1", "samples": samples},
                          output, allow_nan=False, separators=(",", ":"))
            files.append(tide_report)
        else:
            rows = model(profile, *wave)
            if locations:
                for row in rows:
                    row.update(locations[row["distanceM"]])
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
            summary.update(summarize(rows))
    with Path(report).open("x", encoding="utf-8") as stream:
        json.dump(summary, stream, allow_nan=False, indent=2)
        stream.write("\n")
    return {**summary, "files": files}
