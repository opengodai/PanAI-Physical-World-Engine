"""Run an equivalent battery pack through native PyBaMM cell dynamics."""
from ast import literal_eval
import csv
import json
import math
import os
from pathlib import Path
import re
import runpy
from typing import NamedTuple

validation = runpy.run_path(str(Path(__file__).with_name("physical_ai_tank_loop.py")))
record, scalar, integer, unique_object = (
    validation[name] for name in ("record", "scalar", "integer", "unique_object")
)


PACK_FIELDS = ("batteryId", "model", "parameterSet", "seriesCells", "parallelCells", "initialSoc", "temperatureK")


def pack_settings(job):
    name = job["batteryId"]
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", name):
        raise ValueError("Expected a stable battery ID")
    if job["model"] not in ("SPM", "SPMe") or job["parameterSet"] != "Chen2020":
        raise ValueError("Choose SPM or SPMe with the bundled Chen2020 parameters")
    series = integer(job["seriesCells"], 1, 256)
    parallel = integer(job["parallelCells"], 1, 256)
    initial = scalar(job["initialSoc"], 0, 1)
    temperature = scalar(job["temperatureK"], 273.15, 318.15)
    return series, parallel, initial, temperature


def load_plan(job):
    record(job, ("schemaVersion", *PACK_FIELDS, "sampleSeconds", "periods"), ("minimumPackVoltageV",))
    integer(job["schemaVersion"], 1, 1)
    series, parallel, _, _ = pack_settings(job)
    interval = scalar(job["sampleSeconds"], .1, 3600)
    if not isinstance(job["periods"], list) or not 1 <= len(job["periods"]) <= 128:
        raise ValueError("Expected 1 to 128 battery load periods")
    schedule = []
    for phase in job["periods"]:
        record(phase, ("durationSeconds", "powerW"))
        duration = scalar(phase["durationSeconds"], .1, 604800)
        watts = scalar(phase["powerW"], -25 * series * parallel, 25 * series * parallel)
        schedule.append((duration, watts, math.ceil(duration / interval)))
    if sum(item[0] for item in schedule) > 604800 or sum(item[2] + 1 for item in schedule) > 10000:
        raise ValueError("Battery schedule exceeds the duration or sample budget")
    return schedule


class PackSample(NamedTuple):
    solution: object
    times: object
    volts: object
    amps: object
    power: object
    charge: object


class BatteryPack:
    def __init__(self, job, undervoltage=None):
        os.environ["PYBAMM_DISABLE_TELEMETRY"] = "true"
        import pybamm
        pybamm.set_logging_level("ERROR")
        self.pybamm = pybamm
        self.series, self.parallel, self.initial, self.temperature = pack_settings(job)
        kind = pybamm.lithium_ion.SPM if job["model"] == "SPM" else pybamm.lithium_ion.SPMe
        model = kind(options={"operating mode": "power", "thermal": "isothermal"})
        if undervoltage is not None:
            model.events.append(pybamm.Event("PanAI bus undervoltage", model.variables["Voltage [V]"] - undervoltage))
        parameters = pybamm.ParameterValues(job["parameterSet"])
        parameters.update({"Power function [W]": pybamm.InputParameter("cellPowerW"),
                           "Ambient temperature [K]": self.temperature, "Initial temperature [K]": self.temperature},
                          check_already_exists=False)
        self.nominal_capacity = float(parameters["Nominal cell capacity [A.h]"]) * self.parallel
        self.solver = pybamm.IDAKLUSolver(rtol=1e-7, atol=1e-9, options={"num_threads": 1})
        simulation = pybamm.Simulation(model, parameter_values=parameters, solver=self.solver)
        simulation.build(initial_soc=self.initial)
        self.model = simulation.built_model

    def step(self, previous, duration, watts, count):
        import numpy as np
        cell_power = scalar(watts / (self.series * self.parallel), -25, 25)
        start = float(previous.t[-1]) if previous is not None else 0.
        solution = self.solver.step(previous, self.model, duration, t_interp=np.linspace(0, duration, count + 1),
                                    inputs={"cellPowerW": cell_power}, save=False)
        times = solution.t
        volts = np.asarray(solution["Voltage [V]"].entries) * self.series
        amps = np.asarray(solution["Current [A]"].entries) * self.parallel
        power = volts * amps
        charge = np.asarray(solution["Discharge capacity [A.h]"].entries) * self.parallel
        elapsed = float(times[-1]) - start
        if (not all(np.isfinite(column).all() for column in (times, volts, amps, power, charge)) or
                len(times) < 2 or np.any(np.diff(times) <= 0) or not 0 < elapsed <= duration + 1e-7 or
                not np.allclose(power, watts, rtol=1e-5, atol=1e-3)):
            raise RuntimeError("The battery solver returned invalid or unbalanced terminal samples")
        termination = solution.termination
        if termination == "final time":
            if not math.isclose(elapsed, duration, abs_tol=1e-7, rel_tol=0):
                raise RuntimeError("The battery solver did not complete its requested interval")
        elif not termination.startswith("event:"):
            raise RuntimeError(f"Unexpected battery termination: {termination}")
        return PackSample(solution, times, volts, amps, power, charge)


def run_job(_backend, _device, request):
    job = json.loads(request.read_bytes(), object_pairs_hook=unique_object)
    schedule = load_plan(job)
    series = job["seriesCells"]
    minimum = scalar(job["minimumPackVoltageV"], 2.5*series, 4.2*series) if "minimumPackVoltageV" in job else None
    result = simulate(job, schedule, Path.cwd(), None if minimum is None else minimum/series,
                      allow_initial_cutoff=True)
    result["files"].insert(0, request.name)
    supply = {"schema": "panai.battery-supply.v1", "batteryId": job["batteryId"],
              "requestedSeconds": result["requestedSeconds"], "suppliedUntilSeconds": result["stopSeconds"],
              "termination": result["termination"], "servedDischargeWh": result["servedDischargeWh"],
              "unservedDischargeWh": result["unservedDischargeWh"]}
    with Path("battery-supply.json").open("x", encoding="utf-8") as stream:
        json.dump(supply, stream, allow_nan=False, separators=(",", ":"))
    result["files"].append("battery-supply.json")
    if minimum is not None:
        result["requestedMinimumPackVoltageV"] = minimum
    return result


def initial_undervoltage(error):
    names, separator, _ = str(error).removeprefix("Events ").partition(" are non-positive at initial conditions")
    if not separator:
        return False
    try:
        names = literal_eval(names)
    except (SyntaxError, ValueError):
        return False
    return isinstance(names, list) and bool(names) and all(
        name in ("Minimum voltage [V]", "PanAI bus undervoltage") for name in names)


def simulate(job, schedule, output, undervoltage=None, *, allow_initial_cutoff=False):
    pack = BatteryPack(job, undervoltage=undervoltage)
    requested_discharge = math.fsum(max(watts, 0) * duration for duration, watts, _ in schedule) / 3600
    requested_charge = math.fsum(max(-watts, 0) * duration for duration, watts, _ in schedule) / 3600
    requested_time = math.fsum(duration for duration, _, _ in schedule)
    discharged = charged = start = 0.
    solution = None
    sample_count = 0
    minimum, maximum = math.inf, -math.inf
    final_voltage, net_discharge = None, 0.
    with (output / "battery-state.csv").open("x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["timeSeconds", "period", "voltageV", "currentA", "terminalPowerW",
                         "requestedPowerW", "netDischargeAh"])
        for index, (duration, watts, count) in enumerate(schedule, 1):
            try:
                solution, times, volts, amps, power, charge = pack.step(solution, duration, watts, count)
            except pack.pybamm.SolverError as error:
                if not allow_initial_cutoff or not initial_undervoltage(error):
                    raise
                termination = "event: undervoltage at step start"
                break
            elapsed = float(times[-1]) - start
            termination = solution.termination
            writer.writerows((float(t), index, float(v), float(i), float(p), watts, float(q))
                             for t, v, i, p, q in zip(times, volts, amps, power, charge, strict=True))
            sample_count += len(times)
            minimum = min(minimum, float(volts.min()))
            maximum = max(maximum, float(volts.max()))
            final_voltage, net_discharge = float(volts[-1]), float(charge[-1])
            discharged += max(watts, 0) * min(elapsed, duration) / 3600
            charged += max(-watts, 0) * min(elapsed, duration) / 3600
            start = float(times[-1])
            if termination != "final time":
                break
    return {"batteryId": job["batteryId"], "model": job["model"], "parameterSet": job["parameterSet"],
            "seriesCells": pack.series, "parallelCells": pack.parallel, "initialSoc": pack.initial,
            "temperatureK": pack.temperature, "nominalCapacityAh": pack.nominal_capacity,
            "requestedSeconds": requested_time, "stopSeconds": start, "termination": termination,
            "sampleCount": sample_count, "minimumVoltageV": minimum if sample_count else None,
            "maximumVoltageV": maximum if sample_count else None,
            "finalVoltageV": final_voltage, "netDischargeAh": net_discharge,
            "requestedDischargeWh": requested_discharge, "servedDischargeWh": discharged,
            "unservedDischargeWh": max(0., requested_discharge - discharged),
            "requestedChargeWh": requested_charge, "acceptedChargeWh": charged,
            "unacceptedChargeWh": max(0., requested_charge - charged),
            "files": ["battery-state.csv"]}
