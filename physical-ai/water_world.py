"""Fixed-window co-simulation of a tank, an oxygen model and demand feedback."""
import csv
import hashlib
import json
import math
from pathlib import Path
import re
import runpy

tank_runtime = runpy.run_path(str(Path(__file__).with_name("physical_ai_tank_loop.py")))
water_runtime = runpy.run_path(str(Path(__file__).with_name("physical_ai_water.py")))
record, scalar, integer, unique_object = (tank_runtime[key] for key in ("record", "scalar", "integer", "unique_object"))
CHECKPOINT = "panai.water-world-checkpoint.v1"
OXYGEN_TOTALS = ("inflowOxygenG", "outflowOxygenG", "reaerationOxygenG", "consumedOxygenG", "unmetOxygenG")


class OxygenCell:
    def __init__(self, spec, state=None):
        self.volume = spec["volumeM3"]
        self.inlet = spec["inletOxygenMgL"]
        self.coefficient = spec["reaerationPerHour"]
        self.saturation = spec["saturationOxygenMgL"]
        if state is None:
            self.oxygen = scalar(spec["initialOxygenMgL"], 0, 50)
            self.initial_mass = self.volume * self.oxygen
            self.totals = dict.fromkeys(OXYGEN_TOTALS, 0.0)
        else:
            record(state, ("oxygenMgL", "initialOxygenG", "totals"))
            self.oxygen = scalar(state["oxygenMgL"], 0, 50)
            self.initial_mass = scalar(state["initialOxygenG"], 0, self.volume * 50)
            self.totals = {name: scalar(value, -1e15 if name == "reaerationOxygenG" else 0, 1e15)
                           for name, value in record(state["totals"], OXYGEN_TOTALS).items()}
        self.balance()

    def balance(self):
        totals = self.totals
        supply = self.initial_mass + totals["inflowOxygenG"] + totals["reaerationOxygenG"]
        remaining = self.volume * self.oxygen + totals["outflowOxygenG"] + totals["consumedOxygenG"]
        if not math.isclose(supply, remaining, rel_tol=1e-9, abs_tol=1e-7):
            raise ValueError("Pond oxygen mass balance did not close")
        return supply - remaining

    def step(self, hours, delivered, demand):
        flow = delivered / hours
        rate = flow / self.volume + self.coefficient
        source = (flow * self.inlet - demand) / self.volume + self.coefficient * self.saturation
        previous = self.oxygen
        result = water_runtime["advance"](previous, hours, rate, source)
        wet = hours
        if result <= 0 and source < 0:
            linear_crossing = -previous / source
            ratio = rate * linear_crossing
            wet = min(hours, math.log1p(ratio) / rate if ratio else linear_crossing)
        x = rate * wet
        if x < 1e-4:
            integrated = previous * wet + (source - rate * previous) * wet**2 * (0.5 - x/6 + x*x/24 - x**3/120)
        else:
            integral_exp = -math.expm1(-x) / rate
            integrated = previous * integral_exp + source * ((wet - integral_exp) / rate)
        demand_supplied_dry = flow * self.inlet + self.volume * self.coefficient * self.saturation
        dry = hours - wet
        self.oxygen = max(0, result)
        self.totals["inflowOxygenG"] += delivered * self.inlet
        self.totals["outflowOxygenG"] += flow * integrated
        self.totals["reaerationOxygenG"] += self.volume * self.coefficient * (self.saturation * hours - integrated)
        self.totals["consumedOxygenG"] += demand * wet + demand_supplied_dry * dry
        self.totals["unmetOxygenG"] += max(0, demand - demand_supplied_dry) * dry
        return self.balance()

    def checkpoint(self):
        return {"oxygenMgL": self.oxygen, "initialOxygenG": self.initial_mass, "totals": self.totals}


def run_job(_backend, _device, request):
    job = json.loads(request.read_bytes(), object_pairs_hook=unique_object)
    result = simulate(job, Path.cwd())
    result["files"].insert(0, request.name)
    return result


def simulate(job, output, power=None):
    record(job, ("schemaVersion", "tank", "pond", "controller", "stepSeconds", "periods"), ("checkpoint",))
    integer(job["schemaVersion"], 1, 1)
    dt = integer(job["stepSeconds"], 1, 3600)
    tank_request = record(job["tank"], ("tankId", "tank", "pump", "controller"), ("outlet", "initial", "startAt"))
    tank_model, tank_digest = tank_runtime["tank_model"](tank_request)
    pond = record(job["pond"], ("waterBodyId", "volumeM3", "inletOxygenMgL", "reaerationPerHour",
                               "saturationOxygenMgL"), ("initialOxygenMgL",))
    pond_id = pond["waterBodyId"]
    if not isinstance(pond_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", pond_id) or pond_id == tank_model["tankId"]:
        raise ValueError("Tank and pond must have distinct stable IDs")
    pond_model = {"waterBodyId": pond_id, "volumeM3": scalar(pond["volumeM3"], .01, 1e9),
                  "inletOxygenMgL": scalar(pond["inletOxygenMgL"], 0, 50),
                  "reaerationPerHour": scalar(pond["reaerationPerHour"], 0, 100),
                  "saturationOxygenMgL": scalar(pond["saturationOxygenMgL"], 0, 50)}
    control = record(job["controller"], ("boostBelowMgL", "returnAboveMgL", "normalDemandM3PerHour",
                                         "boostDemandM3PerHour"))
    low = scalar(control["boostBelowMgL"], 0, 50)
    high = scalar(control["returnAboveMgL"], low, 50)
    normal = scalar(control["normalDemandM3PerHour"], 0, 1e6)
    boost = scalar(control["boostDemandM3PerHour"], normal, 1e6)
    if high <= low or boost <= normal:
        raise ValueError("Feedback needs distinct oxygen thresholds and demand rates")
    model = {"tankSha256": tank_digest, "pond": pond_model, "controller": [low, high, normal, boost], "stepSeconds": dt}
    digest = hashlib.sha256(json.dumps(model, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    if "checkpoint" in job:
        if power is not None:
            raise ValueError("Powered water requires fresh hydraulic and battery initial states")
        if "initial" in tank_request or "initialOxygenMgL" in pond:
            raise ValueError("A world checkpoint replaces both initial states")
        saved = record(job["checkpoint"], ("schema", "modelSha256", "boosted", "tank", "pond"))
        if saved["schema"] != CHECKPOINT or saved["modelSha256"] != digest or type(saved["boosted"]) is not bool:
            raise ValueError("Checkpoint is incompatible with this world or communication step")
        tank_request = {**tank_request, "checkpoint": saved["tank"]}
        cell = OxygenCell(pond_model, saved["pond"])
        boosted = saved["boosted"]
    else:
        if "initial" not in tank_request or "initialOxygenMgL" not in pond:
            raise ValueError("Initial tank and oxygen states are required")
        cell = OxygenCell({**pond_model, "initialOxygenMgL": pond["initialOxygenMgL"]})
        boosted = False
    tank = tank_runtime["TankLoop"](tank_request, tank_model, tank_digest)
    periods = job["periods"]
    if not isinstance(periods, list) or not 1 <= len(periods) <= 256:
        raise ValueError("Expected 1 to 256 world periods")
    schedule = []
    steps = 0
    for period in periods:
        record(period, ("steps", "tankInflowM3PerHour", "pondDemandGPerHour"), ("valveOpenFraction",))
        count = integer(period["steps"], 1, 10000 - steps)
        steps += count
        inflow = scalar(period["tankInflowM3PerHour"], 0, 1e6)
        sink = scalar(period["pondDemandGPerHour"], 0, 1e9)
        if "valveOpenFraction" in period and tank_model["outletFlowM3PerHour"] is None:
            raise ValueError("A valve command requires a rated tank outlet")
        opening = scalar(period.get("valveOpenFraction", 1), 0, 1)
        schedule.append((count, inflow, sink, opening))
    if power is not None and (steps > 512 or steps * dt > 604800):
        raise ValueError("Powered water exceeds the 512-window or seven-day simulation budget")
    start = tank.elapsed
    initial_served = tank.totals["servedM3"]
    initial_pumped = tank.totals["pumpInM3"]
    initial_unmet = tank.totals["unmetM3"]
    window_energy = []
    min_oxygen = cell.oxygen
    delivery = 0.0
    with (output / "water-world-state.csv").open("x", encoding="utf-8", newline="") as stream, \
            (output / "water-world-exchange.jsonl").open("x", encoding="utf-8") as exchange:
        writer = csv.writer(stream)
        writer.writerow(["timeSeconds", "tankLevelM", "pumpOn", "pondOxygenMgL", "boosted", "energyKWh",
                         "tankBalanceErrorM3", "oxygenBalanceErrorG"])
        tank.switch_at(start)
        writer.writerow([start, tank.volume / tank.area, tank.on, cell.oxygen, boosted, tank.totals["energyKWh"],
                         tank.check_balance(), cell.balance()])
        for count, inflow, sink, opening in schedule:
            for _ in range(count):
                previous_oxygen = cell.oxygen
                if boosted and previous_oxygen >= high:
                    boosted = False
                elif not boosted and previous_oxygen <= low:
                    boosted = True
                demand = boost if boosted else normal
                outlet = tank_model["outletFlowM3PerHour"]
                allowed = min(demand, outlet * opening) if outlet is not None else demand
                at = tank.elapsed
                served = tank.totals["servedM3"]
                before_energy = tank.totals["energyKWh"]
                args = (dt, inflow / 3600, demand / 3600, allowed / 3600)
                if power is None:
                    water_error = tank.advance(*args)
                else:
                    tank, water_error, power_evidence = power.advance(tank, *args)
                window_energy.append(tank.totals["energyKWh"] - before_energy)
                supplied = tank.totals["servedM3"] - served
                oxygen_error = cell.step(dt / 3600, supplied, sink)
                min_oxygen = min(min_oxygen, cell.oxygen)
                delivery += supplied
                event = {"startSeconds": at, "endSeconds": tank.elapsed, "tankId": tank_model["tankId"],
                         "waterBodyId": pond_id, "pondOxygenAtStartMgL": previous_oxygen, "boosted": boosted,
                         "requestedM3": demand * dt / 3600, "deliveredM3": supplied}
                if power is not None:
                    event["powerSupply"] = power_evidence
                exchange.write(json.dumps(event, allow_nan=False) + "\n")
                writer.writerow([tank.elapsed, tank.volume / tank.area,
                                 tank.on and (power is None or not power.latched), cell.oxygen, boosted,
                                 tank.totals["energyKWh"], water_error, oxygen_error])
    if not math.isclose(delivery, tank.totals["servedM3"] - initial_served, rel_tol=1e-9, abs_tol=1e-8):
        raise RuntimeError("Tank-to-pond transfer volume did not close")
    files = ["water-world-state.csv", "water-world-exchange.jsonl"]
    if power is None:
        checkpoint = {"schema": CHECKPOINT, "modelSha256": digest, "boosted": boosted,
                      "tank": tank.checkpoint(), "pond": cell.checkpoint()}
        (output / "world-checkpoint.json").write_text(json.dumps(checkpoint, allow_nan=False) + "\n", encoding="utf-8")
        files.append("world-checkpoint.json")
    with (output / "pump-energy.json").open("x", encoding="utf-8") as stream:
        json.dump({"schema": "panai.pump-energy.v1", "tankId": tank_model["tankId"], "startSeconds": start,
                   "stepSeconds": dt, "windowEnergyKWh": window_energy}, stream,
                  allow_nan=False, separators=(",", ":"))
    files.append("pump-energy.json")
    return {"schemaVersion": 1, "modelSha256": digest, "tankId": tank_model["tankId"], "waterBodyId": pond_id,
            "startSeconds": start, "stopSeconds": tank.elapsed, "steps": steps, "boosted": boosted,
            "finalTankLevelM": tank.volume / tank.area, "finalPondOxygenMgL": cell.oxygen,
            "minimumPondOxygenMgL": min_oxygen,
            "deliveredM3": delivery, "energyKWh": tank.totals["energyKWh"],
            "pumpedM3": tank.totals["pumpInM3"] - initial_pumped,
            "unmetWaterM3": tank.totals["unmetM3"] - initial_unmet,
            "tankBalanceErrorM3": tank.check_balance(), "oxygenBalanceErrorG": cell.balance(),
            "exchangeMethod": "fixed-window-volume-average",
            "files": files}
