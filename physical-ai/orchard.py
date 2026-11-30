"""Sequential orchard phenology and stage-specific frost exposure on a UTC clock."""

import csv
from datetime import datetime, timedelta
import hashlib
import json
import math
from pathlib import Path
import re
import runpy


validation = runpy.run_path(str(Path(__file__).with_name("physical_ai_world.py")))
record, scalar, unique_object = (validation[key] for key in ("record", "scalar", "unique_object"))
resolve_species = runpy.run_path(str(Path(__file__).with_name("physical_ai_species_catalog.py")))[
    "resolve_species"]


def utc(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?Z", value):
        raise ValueError("Orchard weather and state require UTC timestamps")
    return datetime.fromisoformat(value)


def timestamp(value):
    return value.isoformat().replace("+00:00", "Z")


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
        raise ValueError("Expected a stable orchard, cultivar or stage ID")
    return value


def model_schema(job):
    species = resolve_species(job["species"])
    if species["group"] != "orchard" or species["id"] == "strawberry":
        raise ValueError("Select an orchard tree species with a dormancy model")
    cultivar = identifier(job["cultivarId"])
    chill = scalar(job["chillHoursRequired"], 1, 5000)
    forcing = record(job["forcing"], ("baseC", "capC"))
    base = scalar(forcing["baseC"], 0, 20)
    cap = scalar(forcing["capC"], base + .1, 50)
    minimum = scalar(job["minimumExposureMinutes"], 1, 1440) * 60
    stages = []
    definitions = job["stages"]
    if not isinstance(definitions, list) or not 1 <= len(definitions) <= 24:
        raise ValueError("Provide 1 to 24 orchard stages")
    seen = set()
    previous = -1
    for definition in definitions:
        record(definition, ("id", "heatDegreeHours", "exposureC", "severeC"))
        name = identifier(definition["id"])
        heat = scalar(definition["heatDegreeHours"], 0, 1e6)
        exposure = scalar(definition["exposureC"], -40, 5)
        severe = scalar(definition["severeC"], -50, exposure - .01)
        if name in {"dormancy", "forcing"} or name in seen or heat <= previous:
            raise ValueError("Stage IDs must be unique and heat requirements strictly increasing")
        stages.append((name, heat, exposure, severe))
        seen.add(name)
        previous = heat
    material = (species["id"], cultivar, chill, base, cap, minimum, stages)
    signature = hashlib.sha256(json.dumps(material, separators=(",", ":")).encode()).hexdigest()
    return species["id"], cultivar, chill, base, cap, minimum, stages, signature


class WindMachine:
    def __init__(self, spec, start, step, count, available):
        record(spec, ("startAt", "stepSeconds", "upperAirTemperatureC", "canopyWindMps",
                      "mixingFraction", "minimumInversionC", "maximumOperatingWindMps", "ratedPowerW"),
               ("reserveGridPower",))
        if utc(spec["startAt"]) != start or type(spec["stepSeconds"]) is not int or spec["stepSeconds"] != step:
            raise ValueError("Wind machine needs a vertical air profile on the same UTC clock")
        top, wind = spec["upperAirTemperatureC"], spec["canopyWindMps"]
        if not isinstance(top, list) or not isinstance(wind, list) or len(top) != count or len(wind) != count:
            raise ValueError("Wind machine needs upper air temperature and canopy wind for every interval")
        self.upper = [scalar(value, -60, 80) for value in top]
        self.wind = [scalar(value, 0, 100) for value in wind]
        self.fraction = scalar(spec["mixingFraction"], .01, 1)
        self.minimum = scalar(spec["minimumInversionC"], .1, 30)
        self.maximum_wind = scalar(spec["maximumOperatingWindMps"], .1, 20)
        self.rated_w = scalar(spec["ratedPowerW"], 1, 1e6)
        self.reserve = spec.get("reserveGridPower", False)
        if type(self.reserve) is not bool or self.reserve and count > 256:
            raise ValueError("Wind machine grid reservations support up to 256 steps")
        self.available = None
        if available is not None:
            if not self.reserve or not isinstance(available, list) or len(available) != count:
                raise ValueError("Wind machine grid supply must cover its original reservation clock")
            self.available = [scalar(value, 0, 1e6 * (1 + 1e-9)) for value in available]
        self.step = step
        self.peak = [0.] * count
        self.active, self.wind_blocked, self.inversion_blocked = 0., 0., 0.
        self.power_blocked = 0.
        self.maximum_gain = 0.

    def canopy(self, index, ambient, threshold, duration):
        if ambient > threshold or duration <= 0:
            return ambient
        if self.wind[index] > self.maximum_wind:
            self.wind_blocked += duration
            return ambient
        inversion = self.upper[index] - ambient
        if inversion < self.minimum:
            self.inversion_blocked += duration
            return ambient
        if (self.available is not None and self.available[index] < self.rated_w and
                not math.isclose(self.available[index], self.rated_w, rel_tol=1e-9, abs_tol=1e-7)):
            self.power_blocked += duration
            return ambient
        gain = self.fraction * inversion
        self.peak[index] = self.rated_w
        self.active += duration
        self.maximum_gain = max(self.maximum_gain, gain)
        return ambient + gain

    def result(self):
        return {"model": "vertical-inversion-mixing", "operatingSeconds": self.active,
                "windBlockedSeconds": self.wind_blocked, "lackOfInversionSeconds": self.inversion_blocked,
                "powerBlockedSeconds": self.power_blocked,
                "maximumCanopyGainC": self.maximum_gain, "electricalEnergyKWh": self.rated_w * self.active / 3.6e6}

    def reservation(self, orchard, start):
        intervals = [[index * self.step, self.step, watts] for index, watts in enumerate(self.peak)]
        return {"schema": "panai.electrical-load.v1", "sourceKind": "orchard-wind-machine-reservation",
                "sourceId": orchard, "startAt": start, "horizonSeconds": self.step * len(intervals),
                "energyWh": math.fsum(self.peak) * self.step / 3600, "intervals": intervals}


class Season:
    def __init__(self, job, start):
        self.orchard = identifier(job["orchardId"])
        self.species, self.cultivar, self.required, self.base, self.cap, self.minimum, self.stages, signature = model_schema(job)
        self.signature = signature
        self.chill = self.heat = 0.
        self.stage = -1
        self.frost = None
        self.events = []
        self.transitions = []
        if "checkpoint" in job:
            saved = record(job["checkpoint"], ("schema", "orchardId", "modelSha256", "nextAt", "chillHours",
                                               "heatDegreeHours", "stageIndex", "openFrost"))
            if (saved["schema"] != "panai.orchard-checkpoint.v1" or saved["orchardId"] != self.orchard or
                    saved["modelSha256"] != signature or utc(saved["nextAt"]) != start):
                raise ValueError("Orchard continuation requires the same model and contiguous UTC weather")
            self.chill = scalar(saved["chillHours"], 0, self.required)
            self.heat = scalar(saved["heatDegreeHours"], 0, 1e9)
            self.stage = saved["stageIndex"]
            if (type(self.stage) is not int or not -1 <= self.stage < len(self.stages) or
                    (self.chill < self.required and (self.stage != -1 or self.heat != 0)) or
                    (self.stage >= 0 and self.heat < self.stages[self.stage][1]) or
                    (self.chill >= self.required and self.stage + 1 < len(self.stages)
                     and self.heat >= self.stages[self.stage + 1][1])):
                raise ValueError("Orchard checkpoint stage does not match chill and heat state")
            self.frost = saved["openFrost"]
            if self.frost is not None:
                event = record(self.frost, ("stage", "startAt", "exposureSeconds", "severeRunSeconds",
                                            "longestSevereSeconds", "minimumC"))
                duration = (start - utc(event["startAt"])).total_seconds()
                exposed = scalar(event["exposureSeconds"], 0, 1e8)
                severe = scalar(event["longestSevereSeconds"], 0, exposed)
                scalar(event["severeRunSeconds"], 0, severe)
                scalar(event["minimumC"], -60, 80)
                if self.stage < 0 or event["stage"] != self.stage_name() or not math.isclose(
                        exposed, duration, abs_tol=1e-6):
                    raise ValueError("Open frost exposure must match the orchard stage and UTC clock")

    def stage_name(self):
        if self.chill < self.required:
            return "dormancy"
        return self.stages[self.stage][0] if self.stage >= 0 else "forcing"

    def frost_result(self, end):
        event = self.frost
        strength = ("severe" if event["longestSevereSeconds"] >= self.minimum else
                    "exposure" if event["exposureSeconds"] >= self.minimum else "below-duration")
        return {key: event[key] for key in ("stage", "startAt", "exposureSeconds", "longestSevereSeconds", "minimumC")} | {
            "endAt": timestamp(end), "severity": strength}

    def close_frost(self, when):
        if self.frost is not None:
            self.events.append(self.frost_result(when))
            self.frost = None

    def expose(self, temperature, duration, when, protection, interval):
        if self.stage < 0:
            return
        name, _, threshold, severe = self.stages[self.stage]
        if protection is not None:
            temperature = protection.canopy(interval, temperature, threshold, duration)
        if temperature > threshold:
            self.close_frost(when)
            return
        if not duration:
            return
        if self.frost is None:
            self.frost = {"stage": name, "startAt": timestamp(when), "exposureSeconds": 0.,
                          "severeRunSeconds": 0., "longestSevereSeconds": 0., "minimumC": temperature}
        event = self.frost
        event["exposureSeconds"] += duration
        event["minimumC"] = min(event["minimumC"], temperature)
        event["severeRunSeconds"] = event["severeRunSeconds"] + duration if temperature <= severe else 0.
        event["longestSevereSeconds"] = max(event["longestSevereSeconds"], event["severeRunSeconds"])

    def advance(self, temperature, duration, start, protection, interval):
        elapsed = 0.
        if self.chill < self.required:
            if not 0 <= temperature <= 7.2:
                return
            need = (self.required - self.chill) * 3600
            elapsed = min(duration, need)
            self.chill = self.required if elapsed == need else self.chill + elapsed / 3600
            if self.chill < self.required:
                return
            self.transitions.append({"stage": "forcing", "at": timestamp(start + timedelta(seconds=elapsed))})
        rate = max(0., min(temperature, self.cap) - self.base) / 3600
        while True:
            next_index = self.stage + 1
            threshold = self.stages[next_index][1] if next_index < len(self.stages) else math.inf
            to_threshold = (0. if self.heat >= threshold else
                            (threshold - self.heat) / rate if rate else math.inf)
            segment = min(duration - elapsed, to_threshold)
            self.expose(temperature, segment, start + timedelta(seconds=elapsed), protection, interval)
            elapsed += segment
            if segment != to_threshold:
                self.heat += rate * segment
                break
            self.heat = threshold
            when = start + timedelta(seconds=elapsed)
            self.close_frost(when)
            self.stage = next_index
            self.transitions.append({"stage": self.stage_name(), "at": timestamp(when)})

    def checkpoint(self, end):
        return {"schema": "panai.orchard-checkpoint.v1", "orchardId": self.orchard, "modelSha256": self.signature,
                "nextAt": timestamp(end), "chillHours": self.chill, "heatDegreeHours": self.heat,
                "stageIndex": self.stage, "openFrost": self.frost}


def run_job(_backend, _device, request):
    job = record(json.loads(request.read_bytes(), object_pairs_hook=unique_object),
                 ("schemaVersion", "orchardId", "species", "cultivarId", "chillHoursRequired", "forcing",
                  "minimumExposureMinutes", "stages", "weather"), ("checkpoint", "windMachine", "availableWindMachineW"))
    if type(job["schemaVersion"]) is not int or job["schemaVersion"] != 1:
        raise ValueError("Expected orchard input schema version 1")
    weather = record(job["weather"], ("startAt", "stepSeconds", "temperatureC"))
    start = utc(weather["startAt"])
    step, values = weather["stepSeconds"], weather["temperatureC"]
    if (type(step) is not int or not 60 <= step <= 3600 or not isinstance(values, list) or not 1 <= len(values) <= 2400):
        raise ValueError("Orchard weather requires a continuous sequence of 1 to 2400 intervals up to one hour each")
    season = Season(job, start)
    initial_stage = season.stage_name()
    if "availableWindMachineW" in job and ("windMachine" not in job or job["availableWindMachineW"] is None):
        raise ValueError("Wind machine power limits require a machine and an explicit supply series")
    protection = (WindMachine(job["windMachine"], start, step, len(values), job.get("availableWindMachineW"))
                  if "windMachine" in job else None)
    with Path("orchard-trajectory.csv").open("x", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["intervalStartUtc", "intervalEndUtc", "airTemperatureC", "chillHours",
                         "heatDegreeHours", "stageAtEnd"])
        for index, value in enumerate(values):
            temperature = scalar(value, -60, 80)
            when = start + timedelta(seconds=index * step)
            season.advance(temperature, step, when, protection, index)
            writer.writerow([timestamp(when), timestamp(when + timedelta(seconds=step)), temperature,
                             season.chill, season.heat, season.stage_name()])
    stop = start + timedelta(seconds=len(values) * step)
    state = season.checkpoint(stop)
    summary = {"schema": "panai.orchard-phenology.v1", "orchardId": season.orchard, "speciesId": season.species,
               "cultivarId": season.cultivar, "startAt": timestamp(start), "endAt": timestamp(stop),
               "chillHours": season.chill, "heatDegreeHours": season.heat, "initialStage": initial_stage,
               "finalStage": season.stage_name(),
               "transitions": season.transitions, "frostEvents": season.events,
               "openFrost": season.frost_result(stop) if season.frost is not None else None}
    if protection is not None:
        summary["protection"] = protection.result()
    files = [request.name, "orchard-trajectory.csv", "orchard-phenology.json", "orchard-checkpoint.json"]
    for name, payload in zip(files[-2:], (summary, state), strict=True):
        Path(name).write_text(json.dumps(payload, allow_nan=False, separators=(",", ":")), encoding="utf-8")
    if protection is not None and protection.reserve and protection.available is None:
        filename = "orchard-wind-machine-reservation.json"
        load = protection.reservation(season.orchard, timestamp(start))
        Path(filename).write_text(json.dumps(load, allow_nan=False, separators=(",", ":")), encoding="utf-8")
        files.append(filename)
    return {**summary, "files": files}
