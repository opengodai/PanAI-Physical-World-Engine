"""Analytic mixed-tank storage between waste-heat supply and process demand."""

import csv
from datetime import datetime, timedelta
import hashlib
import json
import math
from pathlib import Path
import runpy


validation = runpy.run_path(str(Path(__file__).with_name("physical_ai_world.py")))
record, scalar, unique_object = (validation[key] for key in ("record", "scalar", "unique_object"))


class Buffer:
    def __init__(self, specification):
        record(specification, ("capacityJPerK", "initialK", "maximumK", "ambientK", "lossWPerK",
                               "chargeWPerK", "dischargeWPerK", "minimumChargeApproachK"))
        self.capacity = scalar(specification["capacityJPerK"], 1, 1e12)
        self.maximum = scalar(specification["maximumK"], 201, 600)
        self.temperature = scalar(specification["initialK"], 200, self.maximum)
        self.ambient = scalar(specification["ambientK"], 200, self.maximum)
        self.loss = scalar(specification["lossWPerK"], 0, 1e8)
        self.charge = scalar(specification["chargeWPerK"], .001, 1e8)
        self.discharge = scalar(specification["dischargeWPerK"], .001, 1e8)
        self.approach = scalar(specification["minimumChargeApproachK"], 0, 50)
        parameters = (self.capacity, self.maximum, self.ambient, self.loss, self.charge, self.discharge, self.approach)
        self.signature = hashlib.sha256(json.dumps(parameters, separators=(",", ":")).encode()).hexdigest()

    def advance(self, seconds, available, source_k, demand, minimum, shortfall=None):
        inlet_limit = source_k - self.approach
        charge_floor = inlet_limit - available / self.charge
        demand_ceiling = minimum + demand / self.discharge
        points = sorted({charge_floor, inlet_limit, minimum, demand_ceiling, self.maximum})
        energy = [0., 0., 0.]
        left = seconds
        for _ in range(len(points) + 2):
            before = self.temperature
            incoming = min(available, self.charge * max(0., inlet_limit - before))
            delivered = min(demand, self.discharge * max(0., before - minimum))
            loss = self.loss * (before - self.ambient)
            net = incoming - delivered - loss
            if before >= self.maximum and net > 0:
                incoming, net = delivered + loss, 0.
            if abs(net) <= 1e-10:
                for index, watts in enumerate((incoming, delivered, loss)):
                    energy[index] += watts * left
                if shortfall is not None:
                    shortfall.append([left, demand - delivered, 0., 0., minimum])
                return energy
            warmer = net > 0
            candidates = [point for point in points if point > before] if warmer else [point for point in points if point < before]
            boundary = (candidates[0] if warmer else candidates[-1]) if candidates else None
            probe = (before + boundary) / 2 if boundary is not None else before + (1 if warmer else -1)
            charging_slope = -self.charge if charge_floor < probe < inlet_limit else 0.
            delivery_slope = self.discharge if minimum < probe < demand_ceiling else 0.
            slope = -charging_slope + delivery_slope + self.loss
            rate = slope / self.capacity
            step = left
            phi = -math.expm1(-rate * step) / rate if rate else step
            delta = net * phi / self.capacity
            crossed = boundary is not None and (before + delta >= boundary if warmer else before + delta <= boundary)
            if crossed:
                delta = boundary - before
                linear_time = self.capacity * delta / net
                scaled = rate * linear_time
                if rate and scaled >= 1:
                    crossed = False
                    delta = net * phi / self.capacity
                else:
                    step = min(left, -math.log1p(-scaled) / rate if scaled else linear_time)
                    phi = -math.expm1(-rate * step) / rate if rate else step
            x = rate * step
            if x < .001:
                integral = net / self.capacity * step ** 2 * (.5 - x / 6 + x ** 2 / 24 - x ** 3 / 120)
            else:
                integral = net / self.capacity * (step - phi) / rate
            energy[0] += incoming * step + charging_slope * integral
            energy[1] += delivered * step + delivery_slope * integral
            energy[2] += loss * step + self.loss * integral
            if shortfall is not None and step > 0:
                shortfall.append([step, demand - delivered, -delivery_slope * net / self.capacity, rate, minimum])
            self.temperature = boundary if crossed else before + delta
            left -= step
            if not crossed or left <= 1e-10:
                return energy
        raise RuntimeError("Thermal buffer failed to resolve its temperature regions")


def simulate(tank, charges, demands, duration, shortfall=None):
    rows = []
    charge_index = demand_index = 0
    charge_left, available, source = charges[0]
    demand_left, requested, minimum = demands[0]
    elapsed = 0.
    while charge_index < len(charges) and demand_index < len(demands):
        dt = min(charge_left, demand_left)
        before = tank.temperature
        incoming, delivered, loss = tank.advance(dt, available, source, requested, minimum, shortfall)
        change = tank.capacity * (tank.temperature - before)
        error = incoming - delivered - loss - change
        offered, required = available * dt, requested * dt
        tolerance = 1e-5 + 1e-9 * max(abs(incoming), abs(delivered), abs(loss), abs(change))
        if (abs(error) > tolerance or incoming < -tolerance or incoming > offered + tolerance or
                delivered < -tolerance or delivered > required + tolerance):
            raise RuntimeError("Thermal buffer interval did not close its energy balance")
        rows.append({"offsetSeconds": elapsed, "durationSeconds": dt, "startK": before,
                     "endK": tank.temperature, "heatAvailableJ": offered, "heatChargedJ": incoming,
                     "heatDemandedJ": required, "heatDeliveredJ": delivered, "netAmbientLossJ": loss,
                     "unacceptedHeatJ": max(0., offered - incoming), "unservedDemandJ": max(0., required - delivered),
                     "storedEnergyChangeJ": change, "energyBalanceErrorJ": error})
        elapsed += dt
        charge_left -= dt
        demand_left -= dt
        if charge_left <= 1e-10:
            charge_index += 1
            if charge_index < len(charges):
                charge_left, available, source = charges[charge_index]
        if demand_left <= 1e-10:
            demand_index += 1
            if demand_index < len(demands):
                demand_left, requested, minimum = demands[demand_index]
    if not math.isclose(elapsed, duration, abs_tol=1e-7, rel_tol=1e-13):
        raise RuntimeError("Thermal buffer timelines did not close")
    totals = {key: math.fsum(row[key] for row in rows) for key in (
        "heatAvailableJ", "heatChargedJ", "heatDemandedJ", "heatDeliveredJ", "netAmbientLossJ",
        "unacceptedHeatJ", "unservedDemandJ", "storedEnergyChangeJ", "energyBalanceErrorJ")}
    return rows, totals


def size_buffer(spec, tank_spec, charges, demands, duration):
    record(spec, ("candidateCapacitiesJPerK", "maximumUnservedDemandJ", "maximumOutageUnservedDemandJ"))
    offered = spec["candidateCapacitiesJPerK"]
    if not isinstance(offered, list) or not 1 <= len(offered) <= 32:
        raise ValueError("Provide 1 to 32 candidate thermal capacities")
    capacities = sorted({scalar(value, 1, 1e12) for value in offered})
    overall = scalar(spec["maximumUnservedDemandJ"], 0, 1e18)
    during_outage = scalar(spec["maximumOutageUnservedDemandJ"], 0, 1e18)
    results = []
    best = None
    for capacity in capacities:
        candidate = Buffer({**tank_spec, "capacityJPerK": capacity})
        rows, totals = simulate(candidate, charges, demands, duration)
        shortage = totals["unservedDemandJ"]
        outage_shortage = math.fsum(row["unservedDemandJ"] for row in rows if row["heatAvailableJ"] == 0)
        violation = max(0., shortage - overall) + max(0., outage_shortage - during_outage)
        feasible = violation <= 1e-6
        score = (not feasible, 0. if feasible else violation, capacity)
        results.append({"capacityJPerK": capacity, "feasible": feasible,
                        "unservedDemandJ": shortage, "outageUnservedDemandJ": outage_shortage,
                        "finalK": candidate.temperature})
        if best is None or score < best[0]:
            best = (score, candidate, rows, totals)
    score, candidate, rows, totals = best
    sizing = {"status": "infeasible" if score[0] else "feasible",
              "selectedCapacityJPerK": None if score[0] else candidate.capacity,
              "evaluatedCapacityJPerK": candidate.capacity, "maximumUnservedDemandJ": overall,
              "maximumOutageUnservedDemandJ": during_outage, "candidates": results}
    return candidate, rows, totals, sizing


def run_job(_backend, _device, request):
    job = record(json.loads(request.read_bytes(), object_pairs_hook=unique_object),
                 ("schemaVersion", "bufferId", "tank", "charge", "demandPeriods"),
                 ("sizing", "checkpoint", "publishShortfall"))
    if type(job["schemaVersion"]) is not int or job["schemaVersion"] != 1:
        raise ValueError("Expected thermal buffer schema version 1")
    name = job["bufferId"]
    if not isinstance(name, str) or not name or len(name) > 64 or not all(c.isascii() and (c.isalnum() or c in "_-") for c in name):
        raise ValueError("Thermal buffer requires a stable asset ID")
    charge = record(job["charge"], ("startAt", "durationSeconds", "intervals"))
    start = datetime.fromisoformat(charge["startAt"])
    if start.utcoffset() != timedelta(0) or not charge["startAt"].endswith("Z"):
        raise ValueError("Thermal buffer needs a UTC start time")
    specification = job["tank"]
    if "checkpoint" in job:
        saved = record(job["checkpoint"], ("schema", "bufferId", "modelSha256", "nextAt", "temperatureK"))
        if ("initialK" in specification or "sizing" in job or saved["schema"] != "panai.thermal-buffer-checkpoint.v1"
                or saved["bufferId"] != name or datetime.fromisoformat(saved["nextAt"]) != start):
            raise ValueError("Thermal buffer continuation needs the same asset, contiguous UTC time and no new initial state")
        tank = Buffer({**specification, "initialK": saved["temperatureK"]})
        if tank.signature != saved["modelSha256"]:
            raise ValueError("Thermal buffer model changed since its checkpoint")
    else:
        tank = Buffer(specification)
    initial = tank.temperature
    duration = scalar(charge["durationSeconds"], .001, 366 * 86400)
    raw_charge, raw_demand = charge["intervals"], job["demandPeriods"]
    if (not isinstance(raw_charge, list) or not 1 <= len(raw_charge) <= 1024 or
            not isinstance(raw_demand, list) or not 1 <= len(raw_demand) <= 512):
        raise ValueError("Provide bounded charge and demand time schedules")
    charges, demands = [], []
    for row in raw_charge:
        record(row, ("durationSeconds", "availableW", "sourceK"))
        charges.append((scalar(row["durationSeconds"], 1e-6, duration), scalar(row["availableW"], 0, 1e9),
                        scalar(row["sourceK"], 200, 1000)))
    for row in raw_demand:
        record(row, ("durationSeconds", "demandW", "minimumDeliveryK"))
        demands.append((scalar(row["durationSeconds"], 1e-6, duration), scalar(row["demandW"], 0, 1e9),
                        scalar(row["minimumDeliveryK"], 200, tank.maximum)))
    if any(not math.isclose(math.fsum(row[0] for row in schedule), duration, abs_tol=1e-7, rel_tol=1e-13)
           for schedule in (charges, demands)):
        raise ValueError("Thermal buffer supply and demand must each cover the full simulation window")
    sizing = None
    publish = job.get("publishShortfall", False)
    if type(publish) is not bool:
        raise ValueError("publishShortfall must be boolean")
    shortfall = [] if publish else None
    if "sizing" in job:
        tank, rows, totals, sizing = size_buffer(job["sizing"], job["tank"], charges, demands, duration)
        if publish:
            tank = Buffer({**job["tank"], "capacityJPerK": tank.capacity})
            rows, totals = simulate(tank, charges, demands, duration, shortfall)
    else:
        rows, totals = simulate(tank, charges, demands, duration, shortfall)
    report = {"schema": "panai.thermal-buffer.v1", "bufferId": name, "startAt": charge["startAt"],
              "durationSeconds": duration, "initialK": initial, "finalK": tank.temperature,
              "capacityJPerK": tank.capacity, "totals": totals}
    if sizing is not None:
        report["sizing"] = sizing
    filename, csv_name = "thermal-buffer.json", "thermal-buffer.csv"
    Path(filename).write_text(json.dumps({**report, "intervals": rows}, allow_nan=False, separators=(",", ":")),
                              encoding="utf-8")
    with Path(csv_name).open("x", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    checkpoint_name = "thermal-buffer-checkpoint.json"
    next_at = (start + timedelta(seconds=duration)).isoformat().replace("+00:00", "Z")
    checkpoint = {"schema": "panai.thermal-buffer-checkpoint.v1", "bufferId": name, "modelSha256": tank.signature,
                  "nextAt": next_at, "temperatureK": tank.temperature}
    Path(checkpoint_name).write_text(json.dumps(checkpoint, allow_nan=False, separators=(",", ":")), encoding="utf-8")
    files = [request.name, filename, csv_name, checkpoint_name]
    if publish:
        shortfall_name = "thermal-buffer-shortfall.json"
        profile = {"schema": "panai.thermal-shortfall.v1", "bufferId": name, "startAt": charge["startAt"],
                   "durationSeconds": duration, "unservedDemandJ": totals["unservedDemandJ"], "segments": shortfall}
        Path(shortfall_name).write_text(json.dumps(profile, allow_nan=False, separators=(",", ":")), encoding="utf-8")
        files.append(shortfall_name)
    return {**report, "files": files}
