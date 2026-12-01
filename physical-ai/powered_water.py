"""Shared-window battery, pump and pond co-simulation."""
from ast import literal_eval
import json
import math
from pathlib import Path
import runpy

battery = runpy.run_path(str(Path(__file__).with_name("physical_ai_battery.py")))
water = runpy.run_path(str(Path(__file__).with_name("physical_ai_water_world.py")))
record, scalar, integer, unique_object = (
    water[name] for name in ("record", "scalar", "integer", "unique_object")
)
UNDERVOLTAGE = {"PanAI bus undervoltage", "Minimum voltage [V]"}


def is_initial_undervoltage(error):
    names, separator, _ = str(error).removeprefix("Events ").partition(" are non-positive at initial conditions")
    if not separator:
        return False
    try:
        result = literal_eval(names)
    except (SyntaxError, ValueError):
        return False
    return isinstance(result, list) and bool(result) and all(name in UNDERVOLTAGE for name in result)


class PowerSupply:
    def __init__(self, battery_spec, efficiency, cutoff):
        self.pack = battery["BatteryPack"](battery_spec, undervoltage=cutoff)
        self.efficiency = efficiency
        self.solution = None
        self.trip_time = None
        self.accepted_wh = []
        self.curtailed_wh = []

    @property
    def latched(self):
        return self.trip_time is not None

    def advance(self, tank, dt, inflow, requested, allowed):
        start = tank.elapsed
        trial = tank.fork()
        before = tank.totals["energyKWh"]
        balance = trial.advance(dt, inflow, requested, allowed)
        demand = (trial.totals["energyKWh"] - before) * 1000 / self.efficiency
        evidence = self.allocate(start, dt, demand)
        if evidence["decision"] == "accepted":
            tank = trial
        else:
            balance = tank.advance(dt, inflow, requested, allowed, powered=False)
        return tank, balance, evidence

    def allocate(self, start, dt, demand):
        decision = "isolated"
        evidence = {"batteryDemandWh": demand, "batterySuppliedWh": 0., "minimumTrialVoltageV": None}
        if not self.latched:
            try:
                sample = self.pack.step(self.solution, dt, demand * 3600 / dt, min(math.ceil(dt), 32))
            except self.pack.pybamm.SolverError as error:
                if not is_initial_undervoltage(error):
                    raise
                decision = "undervoltage-at-window-start"
                self.trip_time = start
            else:
                reason = sample.solution.termination
                evidence["minimumTrialVoltageV"] = float(sample.volts.min())
                if reason == "final time":
                    decision = "accepted"
                    self.solution = sample.solution
                    evidence["batterySuppliedWh"] = demand
                    self.accepted_wh.append(demand)
                elif reason.removeprefix("event: ") in UNDERVOLTAGE:
                    decision = "undervoltage-during-trial"
                    self.trip_time = start
                    evidence["trialVoltageEventSeconds"] = float(sample.times[-1])
                else:
                    raise RuntimeError(f"Unexpected battery event during water coupling: {reason}")
        if self.latched:
            self.curtailed_wh.append(demand)
        evidence.update(decision=decision, breakerLatched=self.latched)
        return evidence


def run_job(_backend, _device, request):
    job = record(json.loads(request.read_bytes(), object_pairs_hook=unique_object),
                 ("schemaVersion", "water", "battery", "busEfficiency", "disconnectBelowCellVoltageV"))
    integer(job["schemaVersion"], 1, 1)
    spec = record(job["battery"], battery["PACK_FIELDS"])
    efficiency = scalar(job["busEfficiency"], .01, 1)
    cutoff = scalar(job["disconnectBelowCellVoltageV"], 2.5, 4.2)
    supply = PowerSupply(spec, efficiency, cutoff)
    result = water["simulate"](job["water"], Path.cwd(), power=supply)
    accepted = math.fsum(supply.accepted_wh)
    pump_wh = result["energyKWh"] * 1000
    if not math.isclose(pump_wh, accepted * efficiency, abs_tol=1e-8, rel_tol=1e-10):
        raise RuntimeError("Electrical bus and hydraulic pump energy did not balance")
    result["powerSupply"] = {
        "batteryId": spec["batteryId"], "batteryModel": spec["model"], "parameterSet": spec["parameterSet"],
        "busEfficiency": efficiency, "disconnectBelowCellVoltageV": cutoff,
        "breakerLatched": supply.latched, "breakerOpenedAtSeconds": supply.trip_time,
        "batterySuppliedWh": accepted, "curtailedBatteryDemandWh": math.fsum(supply.curtailed_wh),
        "pumpConsumedWh": pump_wh, "busLossWh": accepted * (1 - efficiency),
        "method": "full-window-trial-with-latching-disconnect",
    }
    result["files"].insert(0, request.name)
    return result
