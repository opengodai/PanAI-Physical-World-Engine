"""Electrical window adapters for declared tank and PyBaMM participants."""

import math
from pathlib import Path
import runpy


powered = runpy.run_path(str(Path(__file__).with_name("physical_ai_powered_water.py")))
PowerSupply = powered["PowerSupply"]
record, scalar, integer = (powered[name] for name in ("record", "scalar", "integer"))
graph = pair["runtime"]
TankParticipant = pair["TankParticipant"]


class ElectricTank(TankParticipant):
    inputs = graph["ADAPTERS"]["electric-tank"].inputs
    outputs = graph["ADAPTERS"]["electric-tank"].outputs

    def __init__(self, request, model, digest, efficiency, *, controlled=False):
        super().__init__(request, model, digest)
        self.efficiency = efficiency
        if controlled:
            self.inputs = graph["ADAPTERS"]["controlled-electric-tank"].inputs

    def propose(self, _start, width, inputs, forcing):
        trial = self.model.fork()
        previous = trial.totals["energyKWh"]
        trial.advance(width, *forcing, powered=inputs.get("enable", True))
        demand = (trial.totals["energyKWh"] - previous) * 1000 / self.efficiency
        return {"demand": {"requestedWh": demand, "meanPowerW": demand * 3600 / width}}

    def advance(self, start, width, inputs, forcing):
        energized = inputs.get("enable", True) and inputs["supply"]["energized"]
        diagnostics, balances = super().advance(start, width, {"enable": energized}, forcing)
        consumed = diagnostics["pumpEnergyKWh"] * 1000
        diagnostics.update(pumpConsumedWh=consumed, busLossWh=consumed * (1 / self.efficiency - 1),
                           pumpEnergized=energized)
        return diagnostics, balances


class BatteryParticipant:
    inputs = graph["ADAPTERS"]["battery"].inputs
    outputs = graph["ADAPTERS"]["battery"].outputs

    def __init__(self, spec, cutoff, step, *, localize=False):
        self.spec = record(spec, powered["battery"]["PACK_FIELDS"])
        self.cutoff = scalar(cutoff, 2.5, 4.2)
        self.step = step
        self.supply = PowerSupply(self.spec, 1., self.cutoff)
        self.elapsed = 0
        self.localize = localize
        self.history = []

    def observe(self):
        return {}

    def capture(self, _stack):
        supply = self.supply
        return (supply, supply.solution, supply.trip_time, len(supply.accepted_wh),
                len(supply.curtailed_wh), self.elapsed, self.history, len(self.history))

    def restore(self, snapshot):
        self.supply, solution, trip, accepted, curtailed, self.elapsed, self.history, history = snapshot
        self.supply.solution, self.supply.trip_time = solution, trip
        del self.supply.accepted_wh[accepted:]
        del self.supply.curtailed_wh[curtailed:]
        del self.history[history:]

    def checkpoint(self):
        if self.localize:
            boundary = round(self.elapsed)
            if not math.isclose(self.elapsed, boundary, rel_tol=0., abs_tol=1e-8):
                raise ValueError("Battery checkpoints require a nominal boundary")
            return {"encoding": "pybamm-replay-v2", "elapsedSeconds": boundary,
                    "history": self.history, "tripSeconds": self.supply.trip_time}
        return {"encoding": "pybamm-replay-v1", "elapsedSeconds": self.elapsed,
                "acceptedWh": self.supply.accepted_wh, "tripSeconds": self.supply.trip_time}

    def restore_checkpoint(self, state, elapsed):
        if self.localize:
            return self.restore_event_checkpoint(state, elapsed)
        record(state, ("encoding", "elapsedSeconds", "acceptedWh", "tripSeconds"))
        if state["encoding"] != "pybamm-replay-v1" or type(state["elapsedSeconds"]) is not int or state["elapsedSeconds"] != elapsed:
            raise ValueError("Battery checkpoint differs from the declared clock or encoding")
        integer(elapsed, 0, min(512 * self.step, 604800))
        trip = state["tripSeconds"]
        active = elapsed if trip is None else integer(trip, 0, elapsed - self.step)
        accepted = state["acceptedWh"]
        if (active % self.step or elapsed % self.step or not isinstance(accepted, list)
                or len(accepted) != active // self.step):
            raise ValueError("Battery replay checkpoint does not cover its energized history")
        replacement = PowerSupply(self.spec, 1., self.cutoff)
        for index, energy in enumerate(accepted):
            energy = scalar(energy, 0, 1e12)
            replay = replacement.allocate(index * self.step, self.step, energy)
            if replay["decision"] != "accepted" or not math.isclose(
                    replay["batterySuppliedWh"], energy, rel_tol=1e-12, abs_tol=1e-10):
                raise ValueError("Battery checkpoint history could not be replayed to its recorded boundary")
        replacement.trip_time = trip
        self.supply, self.elapsed = replacement, elapsed

    def restore_event_checkpoint(self, state, elapsed):
        record(state, ("encoding", "elapsedSeconds", "history", "tripSeconds"))
        if state["encoding"] != "pybamm-replay-v2" or type(state["elapsedSeconds"]) is not int or state["elapsedSeconds"] != elapsed:
            raise ValueError("Event-aligned battery checkpoint has an incompatible clock or encoding")
        integer(elapsed, 0, min(512 * self.step, 604800))
        trip = state["tripSeconds"]
        active = elapsed if trip is None else scalar(trip, 0, elapsed)
        if trip is not None and trip >= elapsed:
            raise ValueError("Archived cutoff must precede the end of the checkpoint window")
        trail = state["history"]
        if not isinstance(trail, list) or len(trail) > 520 or elapsed % self.step:
            raise ValueError("Invalid event-aligned battery replay budget or clock")
        history = []
        for item in trail:
            if not isinstance(item, list) or len(item) != 2:
                raise ValueError("Battery replay entries require a duration and energy")
            history.append([scalar(item[0], 1e-9, self.step), scalar(item[1], 0., 1e12)])
        if not math.isclose(math.fsum(width for width, _ in history), active, rel_tol=0., abs_tol=1e-7):
            raise ValueError("Battery replay history does not reach the recorded event boundary")
        replacement = PowerSupply(self.spec, 1., self.cutoff)
        clock = 0.
        for width, energy in history:
            result = replacement.allocate(clock, width, energy)
            if result["decision"] != "accepted":
                raise ValueError("Event-aligned battery replay failed before the recorded boundary")
            clock += width
        replacement.trip_time = trip
        self.supply, self.elapsed, self.history = replacement, elapsed, history

    def allocate(self, start, width, inputs, _forcing):
        demand = inputs["demand"]["requestedWh"]
        evidence = self.supply.allocate(start, width, demand)
        supply = evidence["batterySuppliedWh"]
        event = None
        if evidence["decision"].startswith("undervoltage"):
            event = {"type": "undervoltage", "effectiveSeconds": self.supply.trip_time,
                     "trialSeconds": evidence.get("trialVoltageEventSeconds", start)}
        allocation = {"suppliedWh": supply, "unservedWh": demand - supply,
                      "meanSuppliedPowerW": supply * 3600 / width,
                      "energized": evidence["decision"] == "accepted", "undervoltage": event, **evidence}
        if self.localize:
            if event is not None:
                allocation["events"] = [{"type": "undervoltage", "trialSeconds": event["trialSeconds"]}]
            elif allocation["energized"]:
                self.history.append([width, demand])
        return {"supply": allocation}

    def apply_event(self, event):
        if event["type"] != "undervoltage" or self.supply.latched or not math.isclose(
                event["effectiveSeconds"], self.elapsed, rel_tol=0., abs_tol=1e-8):
            raise ValueError("Undervoltage event does not match the live battery boundary")
        self.supply.trip_time = event["effectiveSeconds"]

    def advance(self, start, width, _inputs, _forcing):
        self.elapsed = start + width
        return {"breakerLatched": self.supply.latched, "tripSeconds": self.supply.trip_time}, ()
