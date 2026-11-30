"""Well-mixed, constant-volume dissolved oxygen balance."""
import csv
from datetime import datetime
from decimal import Decimal
import json
import math
from pathlib import Path
import re
import runpy
from typing import NamedTuple

_validation = runpy.run_path(str(Path(__file__).with_name("physical_ai_world.py")))
record = _validation["record"]
scalar = _validation["scalar"]
unique_object = _validation["unique_object"]


def advance(concentration, hours, exchange, source):
    if exchange == 0:
        return concentration + source * hours
    exponent = -exchange * hours
    factor = -math.expm1(exponent) / exchange if exponent else hours
    return concentration * math.exp(exponent) + source * factor


class AquaticDemand:
    def __init__(self, profile, start, minutes, steps):
        record(profile, ("groupId", "dayStartSeconds", "feedingStartSeconds", "feedingDurationSeconds", "days"))
        self.group = profile["groupId"]
        if not isinstance(self.group, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", self.group):
            raise ValueError("Expected a stable fish cohort ID")
        midnight = start.replace(hour=0, minute=0, second=0, microsecond=0) if start is not None else None
        step = Decimal(str(minutes)) * 60
        self.origin = profile["dayStartSeconds"]
        if (midnight is None or type(self.origin) is not int or self.origin != (start - midnight).total_seconds()
                or step != step.to_integral_value() or 86400 % int(step) or self.origin % int(step)):
            raise ValueError("Aquatic demand must align to the UTC water simulation clock")
        self.step = int(step)
        self.feed_start, self.feed_duration = profile["feedingStartSeconds"], profile["feedingDurationSeconds"]
        if (type(self.feed_start) is not int or type(self.feed_duration) is not int or
                not 0 <= self.feed_start < self.feed_start + self.feed_duration <= 86400):
            raise ValueError("Feeding window must be contained in the UTC day")
        days = profile["days"]
        expected = (self.origin + self.step * steps + 86399) // 86400
        if not isinstance(days, list) or len(days) != expected:
            raise ValueError("Aquatic demand must cover the complete water simulation")
        self.days = []
        for row in days:
            if not isinstance(row, list) or len(row) != 3:
                raise ValueError("Expected opening respiration, closing respiration and feeding oxygen")
            self.days.append([scalar(value, 0, 1e13) for value in row])
        self.respiration_g = 0.
        self.feed_related_g = 0.

    def rate(self, step):
        day, elapsed = divmod(self.origin + step * self.step, 86400)
        opening, closing, feed_dose = self.days[day]
        respiration = opening + (closing - opening) * (elapsed + self.step / 2) / 86400
        overlap = max(0, min(elapsed + self.step, self.feed_start + self.feed_duration) - max(elapsed, self.feed_start))
        feeding = feed_dose * overlap / self.feed_duration
        self.respiration_g += respiration * self.step / 3600
        self.feed_related_g += feeding
        return respiration + feeding * 3600 / self.step

    def summary(self):
        return {"groupId": self.group, "respirationOxygenDemandG": self.respiration_g,
                "feedRelatedOxygenDemandG": self.feed_related_g, "dayBoundary": "UTC"}


class OxygenPeriod(NamedTuple):
    steps: int
    exchange: float
    source: float
    saturation: float
    dilution: float
    inlet: float
    reaeration: float


def search_aeration(parameters, schedule, rates, initial, dt):
    record(parameters, ("minimumOxygenMgL", "maxAddedReaerationPerHour"))
    saturation = schedule[0].saturation
    if (initial > saturation or any(period.saturation != saturation or
            (period.dilution > 0 and period.inlet > saturation) for period in schedule)):
        raise ValueError("Aeration search requires fixed saturation and initial and inflow oxygen at or below it")
    target = scalar(parameters["minimumOxygenMgL"], 0, saturation)
    maximum = scalar(parameters["maxAddedReaerationPerHour"], 0, 100)
    if maximum + max(period.reaeration for period in schedule) > 100:
        raise ValueError("Aeration search cannot exceed the model's total reaeration range")

    def minimum(extra):
        oxygen, lowest, sample = initial, initial, 0
        for period in schedule:
            for demand in rates[sample:sample + period.steps]:
                oxygen = max(0., advance(oxygen, dt, period.exchange + extra,
                                        period.source + extra * saturation - demand))
                lowest = min(lowest, oxygen)
            sample += period.steps
        return lowest

    baseline = minimum(0)
    extra = 0.
    status = "feasible"
    if initial < target:
        status = "initial-below-target"
    elif baseline < target:
        extra = maximum
        if minimum(maximum) >= target:
            lower, upper = 0., maximum
            while upper - lower > 1e-6:
                candidate = (lower + upper) / 2
                if minimum(candidate) >= target:
                    upper = candidate
                else:
                    lower = candidate
            extra = upper
        else:
            status = "capacity-exceeded"
    return extra, {"status": status, "minimumOxygenMgL": target,
                   "baselineMinimumOxygenMgL": baseline, "addedReaerationPerHour": extra,
                   "maxAddedReaerationPerHour": maximum}


class Aerator:
    def __init__(self, spec, supply, search, water, start, minutes, steps):
        record(spec, ("ratedPowerW", "ratedReaerationPerHour"))
        self.rated_power = scalar(spec["ratedPowerW"], 1, 1e8)
        self.rated_rate = scalar(spec["ratedReaerationPerHour"], 1e-6, 100)
        seconds = Decimal(str(minutes)) * 60
        if (search is None or start is None or start.microsecond or seconds != seconds.to_integral_value() or
                steps > 256 or self.rated_rate < search["maxAddedReaerationPerHour"]):
            raise ValueError("Aerator demand needs a bounded UTC search, integer-second steps and sufficient rated capacity")
        self.step = int(seconds)
        self.planned_rate = search["addedReaerationPerHour"]
        self.requested = self.rated_power * self.planned_rate / self.rated_rate
        self.delivered = [self.requested] * steps
        self.grid_replay = supply is not None
        if self.grid_replay:
            if not isinstance(supply, list) or len(supply) != steps:
                raise ValueError("Aerator supply must cover the exact oxygen clock")
            bounds = [scalar(value, 0, 1e8) for value in supply]
            if any(value > self.requested and not math.isclose(value, self.requested, rel_tol=1e-9, abs_tol=1e-7)
                   for value in bounds):
                raise ValueError("Aerator supply cannot exceed the archived power request")
            self.delivered = [min(value, self.requested) for value in bounds]
        self.load = {"schema": "panai.electrical-load.v1", "sourceKind": "pond-aerator", "sourceId": water,
                     "startAt": start.isoformat().replace("+00:00", "Z"), "horizonSeconds": self.step * steps,
                     "energyWh": self.requested * self.step * steps / 3600,
                     "intervals": [[index * self.step, self.step, self.requested] for index in range(steps)]}

    def rate(self, index):
        return self.planned_rate * (self.delivered[index] / self.requested) if self.requested else 0.

    def summary(self):
        used = math.fsum(self.delivered) * self.step / 3600
        return {"mode": "grid-replay" if self.grid_replay else "unconstrained",
                "requestedWh": self.load["energyWh"], "deliveredWh": used,
                "shortfallWh": max(0., self.load["energyWh"] - used)}


def hours_below(oxygen, updated, threshold, dt, exchange, source):
    first_below, last_below = oxygen < threshold, updated < threshold
    if first_below == last_below:
        return dt if first_below else 0.
    lower, upper = 0., dt
    # The exact concentration is monotone in each constant-coefficient step.
    for _ in range(36):
        midpoint = (lower + upper) / 2
        if (advance(oxygen, midpoint, exchange, source) < threshold) == first_below:
            lower = midpoint
        else:
            upper = midpoint
    crossing = (lower + upper) / 2
    return crossing if first_below else dt - crossing


def run_job(_backend, _device, request):
    job = record(json.loads(request.read_bytes(), object_pairs_hook=unique_object),
                 ("schemaVersion", "waterBodyId", "volumeM3", "initialOxygenMgL", "stepMinutes", "periods"),
                 ("thresholdOxygenMgL", "startAt", "aquaticDemand", "aerationSearch", "aerator", "availableAeratorW"))
    if type(job["schemaVersion"]) is not int or job["schemaVersion"] != 1:
        raise ValueError("Expected dissolved-oxygen schemaVersion 1")
    name = job["waterBodyId"]
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", name):
        raise ValueError("Expected a stable water body ID")
    start_at = job.get("startAt")
    start = None
    if start_at is not None:
        if not isinstance(start_at, str) or not re.fullmatch(
                r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?Z", start_at):
            raise ValueError("Expected startAt in ISO 8601 UTC")
        start = datetime.fromisoformat(start_at)
    volume = scalar(job["volumeM3"], 0.01, 1e9)
    oxygen = scalar(job["initialOxygenMgL"], 0, 50)
    minutes = scalar(job["stepMinutes"], 0.1, 60)
    dt = minutes / 60
    threshold = scalar(job["thresholdOxygenMgL"], 0, 50) if "thresholdOxygenMgL" in job else None
    phases = job["periods"]
    if not isinstance(phases, list) or not 1 <= len(phases) <= 256:
        raise ValueError("Expected 1 to 256 water operation periods")
    schedule = []
    size = 0
    for phase in phases:
        record(phase, ("steps", "inflowM3PerHour", "inletOxygenMgL", "reaerationPerHour",
                       "saturationOxygenMgL", "oxygenDemandGPerHour"))
        steps = phase["steps"]
        if type(steps) is not int or not 1 <= steps <= 10000 - size:
            raise ValueError("Expected no more than 10000 simulation steps")
        size += steps
        dilution = scalar(phase["inflowM3PerHour"], 0, 1e9) / volume
        inlet = scalar(phase["inletOxygenMgL"], 0, 50)
        transfer = scalar(phase["reaerationPerHour"], 0, 100)
        saturation = scalar(phase["saturationOxygenMgL"], 0.01, 50)
        demand = scalar(phase["oxygenDemandGPerHour"], 0, 1e9) / volume
        schedule.append(OxygenPeriod(steps, dilution + transfer, dilution * inlet + transfer * saturation - demand,
                                     saturation, dilution, inlet, transfer))
    aquatic = AquaticDemand(job["aquaticDemand"], start, minutes, size) if "aquaticDemand" in job else None
    aquatic_rates = [aquatic.rate(step) / volume for step in range(size)] if aquatic is not None else [0.] * size
    extra, search_result = (search_aeration(job["aerationSearch"], schedule, aquatic_rates, oxygen, dt)
                            if "aerationSearch" in job else (0., None))
    if "availableAeratorW" in job and ("aerator" not in job or job["availableAeratorW"] is None):
        raise ValueError("Aerator power limits require a defined aerator and a valid power series")
    aerator = (Aerator(job["aerator"], job.get("availableAeratorW"), search_result, name, start, minutes, size)
               if "aerator" in job else None)
    first_depletion = 0.0 if oxygen == 0 else None
    below = 0
    below_hours = 0.
    minimum = oxygen
    step = 0
    with Path("dissolved-oxygen.csv").open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["timeMinutes", "dissolvedOxygenMgL", "oxygenMassG"])
        writer.writerow([0, oxygen, oxygen * volume])
        for period in schedule:
            for _ in range(period.steps):
                actual_rate = aerator.rate(step) if aerator is not None else extra
                effective_exchange = period.exchange + actual_rate
                effective_source = period.source + actual_rate * period.saturation - aquatic_rates[step]
                updated = advance(oxygen, dt, effective_exchange, effective_source)
                if first_depletion is None and updated <= 0 and effective_source < 0:
                    # Crossing of the analytic solution before applying the zero boundary.
                    linear_crossing = -oxygen / effective_source
                    ratio = effective_exchange * linear_crossing
                    crossing_hours = math.log1p(ratio) / effective_exchange if ratio else linear_crossing
                    first_depletion = step * minutes + min(dt, crossing_hours) * 60
                if threshold is not None:
                    below_hours += hours_below(oxygen, max(0, updated), threshold, dt, effective_exchange, effective_source)
                oxygen = max(0, updated)
                step += 1
                minimum = min(minimum, oxygen)
                if threshold is not None and oxygen < threshold:
                    below += 1
                writer.writerow([step * minutes, oxygen, oxygen * volume])
    files = [request.name, "dissolved-oxygen.csv"]
    if aerator is not None and not aerator.grid_replay:
        filename = "pond-aerator-load.json"
        Path(filename).write_text(json.dumps(aerator.load, allow_nan=False, separators=(",", ":")), encoding="utf-8")
        files.append(filename)
    if search_result is not None:
        search_result["targetMetInTrajectory"] = minimum >= search_result["minimumOxygenMgL"]
    return {"schemaVersion": 1, "waterBodyId": name, "startAt": start_at, "steps": size, "minimumOxygenMgL": minimum,
            "finalOxygenMgL": oxygen, "firstDepletionMinutes": first_depletion,
            "thresholdOxygenMgL": threshold, "stepsBelowThreshold": below if threshold is not None else None,
            "minutesBelowThreshold": below_hours * 60 if threshold is not None else None,
            **({"aquaticDemand": aquatic.summary()} if aquatic is not None else {}),
            **({"aerationSearch": search_result} if search_result is not None else {}),
            **({"aerator": aerator.summary()} if aerator is not None else {}),
            "files": files}
