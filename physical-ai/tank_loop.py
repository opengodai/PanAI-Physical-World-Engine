"""Event-driven constant-area tank, hysteresis controller and pump energy."""
import csv
from copy import copy
from datetime import datetime, timedelta
import hashlib
import json
import math
from pathlib import Path
import re
import runpy

schema = runpy.run_path(str(Path(__file__).with_name("physical_ai_world.py")))
record, scalar, unique_object = (schema[name] for name in ("record", "scalar", "unique_object"))
TOTALS = ("naturalInM3", "pumpInM3", "servedM3", "unmetM3", "valveRestrictedM3", "overflowM3", "energyKWh")
CHECKPOINT = "panai.tank-checkpoint.v1"
DELIVERY = "panai.water-delivery.daily.v1"
SECONDS_PER_DAY = 86400


def integer(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"Expected an integer in [{low}, {high}]")
    return value


def tank_model(job):
    name = job["tankId"]
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", name):
        raise ValueError("Expected a stable tank ID")
    tank = record(job["tank"], ("areaM2", "maxLevelM"))
    pump = record(job["pump"], ("flowM3PerHour", "staticHeadM", "efficiency"))
    control = record(job["controller"], ("startAtOrBelowM", "stopAtOrAboveM"))
    area = scalar(tank["areaM2"], 0.01, 1e6)
    level = scalar(tank["maxLevelM"], 0.01, 300)
    lower = scalar(control["startAtOrBelowM"], 0, level)
    upper = scalar(control["stopAtOrAboveM"], lower, level)
    if upper - lower < 0.0001:
        raise ValueError("Pump thresholds need distinct levels")
    model = {"tankId": name, "areaM2": area, "maxLevelM": level, "lowerM": lower, "upperM": upper,
             "pumpFlowM3PerHour": scalar(pump["flowM3PerHour"], 0.001, 1e6),
             "staticHeadM": scalar(pump["staticHeadM"], 0, 1000),
             "efficiency": scalar(pump["efficiency"], .01, 1)}
    outlet = record(job["outlet"], ("ratedFlowM3PerHour",)) if "outlet" in job else None
    model["outletFlowM3PerHour"] = scalar(outlet["ratedFlowM3PerHour"], 0, 1e6) if outlet else None
    if "startAt" in job:
        stamp = job["startAt"]
        if not isinstance(stamp, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", stamp):
            raise ValueError("Expected startAt as a whole UTC second")
        datetime.fromisoformat(stamp)
        model["startAt"] = stamp
    digest = hashlib.sha256(json.dumps(model, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return model, digest


def read_job(path):
    job = record(json.loads(path.read_bytes(), object_pairs_hook=unique_object),
                 ("schemaVersion", "tankId", "tank", "pump", "controller", "stepSeconds", "periods"),
                 ("initial", "checkpoint", "outlet", "startAt"))
    integer(job["schemaVersion"], 1, 1)
    model, digest = tank_model(job)
    outlet_flow = model["outletFlowM3PerHour"]
    dt = integer(job["stepSeconds"], 1, 3600)
    periods = job["periods"]
    if not isinstance(periods, list) or not 1 <= len(periods) <= 256:
        raise ValueError("Expected 1 to 256 forcing periods")
    schedule = []
    steps = 0
    for period in periods:
        record(period, ("steps", "inflowM3PerHour", "demandM3PerHour"), ("valveOpenFraction",))
        count = integer(period["steps"], 1, 10000 - steps)
        steps += count
        requested = scalar(period["demandM3PerHour"], 0, 1e6) / 3600
        if "valveOpenFraction" in period and outlet_flow is None:
            raise ValueError("A valve command requires an outlet")
        opening = scalar(period.get("valveOpenFraction", 1), 0, 1)
        allowed = min(requested, outlet_flow * opening / 3600) if outlet_flow is not None else requested
        schedule.append((count, scalar(period["inflowM3PerHour"], 0, 1e6) / 3600, requested, allowed))
    if ("initial" in job) == ("checkpoint" in job):
        raise ValueError("Specify exactly one of initial or checkpoint")
    return job, model, digest, dt, steps, schedule


class TankLoop:
    def __init__(self, job, model, digest):
        self.model, self.digest = model, digest
        self.area = model["areaM2"]
        self.limit = model["maxLevelM"] * self.area
        self.lower = model["lowerM"] * self.area
        self.upper = model["upperM"] * self.area
        self.rated_flow = model["pumpFlowM3PerHour"] / 3600
        self.head = model["staticHeadM"]
        # Hydraulic power is rho*g*Q*H. Convert input energy from joules to kWh.
        self.energy_factor = 1000 * 9.80665 * self.rated_flow / model["efficiency"] / 3600000
        self.events = []
        self.daily = {}
        self.epoch = datetime.fromisoformat(model["startAt"]) if "startAt" in model else None
        self.day_offset = (self.epoch.hour * 60 + self.epoch.minute) * 60 + self.epoch.second if self.epoch else 0
        if "initial" in job:
            initial = record(job["initial"], ("levelM", "pumpOn"))
            self.volume = scalar(initial["levelM"], 0, model["maxLevelM"]) * self.area
            self.initial_volume = self.volume
            self.on = initial["pumpOn"]
            self.elapsed = self.switches = 0
            self.totals = dict.fromkeys(TOTALS, 0.0)
        else:
            state = record(job["checkpoint"], ("schema", "modelSha256", "elapsedSeconds", "volumeM3",
                                              "initialVolumeM3", "pumpOn", "switchCount", "totals"))
            if state["schema"] != CHECKPOINT or state["modelSha256"] != digest:
                raise ValueError("Checkpoint is incompatible with this tank, pump or controller")
            self.volume = scalar(state["volumeM3"], 0, self.limit)
            self.initial_volume = scalar(state["initialVolumeM3"], 0, self.limit)
            self.on = state["pumpOn"]
            self.elapsed = integer(state["elapsedSeconds"], 0, 10**12)
            self.switches = integer(state["switchCount"], 0, 10**9)
            self.totals = {k: scalar(v, 0, 1e15) for k, v in record(state["totals"], TOTALS).items()}
        if type(self.on) is not bool:
            raise ValueError("pumpOn must be boolean")
        self.check_balance()

    def check_balance(self):
        totals = self.totals
        available = self.initial_volume + totals["naturalInM3"] + totals["pumpInM3"]
        spent = self.volume + totals["servedM3"] + totals["overflowM3"]
        if not math.isclose(available, spent, rel_tol=1e-9, abs_tol=1e-8):
            raise ValueError("Tank volume balance did not close")
        return available - spent

    def switch_at(self, time):
        if (self.on and self.volume >= self.upper) or (not self.on and self.volume <= self.lower):
            self.on = not self.on
            self.switches += 1
            self.events.append({"timeSeconds": time, "pumpOn": self.on, "levelM": self.volume / self.area})
            if len(self.events) > 100000:
                raise ValueError("Pump switching limit exceeded")

    def record_delivery(self, start, duration, rate):
        if self.epoch is None or rate == 0:
            return
        shifted = start + self.day_offset
        day = int(shifted // SECONDS_PER_DAY)
        before_midnight = min(duration, (day + 1) * SECONDS_PER_DAY - shifted)
        if before_midnight:
            self.daily[day] = self.daily.get(day, 0.0) + rate * before_midnight
        if duration > before_midnight:
            self.daily[day + 1] = self.daily.get(day + 1, 0.0) + rate * (duration - before_midnight)

    def delivery(self, start):
        return {"schema": DELIVERY, "tankId": self.model["tankId"], "modelSha256": self.digest,
                "startAt": self.model["startAt"], "startSeconds": start, "stopSeconds": self.elapsed,
                "daily": [{"date": (self.epoch.date() + timedelta(days=day)).isoformat(), "volumeM3": volume}
                          for day, volume in sorted(self.daily.items())]}

    def fork(self):
        trial = copy(self)
        trial.totals = self.totals.copy()
        trial.events = self.events.copy()
        trial.daily = self.daily.copy()
        return trial

    def advance(self, dt, inflow, requested, allowed, *, powered=True):
        remaining = float(dt)
        self.switch_at(self.elapsed)
        while remaining > 0:
            pumped = self.rated_flow if self.on and powered else 0.0
            net = inflow + pumped - allowed
            served, overflow = allowed, 0.0
            if self.volume == 0 and net < 0:
                served, net = inflow + pumped, 0.0
            if self.volume == self.limit and net > 0:
                overflow, net = net, 0.0
            bound = (self.upper if self.on else self.limit) if net > 0 else (0.0 if self.on else self.lower)
            hit = (bound - self.volume) / net if net else math.inf
            duration = min(hit, remaining)
            if duration <= 0:
                raise RuntimeError("Tank event did not advance")
            old = self.volume
            self.volume = bound if hit <= remaining else old + net * duration
            totals = self.totals
            totals["naturalInM3"] += inflow * duration
            totals["pumpInM3"] += pumped * duration
            totals["servedM3"] += served * duration
            self.record_delivery(self.elapsed + (dt - remaining), duration, served)
            totals["unmetM3"] += max(0, requested - served) * duration
            totals["valveRestrictedM3"] += (requested - allowed) * duration
            totals["overflowM3"] += overflow * duration
            if pumped:
                totals["energyKWh"] += self.energy_factor * (self.head + (old + self.volume) / (2 * self.area)) * duration
            remaining -= duration
            self.switch_at(self.elapsed + dt - remaining)
        self.elapsed += dt
        return self.check_balance()

    def checkpoint(self):
        return {"schema": CHECKPOINT, "modelSha256": self.digest, "elapsedSeconds": self.elapsed,
                "volumeM3": self.volume, "initialVolumeM3": self.initial_volume, "pumpOn": self.on,
                "switchCount": self.switches, "totals": self.totals}

    def row(self, balance):
        level = self.volume / self.area
        rate = self.model["pumpFlowM3PerHour"] if self.on else 0.0
        power = 3600 * self.energy_factor * (self.head + level) if self.on else 0.0
        return [self.elapsed, level, self.volume, self.on, rate, power,
                *(self.totals[name] for name in TOTALS), balance]


def run_job(_backend, _device, request):
    job, model, digest, dt, steps, schedule = read_job(request)
    loop = TankLoop(job, model, digest)
    start = loop.elapsed
    if loop.epoch is not None:
        try:
            loop.epoch + timedelta(seconds=start + steps * dt)
        except OverflowError as error:
            raise ValueError("Tank schedule extends beyond the supported calendar") from error
    initial_served = loop.totals["servedM3"]
    with Path("tank-state.csv").open("x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["timeSeconds", "levelM", "volumeM3", "pumpOn", "pumpFlowM3PerHour", "pumpPowerKW",
                         *TOTALS, "balanceErrorM3"])
        loop.switch_at(start)
        writer.writerow(loop.row(loop.check_balance()))
        for length, inflow, demand, allowed in schedule:
            for _ in range(length):
                writer.writerow(loop.row(loop.advance(dt, inflow, demand, allowed)))
    with Path("tank-events.jsonl").open("x", encoding="utf-8") as stream:
        for event in loop.events:
            stream.write(json.dumps(event, allow_nan=False) + "\n")
    Path("tank-checkpoint.json").write_text(json.dumps(loop.checkpoint(), allow_nan=False) + "\n", encoding="utf-8")
    files = [request.name, "tank-state.csv", "tank-events.jsonl", "tank-checkpoint.json"]
    if loop.epoch is not None:
        total = loop.totals["servedM3"] - initial_served
        if not math.isclose(math.fsum(loop.daily.values()), total, rel_tol=1e-9, abs_tol=1e-8):
            raise RuntimeError("Daily delivery volume did not close")
        Path("tank-delivery.json").write_text(json.dumps(loop.delivery(start), allow_nan=False) + "\n", encoding="utf-8")
        files.append("tank-delivery.json")
    return {"schemaVersion": 1, "tankId": model["tankId"], "modelSha256": digest,
            "steps": steps, "startSeconds": start, "stopSeconds": loop.elapsed,
            "finalLevelM": loop.volume / loop.area, "pumpOn": loop.on, "switchCount": loop.switches,
            "balanceErrorM3": loop.check_balance(), **loop.totals,
            "files": files}
