"""Steady single-phase split and adiabatic mix conserving mass and enthalpy."""

import json
import math
from datetime import datetime
from pathlib import Path
import re
import runpy


validation = runpy.run_path(str(Path(__file__).with_name("physical_ai_world.py")))
record, scalar, unique_object = (validation[name] for name in ("record", "scalar", "unique_object"))
Stream = runpy.run_path(str(Path(__file__).with_name("physical_ai_heat_exchanger.py")))["Stream"]


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
        raise ValueError("Manifold and streams need stable IDs")
    return value


def read_stream(state, props):
    record(state, ("fluid", "temperatureK", "pressurePa", "massFlowKgS"), ("specificEnthalpyJkg", "densityKgM3"))
    stream = Stream({"fluid": state["fluid"], "inletK": state["temperatureK"],
                     "pressurePa": state["pressurePa"], "massFlowKgS": state["massFlowKgS"]}, props)
    expected = stream.state(stream.inlet, stream.inlet_h)
    for key, low, high in (("specificEnthalpyJkg", -1e8, 1e8), ("densityKgM3", 1e-9, 1e6)):
        if key in state and not math.isclose(scalar(state[key], low, high), expected[key], rel_tol=2e-7, abs_tol=1e-5):
            raise ValueError(f"Received stream {key} does not match native temperature and pressure")
    return stream


def split_stream(stream, branches):
    if not isinstance(branches, dict) or not 2 <= len(branches) <= 8:
        raise ValueError("Provide 2 to 8 distinct positive split fractions")
    ratios = {identifier(name): scalar(value, 1e-9, 1) for name, value in branches.items()}
    if not math.isclose(math.fsum(ratios.values()), 1., rel_tol=0, abs_tol=1e-12):
        raise ValueError("Manifold split fractions must sum to one")
    inlet = stream.state(stream.inlet, stream.inlet_h)
    return {name: {**inlet, "massFlowKgS": scalar(ratio * stream.flow, .001, 1000)} for name, ratio in ratios.items()}


def state_at_enthalpy(stream, pressure, flow, enthalpy):
    temperature = float(stream.props("T", "P", pressure, "Hmass", enthalpy, stream.fluid))
    downstream = Stream({"fluid": stream.name, "inletK": temperature, "pressurePa": pressure, "massFlowKgS": flow},
                        stream.props)
    return downstream.state(downstream.inlet, downstream.inlet_h)


def mix_streams(streams, pressure):
    first = streams[0]
    if any(stream.name != first.name for stream in streams):
        raise ValueError("Adiabatic mixing needs the same single-phase fluid at each inlet")
    pressure = scalar(pressure, 50000, min(stream.pressure for stream in streams))
    flow = math.fsum(stream.flow for stream in streams)
    enthalpy = math.fsum(stream.flow * stream.inlet_h for stream in streams) / flow
    return {"mixed": state_at_enthalpy(first, pressure, flow, enthalpy)}


class WaterPump:
    def __init__(self, stream, job):
        if stream.name != "water":
            raise ValueError("The liquid pump mode supports water")
        self.stream = stream
        self.target = scalar(job["outletPressurePa"], stream.pressure, 1e7)
        if self.target <= stream.pressure:
            raise ValueError("A pump must raise the stream pressure")
        self.efficiency = scalar(job["isentropicEfficiency"], .01, 1)
        self.motor = scalar(job["motorEfficiency"], .01, 1)
        self.entropy = float(stream.props("Smass", "P", stream.pressure, "T", stream.inlet, stream.fluid))
        self.nominal = self.required(self.target)
        if not math.isfinite(self.nominal) or self.nominal <= 0:
            raise ValueError("CoolProp could not resolve positive pump work at the selected pressures")
        self.limit = (min(self.nominal, scalar(job["maximumElectricalPowerW"], 0, 1e10))
                      if "maximumElectricalPowerW" in job else self.nominal)

    def required(self, outlet_pressure):
        stream = self.stream
        ideal_h = float(stream.props("Hmass", "P", outlet_pressure, "Smass", self.entropy, stream.fluid))
        return stream.flow * (ideal_h - stream.inlet_h) / (self.efficiency * self.motor)

    def solve(self, available):
        limit = min(self.limit, available)
        stream = self.stream
        if limit <= 1e-9:
            return stream.state(stream.inlet, stream.inlet_h), 0., 0.
        pressure, electrical = self.target, self.nominal
        if self.nominal > limit:
            lower, upper = stream.pressure, self.target
            for _ in range(36):
                middle = (lower + upper) / 2
                if self.required(middle) <= limit:
                    lower = middle
                else:
                    upper = middle
            pressure = lower
            electrical = max(0., self.required(pressure)) if pressure > stream.pressure else 0.
            if electrical == 0:
                return stream.state(stream.inlet, stream.inlet_h), 0., 0.
        shaft = electrical * self.motor
        state = state_at_enthalpy(stream, pressure, stream.flow, stream.inlet_h + shaft / stream.flow)
        return state, shaft, electrical


def pump_profile(name, job, pump, request):
    clock = record(job["pumpClock"], ("startAt", "stepSeconds", "steps"))
    start, step, count = (clock[key] for key in ("startAt", "stepSeconds", "steps"))
    if (not isinstance(start, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", start)
            or type(step) is not int or not 1 <= step <= 3600 or type(count) is not int or not 1 <= count <= 256):
        raise ValueError("Pump operation needs a UTC clock of up to 256 grid steps")
    datetime.fromisoformat(start)
    nominal = pump.solve(pump.limit)
    requested = nominal[2]
    replay = "availablePumpW" in job
    available = job["availablePumpW"] if replay else [requested] * count
    if not isinstance(available, list) or len(available) != count:
        raise ValueError("Pump supply must cover its complete archived operation clock")
    results = {requested: nominal}
    windows = []
    inlet = pump.stream
    for index, value in enumerate(available):
        offer = scalar(value, 0, 1e10)
        if offer > requested and not math.isclose(offer, requested, rel_tol=1e-9, abs_tol=1e-7):
            raise ValueError("Pump supply exceeds the archived demand")
        cap = min(offer, requested)
        if cap not in results:
            results[cap] = pump.solve(cap)
        state, shaft, electrical = results[cap]
        residual = inlet.flow * (state["specificEnthalpyJkg"] - inlet.inlet_h) - shaft
        if abs(residual) > 1e-4 + 1e-7 * max(abs(shaft), abs(inlet.flow * inlet.inlet_h)):
            raise RuntimeError("Pump profile failed the enthalpy balance")
        windows.append({"index": index, "offsetSeconds": index * step, "requestedW": requested, "offeredW": offer,
                        "consumedW": electrical, "shaftPowerW": shaft, "motorLossW": electrical - shaft,
                        "pressureShortfallPa": max(0., pump.target - state["pressurePa"]),
                        "enthalpyBalanceErrorW": residual, "outlet": state})
    report = {"schema": "panai.pump-profile.v1", "manifoldId": name, "startAt": start, "stepSeconds": step,
              "steps": count, "targetPressurePa": pump.target, "mode": "grid-replay" if replay else "request",
              "requestedWh": requested * step * count / 3600,
              "offeredWh": math.fsum(row["offeredW"] for row in windows) * step / 3600,
              "consumedWh": math.fsum(row["consumedW"] for row in windows) * step / 3600,
              "windowsWithPressureShortfall": sum(row["pressureShortfallPa"] > .001 for row in windows)}
    filename = "fluid-pump-profile.json"
    Path(filename).write_text(json.dumps({**report, "windows": windows}, allow_nan=False, separators=(",", ":")),
                              encoding="utf-8")
    files = [request.name, filename]
    if not replay:
        name_load = "fluid-pump-electrical-load.json"
        load = {"schema": "panai.electrical-load.v1", "sourceKind": "fluid-manifold-pump", "sourceId": name,
                "startAt": start, "horizonSeconds": count * step, "energyWh": report["requestedWh"],
                "intervals": [[index * step, step, requested] for index in range(count)]}
        Path(name_load).write_text(json.dumps(load, allow_nan=False, separators=(",", ":")), encoding="utf-8")
        files.append(name_load)
    return {**report, "files": files}


def throttle_stream(stream, pressure):
    pressure = scalar(pressure, 50000, stream.pressure)
    if pressure >= stream.pressure:
        raise ValueError("A passive throttle must lower the stream pressure")
    return {"throttled": state_at_enthalpy(stream, pressure, stream.flow, stream.inlet_h)}


def run_job(_backend, _device, request):
    from CoolProp.CoolProp import PropsSI

    job = record(json.loads(request.read_bytes(), object_pairs_hook=unique_object),
                 ("schemaVersion", "manifoldId", "mode", "inlets"),
                 ("splitFractions", "mixPressurePa", "outletPressurePa", "isentropicEfficiency", "motorEfficiency",
                  "maximumElectricalPowerW", "pumpClock", "availablePumpW"))
    if type(job["schemaVersion"]) is not int or job["schemaVersion"] != 1:
        raise ValueError("Expected fluid manifold schema version 1")
    name = identifier(job["manifoldId"])
    inlets = job["inlets"]
    if not isinstance(inlets, dict) or not 1 <= len(inlets) <= 8:
        raise ValueError("Provide 1 to 8 named manifold inlets")
    streams = {identifier(key): read_stream(value, PropsSI) for key, value in inlets.items()}
    mode = job["mode"]
    settings = set(job) - {"schemaVersion", "manifoldId", "mode", "inlets"}
    shaft = electrical = 0.
    first = next(iter(streams.values()))
    if mode == "split" and len(streams) == 1 and settings == {"splitFractions"}:
        outlets = split_stream(first, job["splitFractions"])
    elif mode == "mix" and len(streams) >= 2 and settings == {"mixPressurePa"}:
        outlets = mix_streams(list(streams.values()), job["mixPressurePa"])
    elif (mode == "pump" and len(streams) == 1 and settings - {"maximumElectricalPowerW", "pumpClock", "availablePumpW"} ==
          {"outletPressurePa", "isentropicEfficiency", "motorEfficiency"}):
        pump = WaterPump(first, job)
        if "pumpClock" in job:
            return pump_profile(name, job, pump, request)
        if "availablePumpW" in job:
            raise ValueError("Pump supply requires an operation clock")
        state, shaft, electrical = pump.solve(pump.limit)
        outlets = {"pumped": state}
    elif mode == "throttle" and len(streams) == 1 and settings == {"outletPressurePa"}:
        outlets = throttle_stream(first, job["outletPressurePa"])
    else:
        raise ValueError("Select a splitter, mixer, water pump or throttle with matching inlet and mode settings")
    mass_in = math.fsum(stream.flow for stream in streams.values())
    mass_out = math.fsum(state["massFlowKgS"] for state in outlets.values())
    h_in = math.fsum(stream.flow * stream.inlet_h for stream in streams.values())
    h_out = math.fsum(state["massFlowKgS"] * state["specificEnthalpyJkg"] for state in outlets.values())
    if not math.isclose(mass_in, mass_out, rel_tol=1e-11, abs_tol=1e-11) or not math.isclose(
            h_in + shaft, h_out, rel_tol=1e-7, abs_tol=1e-4):
        raise RuntimeError("CoolProp manifold mass or enthalpy balance did not close")
    report = {"schema": "panai.fluid-manifold.v1", "manifoldId": name, "mode": mode,
              "inlets": {key: stream.state(stream.inlet, stream.inlet_h) for key, stream in streams.items()},
              "outlets": outlets, "massInKgS": mass_in, "massOutKgS": mass_out, "massBalanceErrorKgS": mass_out - mass_in,
              "enthalpyInW": h_in, "enthalpyOutW": h_out, "shaftPowerW": shaft,
              "electricalPowerW": electrical, "motorLossW": electrical - shaft,
              "enthalpyBalanceErrorW": h_out - h_in - shaft}
    if mode == "pump":
        report.update(targetPressurePa=job["outletPressurePa"],
                      pressureShortfallPa=max(0., job["outletPressurePa"] - outlets["pumped"]["pressurePa"]))
    filename = "fluid-manifold.json"
    Path(filename).write_text(json.dumps(report, allow_nan=False, separators=(",", ":")), encoding="utf-8")
    return {**report, "files": [request.name, filename]}
