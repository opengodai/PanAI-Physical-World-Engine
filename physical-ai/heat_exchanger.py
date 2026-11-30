"""Steady single-phase heat exchanger with CoolProp enthalpy balances."""

import csv
import json
import math
from pathlib import Path
import re
import runpy

import numpy as np


validation = runpy.run_path(str(Path(__file__).with_name("physical_ai_world.py")))
record, scalar, unique_object = (validation[name] for name in ("record", "scalar", "unique_object"))
FLUIDS = {"water": "Water", "air": "Air", "nitrogen": "Nitrogen"}


class Stream:
    def __init__(self, spec, props):
        record(spec, ("fluid", "inletK", "pressurePa", "massFlowKgS"))
        name = spec["fluid"]
        if not isinstance(name, str) or name not in FLUIDS:
            raise ValueError("Choose water, air or nitrogen")
        self.props = props
        self.name = name
        self.fluid = FLUIDS[name]
        self.pressure = scalar(spec["pressurePa"], 50000, 1e7)
        self.flow = scalar(spec["massFlowKgS"], .001, 1000)
        self.minimum = 274. if name == "water" else 200.
        self.maximum = (float(props("T", "P", self.pressure, "Q", 0., self.fluid)) - .01
                        if name == "water" else 650.)
        self.inlet = scalar(spec["inletK"], self.minimum, self.maximum)
        self.inlet_h = self.enthalpy(self.inlet)

    def enthalpy(self, temperature):
        return float(self.props("Hmass", "P", self.pressure, "T", temperature, self.fluid))

    def temperatures(self, enthalpy):
        values = np.asarray(self.props("T", "P", self.pressure, "Hmass", enthalpy, self.fluid), dtype=float)
        if (not np.isfinite(values).all() or np.any(values < self.minimum - .001)
                or np.any(values > self.maximum + .001)):
            raise ValueError(f"{self.name} state exceeded the supported single-phase range")
        return values

    def state(self, temperature, enthalpy):
        return {"fluid": self.name, "temperatureK": float(temperature), "pressurePa": self.pressure,
                "massFlowKgS": self.flow, "specificEnthalpyJkg": float(enthalpy),
                "densityKgM3": float(self.props("Dmass", "P", self.pressure, "Hmass", float(enthalpy), self.fluid))}


def profile(hot, cold, duty, segments, counterflow):
    fraction = np.linspace(0, 1, segments + 1)
    hot_h = hot.inlet_h - duty * fraction / hot.flow
    cold_h = cold.inlet_h + duty * (1 - fraction if counterflow else fraction) / cold.flow
    hot_t, cold_t = hot.temperatures(hot_h), cold.temperatures(cold_h)
    return fraction, hot_h, cold_h, hot_t, cold_t


def conductance(duty, temperatures):
    _, _, _, hot, cold = temperatures
    approach = hot - cold
    if np.any(approach <= 1e-9):
        return math.inf
    inv = 1 / approach
    segments = len(inv) - 1
    integral = (inv[0] + inv[-1] + 4 * np.sum(inv[1:-1:2]) + 2 * np.sum(inv[2:-1:2])) / (3 * segments)
    return float(duty * integral)


def maximum_duty(hot, cold):
    hot_limit = max(hot.minimum, cold.inlet)
    cold_limit = min(cold.maximum, hot.inlet)
    if cold_limit <= cold.inlet or hot_limit >= hot.inlet:
        raise ValueError("Inlet temperatures leave no single-phase heat transfer range")
    available = min(hot.flow * (hot.inlet_h - hot.enthalpy(hot_limit)),
                    cold.flow * (cold.enthalpy(cold_limit) - cold.inlet_h))
    if available <= 0:
        raise ValueError("No positive sensible heat is available")
    return available


def solve_duty(hot, cold, target, upper, segments, counterflow):
    lower = 0.
    if conductance(upper, profile(hot, cold, upper, segments, counterflow)) < target:
        raise ValueError("Requested conductance exceeds the supported single-phase heat transfer range")
    for _ in range(44):
        mid = (lower + upper) / 2
        needed = conductance(mid, profile(hot, cold, mid, segments, counterflow))
        if math.isclose(needed, target, rel_tol=1e-7, abs_tol=1e-8):
            return mid
        if needed > target:
            upper = mid
        else:
            lower = mid
    raise ValueError("The requested conductance is too close to a temperature pinch to resolve")


def solve(hot, cold, job, counterflow):
    upper = maximum_duty(hot, cold)
    sizing = "targetColdOutletK" in job
    if sizing:
        cold_t = scalar(job["targetColdOutletK"], cold.inlet, cold.maximum)
        duty = cold.flow * (cold.enthalpy(cold_t) - cold.inlet_h)
        if duty <= 0 or duty >= upper:
            raise ValueError("Cold outlet target lies outside the sensible heat transfer range")
        target = None
    else:
        target = scalar(job["uaWPerK"], .01, 1e7)
    for segments in (16, 32, 64, 128, 256, 512):
        if not sizing:
            duty = solve_duty(hot, cold, target, upper, segments, counterflow)
        coarse = profile(hot, cold, duty, segments, counterflow)
        fine = profile(hot, cold, duty, 2 * segments, counterflow)
        coarse_ua, fine_ua = conductance(duty, coarse), conductance(duty, fine)
        if math.isfinite(fine_ua) and math.isclose(fine_ua, coarse_ua, rel_tol=2e-5, abs_tol=1e-7):
            return duty, fine_ua, fine, 2 * segments
    raise ValueError("Heat exchanger temperature profile crosses or cannot resolve the pinch")


def run_job(backend, device, request):
    from CoolProp.CoolProp import PropsSI

    job = json.loads(request.read_bytes(), object_pairs_hook=unique_object)
    record(job, ("schemaVersion", "exchangerId", "arrangement", "hot", "cold"), ("uaWPerK", "targetColdOutletK"))
    exchanger = job["exchangerId"]
    if type(job["schemaVersion"]) is not int or job["schemaVersion"] != 1:
        raise ValueError("Expected heat exchanger schema version 1")
    if not isinstance(exchanger, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", exchanger):
        raise ValueError("Expected a stable heat exchanger ID")
    if job["arrangement"] not in ("counterflow", "parallel"):
        raise ValueError("Choose counterflow or parallel heat exchange")
    if ("uaWPerK" in job) == ("targetColdOutletK" in job):
        raise ValueError("Choose exactly one conductance or cold outlet target")
    hot, cold = Stream(job["hot"], PropsSI), Stream(job["cold"], PropsSI)
    counterflow = job["arrangement"] == "counterflow"
    duty, required_ua, points, segments = solve(hot, cold, job, counterflow)
    fraction, hot_h, cold_h, hot_t, cold_t = points
    approach = hot_t - cold_t
    cold_out_index = 0 if counterflow else -1
    lost = hot.flow * (hot.inlet_h - hot.enthalpy(float(hot_t[-1])))
    gained = cold.flow * (cold.enthalpy(float(cold_t[cold_out_index])) - cold.inlet_h)
    if any(not math.isclose(duty, energy, rel_tol=2e-6, abs_tol=1e-4) for energy in (lost, gained)):
        raise ValueError("Native outlet thermodynamic states do not close the heat balance")
    with Path("exchanger-profile.csv").open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("hotCumulativeHeatFraction", "hotK", "coldK", "approachK", "hotEnthalpyJkg", "coldEnthalpyJkg"))
        writer.writerows(zip(fraction, hot_t, cold_t, approach, hot_h, cold_h))
    pinch = int(np.argmin(approach))
    summary = {
        "schema": "panai.heat-exchanger-result.v1", "exchangerId": exchanger, "arrangement": job["arrangement"],
        "dutyW": duty, "hotHeatLossW": lost, "coldHeatGainW": gained, "energyResidualW": lost - gained,
        "conductanceWPerK": required_ua, "specifiedConductanceWPerK": job.get("uaWPerK"),
        "minimumSampledApproachK": float(approach[pinch]), "pinchHotHeatFraction": float(fraction[pinch]),
        "integrationSegments": segments,
        "hotInlet": hot.state(hot.inlet, hot.inlet_h), "hotOutlet": hot.state(hot_t[-1], hot_h[-1]),
        "coldInlet": cold.state(cold.inlet, cold.inlet_h), "coldOutlet": cold.state(cold_t[cold_out_index], cold_h[cold_out_index]),
    }
    Path("exchanger-summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False), encoding="utf-8")
    return {**summary, "files": [request.name, "exchanger-summary.json", "exchanger-profile.csv"]}
