"""Single quay crane with power-limited hoisting and bounded call windows."""

import csv
import json
import math
from pathlib import Path
import runpy
from typing import NamedTuple


grid = runpy.run_path(str(Path(__file__).with_name("physical_ai_power_grid.py")))
identifier, interval_clock, record, scalar, unique_object = (
    grid[name] for name in ("identifier", "interval_clock", "record", "scalar", "unique_object"))
GRAVITY = 9.80665


def integer(value, lower, upper):
    if type(value) is not int or not lower <= value <= upper:
        raise ValueError("Expected a bounded integer crane input")
    return value


class Call(NamedTuple):
    name: str
    start: float | None
    end: float
    cargo_g: int
    moves: int


class Slice(NamedTuple):
    phase: str
    start: float
    duration: float
    progress: float
    grid_kw: float
    load_kw: float
    regenerated_kw: float
    reused_kw: float
    charge_kw: float
    discharge_kw: float
    stored_kwh: float


class DcStorage:
    def __init__(self, spec):
        record(spec, ("capacityKWh", "initialKWh", "maximumChargeKW", "maximumDischargeKW",
                      "chargeEfficiency", "dischargeEfficiency"))
        self.capacity = scalar(spec["capacityKWh"], .001, 1e5)
        self.initial = scalar(spec["initialKWh"], 0, self.capacity)
        self.charge_limit = scalar(spec["maximumChargeKW"], 0, 1e6)
        self.discharge_limit = scalar(spec["maximumDischargeKW"], 0, 1e6)
        self.charge_efficiency = scalar(spec["chargeEfficiency"], .01, 1)
        self.discharge_efficiency = scalar(spec["dischargeEfficiency"], .01, 1)


class Crane:
    def __init__(self, config):
        record(config, ("maximumPayloadKg", "liftHeightM", "maximumHoistMps", "loweringMps", "hoistEfficiency",
                        "regenerationEfficiency", "auxiliaryKW", "travelSeconds", "travelKW", "returnSeconds", "returnKW"),
               ("dcStorage",))
        self.payload = scalar(config["maximumPayloadKg"], 1, 500000)
        self.height = scalar(config["liftHeightM"], .01, 300)
        self.hoist = scalar(config["maximumHoistMps"], .001, 10)
        self.lower = scalar(config["loweringMps"], .001, 10)
        self.efficiency = scalar(config["hoistEfficiency"], .01, 1)
        self.regeneration = scalar(config["regenerationEfficiency"], 0, 1)
        self.auxiliary = scalar(config["auxiliaryKW"], 0, 100000)
        self.travel = scalar(config["travelSeconds"], .01, 3600)
        self.travel_kw = scalar(config["travelKW"], 0, 100000)
        self.return_time = scalar(config["returnSeconds"], .01, 3600)
        self.return_kw = scalar(config["returnKW"], 0, 100000)
        self.store = DcStorage(config["dcStorage"]) if "dcStorage" in config else None

    def reservation_kw(self, payload_kg):
        lift_kw = payload_kg * GRAVITY * self.hoist / (1000 * self.efficiency)
        return self.auxiliary + max(lift_kw, self.travel_kw, self.return_kw)

    def command(self, phase, mass_kg, cap):
        # Return movement per second, grid draw, internal demand, regeneration and on-crane reuse.
        if phase == "hoist":
            force_kw_per_mps = mass_kg * GRAVITY / (1000 * self.efficiency)
            speed = min(self.hoist, max(0., cap - self.auxiliary) / force_kw_per_mps)
            if speed > 0:
                draw = min(cap, self.auxiliary + force_kw_per_mps * speed)
                return speed, draw, draw, 0., 0.
        elif phase == "lower":
            generated = mass_kg * GRAVITY * self.lower * self.regeneration / 1000
            used = min(self.auxiliary, generated)
            draw = self.auxiliary - used
            if draw <= cap:
                return self.lower, draw, self.auxiliary, generated, used
        else:
            draw = self.auxiliary + (self.travel_kw if phase == "travel" else self.return_kw)
            if draw <= cap:
                return 1., draw, draw, 0., 0.
        standby = min(self.auxiliary, cap)
        return 0., standby, standby, 0., 0.

    def cycle(self, mass_g, start, end, caps, step, stored=0., boost_hoist=True):
        mass = mass_g / 1000
        time = start
        trajectory = []
        landed = None
        for phase, extent in (("hoist", self.height), ("travel", self.travel),
                              ("lower", self.height), ("return", self.return_time)):
            remaining = extent
            while remaining > 1e-9:
                if time >= end:
                    return None
                slot = int(time // step)
                boundary = min(end, (slot + 1) * step)
                cap = caps[slot]
                buffer_kw = 0.
                if self.store and stored > 1e-12 and (phase != "hoist" or boost_hoist or cap <= self.auxiliary):
                    buffer_kw = self.store.discharge_limit
                progress, demand, load_kw, regen, reused = self.command(phase, mass, cap + buffer_kw)
                if not progress:
                    demand = load_kw = min(cap, self.auxiliary)
                grid_kw = min(demand, cap)
                discharge = max(0., demand - grid_kw)
                charge = 0.
                if self.store and stored < self.store.capacity - 1e-12:
                    charge = min(self.store.charge_limit, max(0., regen - reused))
                duration = min(boundary - time, remaining / progress) if progress else boundary - time
                if self.store and discharge:
                    seconds_to_empty = 3600 * stored * self.store.discharge_efficiency / discharge
                    if seconds_to_empty <= duration:
                        duration, stored = seconds_to_empty, 0.
                    else:
                        stored -= discharge * duration / (3600 * self.store.discharge_efficiency)
                elif self.store and charge:
                    seconds_to_full = 3600 * (self.store.capacity - stored) / (charge * self.store.charge_efficiency)
                    if seconds_to_full <= duration:
                        duration, stored = seconds_to_full, self.store.capacity
                    else:
                        stored += charge * duration * self.store.charge_efficiency / 3600
                travelled = min(remaining, duration * progress)
                trajectory.append(Slice(phase if progress else "hold", time, duration, travelled,
                                        grid_kw, load_kw, regen, reused, charge, discharge, stored))
                time = boundary if duration == boundary - time else time + duration
                remaining -= travelled
            if phase == "lower":
                landed = time
        return time, landed, trajectory, stored


def load_calls(service, expected_moves, crane, horizon):
    record(service, ("maneuverMs", "calls"))
    delay = integer(service["maneuverMs"], 0, horizon)
    source = service["calls"]
    if not isinstance(source, list) or not 1 <= len(source) <= 512 or not isinstance(expected_moves, dict):
        raise ValueError("Crane work requires berth calls and a move count per call")
    output, names = [], set()
    for row in source:
        record(row, ("jobId", "arrivalMs", "massGrams", "startedMs", "finishedMs"))
        name = identifier(row["jobId"])
        if name in names or name not in expected_moves:
            raise ValueError("Crane calls and move counts must match one-to-one")
        names.add(name)
        arrival = integer(row["arrivalMs"], 0, horizon)
        mass = integer(row["massGrams"], 1, 10**12)
        moves = integer(expected_moves[name], 1, 10000)
        if math.ceil(mass / moves) / 1000 > crane.payload or moves > mass:
            raise ValueError("A planned lift exceeds its rated payload or lacks positive cargo mass")
        starts, ends = row["startedMs"], row["finishedMs"]
        if starts is None:
            if ends is not None:
                raise ValueError("A berth call cannot finish before it begins")
            output.append(Call(name, None, 0., mass, moves))
            continue
        begin = integer(starts, arrival, horizon)
        end = horizon if ends is None else integer(ends, begin + 1, horizon)
        output.append(Call(name, min(end, begin + delay) / 1000, end / 1000, mass, moves))
    if names != expected_moves.keys() or sum(row.moves for row in output) > 20000:
        raise ValueError("Crane inputs must cover all calls and at most 20000 lifts")
    return sorted(output, key=lambda row: (row.start is None, row.start, row.name))


def crane_reservations(calls, crane, step, steps):
    peaks = [0.] * steps
    for call in calls:
        if call.start is None or call.start >= call.end:
            continue
        peak = crane.reservation_kw(math.ceil(call.cargo_g / call.moves) / 1000)
        if peak > 1e6:
            raise ValueError("Crane reservation exceeds the power dispatch contract")
        for index in range(int(call.start // step), math.ceil(call.end / step)):
            peaks[index] = max(peaks[index], peak)
    return peaks


def execute_calls(calls, crane, caps, step):
    timeline = "quay-crane-timeline.csv"
    reports, grid_energy = [], [0.] * len(caps)
    crane_free = 0.
    regenerated = reused = internal = hoisted = lowered = 0.
    charge_input = dc_output = 0.
    stored = initial_storage = crane.store.initial if crane.store else 0.
    with Path(timeline).open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        storage_columns = ("dcChargeKW", "dcDischargeKW", "storedKWhAfter") if crane.store else ()
        writer.writerow(("jobId", "move", "cargoMassGrams", "phase", "startSeconds", "durationSeconds",
                         "phaseProgress", "gridKW", "loadKW", "regeneratedKW", "reusedKW", *storage_columns))
        for call in calls:
            moved = completed = 0
            last = None
            whole, extra = divmod(call.cargo_g, call.moves)
            if call.start is not None:
                clock = max(crane_free, call.start)
                for move in range(call.moves):
                    mass = whole + (move < extra)
                    result = crane.cycle(mass, clock, call.end, caps, step, stored)
                    if result is None and crane.store and stored > 1e-12:
                        # Try retaining stored energy for motions that the feeder cannot power alone.
                        result = crane.cycle(mass, clock, call.end, caps, step, stored, boost_hoist=False)
                    if result is None:
                        break
                    clock, last, segments, stored = result
                    completed += 1
                    moved += mass
                    mechanical = mass / 1000 * GRAVITY * crane.height / 3600000
                    hoisted += mechanical
                    lowered += mechanical
                    for part in segments:
                        hours = part.duration / 3600
                        grid_energy[int(part.start // step)] += part.grid_kw * hours
                        internal += part.load_kw * hours
                        regenerated += part.regenerated_kw * hours
                        reused += part.reused_kw * hours
                        charge_input += part.charge_kw * hours
                        dc_output += part.discharge_kw * hours
                        writer.writerow((call.name, move + 1, mass, *(part if crane.store else part[:8])))
                    crane_free = clock
            reports.append({"jobId": call.name, "plannedMoves": call.moves, "completedMoves": completed,
                            "movedMassGrams": moved, "remainingMassGrams": call.cargo_g - moved,
                            "lastCargoLandingMs": math.ceil(last * 1000) if last is not None else None})
    energy = math.fsum(grid_energy)
    supplied = math.fsum((energy, reused, dc_output))
    if not math.isclose(supplied, internal, rel_tol=1e-10, abs_tol=1e-8):
        raise ValueError("Crane electrical work and recovery did not close")
    storage = {}
    if crane.store:
        charge = charge_input * crane.store.charge_efficiency
        discharged = dc_output / crane.store.discharge_efficiency
        residual = math.fsum((initial_storage, charge, -discharged, -stored))
        if (not math.isclose(initial_storage + charge, discharged + stored, rel_tol=1e-10, abs_tol=1e-8) or
                regenerated + 1e-8 < reused + charge_input):
            raise ValueError("Crane DC storage and regenerative energy did not close")
        storage["dcStorage"] = {"initialKWh": initial_storage, "finalKWh": stored, "capacityKWh": crane.store.capacity,
                                "chargeInputKWh": charge_input, "dischargeOutputKWh": dc_output,
                                "conversionLossKWh": charge_input - charge + discharged - dc_output,
                                "balanceResidualKWh": residual}
    return reports, grid_energy, {"gridKWh": energy, "internalDemandKWh": internal, "hoistMechanicalKWh": hoisted,
        "loweringMechanicalKWh": lowered, "regeneratedKWh": regenerated, "reusedKWh": reused,
        "dissipatedRegenerationKWh": max(0., regenerated - reused - charge_input),
        "energyResidualKWh": supplied - internal, **storage}


def run_job(_backend, _device, request):
    job = record(json.loads(request.read_bytes(), object_pairs_hook=unique_object),
                 ("schemaVersion", "craneId", "facilityId", "stationId", "destinationFacilityId", "startAt",
                  "stepSeconds", "steps", "equipment", "moveCounts", "service"),
                 ("availableGridW",))
    integer(job["schemaVersion"], 1, 1)
    crane_id = identifier(job["craneId"])
    facility, station, destination = (identifier(job[key]) for key in ("facilityId", "stationId", "destinationFacilityId"))
    stamps, hours = interval_clock(job)
    steps, step = len(stamps), job["stepSeconds"]
    crane = Crane(job["equipment"])
    calls = load_calls(job["service"], job["moveCounts"], crane, steps * step * 1000)
    reservation = crane_reservations(calls, crane, step, steps)
    caps = reservation
    if "availableGridW" in job:
        values = job["availableGridW"]
        if not isinstance(values, list) or len(values) != steps:
            raise ValueError("Crane supply must cover every original electrical interval")
        caps = [scalar(value, 0, 1e9) / 1000 for value in values]
    reports, energy, metrics = execute_calls(calls, crane, caps, step)
    if any(used > cap * hours + 1e-8 for used, cap in zip(energy, caps, strict=True)):
        raise ValueError("Crane exceeded its electrical supply budget")
    summary = {"schema": "panai.quay-crane-result.v1", "craneId": crane_id, "facilityId": facility, "stationId": station,
               "startAt": job["startAt"], "calls": reports, **metrics}
    cargo = {"schema": "panai.quay-crane-cargo.v1", "craneId": crane_id, "startAt": job["startAt"],
             "destinationFacilityId": destination,
             "horizonMs": steps * step * 1000, "cargo": [
                 {"jobId": row["jobId"], "facilityId": destination, "massGrams": row["movedMassGrams"],
                  "arrivalMs": row["lastCargoLandingMs"]} for row in reports if row["movedMassGrams"] > 0]}
    load = {"schema": "panai.electrical-load.v1", "sourceId": crane_id,
            "startAt": job["startAt"], "horizonSeconds": steps * step}
    report, release, mean = "quay-crane-summary.json", "quay-crane-cargo.json", "quay-crane-load.json"
    observed = {**load, "sourceKind": "quay-crane", "energyWh": metrics["gridKWh"] * 1000,
                "intervals": [[index * step, step, used / hours * 1000] for index, used in enumerate(energy)]}
    for filename, contents in ((report, summary), (release, cargo), (mean, observed)):
        Path(filename).write_text(json.dumps(contents, separators=(",", ":"), allow_nan=False), encoding="utf-8")
    files = [request.name, report, release, mean, "quay-crane-timeline.csv"]
    if "availableGridW" not in job:
        filename = "quay-crane-reservation.json"
        reserve = {**load, "sourceKind": "quay-crane-reservation", "energyWh": math.fsum(reservation) * hours * 1000,
                   "intervals": [[index * step, step, value * 1000] for index, value in enumerate(reservation)]}
        Path(filename).write_text(json.dumps(reserve, allow_nan=False, separators=(",", ":")), encoding="utf-8")
        files.append(filename)
    return {**summary, "files": files}
