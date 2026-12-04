"""Transient board thermal network advanced exactly for piecewise mean heat input."""

import csv
import json
import math
from pathlib import Path
import re
import runpy


world_module = Path(__file__).with_name("physical_ai_world.py")
if not world_module.is_file():
    world_module = Path(__file__).with_name("world.py")
validation = runpy.run_path(str(world_module))
record, scalar, unique_object = (validation[key] for key in ("record", "scalar", "unique_object"))


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
        raise ValueError("Thermal nodes and boards need stable identifiers")
    return value


def thermal_clock(heat):
    record(heat, ("stepSeconds", "steps", "sources"))
    step = scalar(heat["stepSeconds"], 1e-12, 1000)
    count = heat["steps"]
    if type(count) is not int or not 1 <= count <= 256:
        raise ValueError("Board thermal requires 1 to 256 heat windows")
    return step, count


def modal_factors(eigenvalues, step, np):
    x = eigenvalues * step
    near_zero = x < .001
    fraction = np.ones_like(x)
    nonzero = x > 0
    fraction[nonzero] = -np.expm1(-x[nonzero]) / x[nonzero]
    kernel = np.empty_like(x)
    y = x[near_zero]
    kernel[near_zero] = .5 - y / 6 + y ** 2 / 24 - y ** 3 / 120
    kernel[~near_zero] = (1 - fraction[~near_zero]) / x[~near_zero]
    return np.expm1(-x), step * fraction, step ** 2 * kernel


class ThermalInterlock:
    def __init__(self, spec, indices, temperature):
        record(spec, ("sensorNodeId", "tripC", "resetC", "restart", "minimumOffSteps", "gatedSourceIds"))
        self.sensor = identifier(spec["sensorNodeId"])
        if self.sensor not in indices:
            raise ValueError("Select a declared thermal interlock sensor")
        self.index = indices[self.sensor]
        self.trip = scalar(spec["tripC"], -149.99, 1000)
        self.reset = scalar(spec["resetC"], -150, self.trip - .01)
        self.restart = spec["restart"]
        if self.restart not in ("automatic", "latched"):
            raise ValueError("Choose automatic or latched thermal shutdown")
        self.hold = spec["minimumOffSteps"]
        ids = spec["gatedSourceIds"]
        if type(self.hold) is not int or not 1 <= self.hold <= 256 or not isinstance(ids, list) or not 1 <= len(ids) <= 64:
            raise ValueError("Thermal protection requires an off hold and named gated heat sources")
        self.sources = {identifier(value) for value in ids}
        if len(self.sources) != len(ids):
            raise ValueError("Gated source IDs must be distinct")
        self.initial = self.energized = bool(temperature[self.index] < self.trip)
        self.off_since = None if self.energized else 0
        self.transitions = []

    def observe(self, index, temperature):
        value = float(temperature[self.index])
        if self.energized and value >= self.trip:
            self.energized = False
            self.off_since = index
        elif (not self.energized and self.restart == "automatic" and
              index - self.off_since >= self.hold and value <= self.reset):
            self.energized = True
            self.off_since = None
        else:
            return
        self.transitions.append({"afterStep": index, "energized": self.energized, "sensorTemperatureC": value})

    def result(self, board, dt, steps, blocked_energy):
        return {"schema": "panai.board-thermal-interlock.v1", "boardId": board, "sensorNodeId": self.sensor,
                "tripC": self.trip, "resetC": self.reset, "restart": self.restart, "minimumOffSteps": self.hold,
                "gatedSourceIds": sorted(self.sources), "stepSeconds": dt, "steps": steps,
                "initialEnergized": self.initial, "transitions": self.transitions,
                "suppressedHeatJ": blocked_energy}


def run_job(_backend, _device, request):
    import numpy as np

    job = record(json.loads(request.read_bytes(), object_pairs_hook=unique_object),
                 ("schemaVersion", "boardId", "ambientC", "nodes", "links", "heat"), ("interlock",))
    if type(job["schemaVersion"]) is not int or job["schemaVersion"] != 1:
        raise ValueError("Expected board thermal schema version 1")
    board = identifier(job["boardId"])
    ambient = scalar(job["ambientC"], -100, 200)
    nodes = job["nodes"]
    if not isinstance(nodes, list) or not 1 <= len(nodes) <= 64:
        raise ValueError("Provide 1 to 64 thermal nodes")
    names, capacity, ambient_links, temperatures, limits = [], [], [], [], []
    for node in nodes:
        record(node, ("id", "capacityJPerK", "ambientConductanceWPerK", "initialC"), ("temperatureLimitC",))
        name = identifier(node["id"])
        if name in names:
            raise ValueError("Thermal node IDs must be unique")
        names.append(name)
        capacity.append(scalar(node["capacityJPerK"], 1e-6, 1e9))
        ambient_links.append(scalar(node["ambientConductanceWPerK"], 0, 1e6))
        temperatures.append(scalar(node["initialC"], -150, 1000))
        limits.append(scalar(node["temperatureLimitC"], -150, 1000) if "temperatureLimitC" in node else None)
    indices = {name: index for index, name in enumerate(names)}
    graph = np.diag(ambient_links)
    edges = set()
    links = job["links"]
    if not isinstance(links, list) or len(links) > 512:
        raise ValueError("Provide a bounded list of thermal conductance links")
    for edge in links:
        record(edge, ("from", "to", "conductanceWPerK"))
        first, last = (indices.get(identifier(edge[key])) for key in ("from", "to"))
        if first is None or last is None or first == last or frozenset((first, last)) in edges:
            raise ValueError("Each thermal link must connect two distinct named nodes once")
        edges.add(frozenset((first, last)))
        conductance = scalar(edge["conductanceWPerK"], 1e-9, 1e6)
        graph[first, first] += conductance
        graph[last, last] += conductance
        graph[first, last] -= conductance
        graph[last, first] -= conductance

    heat = job["heat"]
    dt, steps = thermal_clock(heat)
    sources = heat["sources"]
    if not isinstance(sources, list) or len(sources) > 64:
        raise ValueError("Provide a bounded list of board heat histories")
    energy = np.zeros((steps, len(nodes)))
    gated_energy = np.zeros_like(energy)
    interlock = ThermalInterlock(job["interlock"], indices, temperatures) if "interlock" in job else None
    seen = set()
    for source in sources:
        record(source, ("id", "nodeId", "energyJ"))
        name, node = identifier(source["id"]), identifier(source["nodeId"])
        values = source["energyJ"]
        if name in seen or node not in indices or not isinstance(values, list) or len(values) != steps:
            raise ValueError("Each heat history needs a unique source, known thermal node and complete clock")
        seen.add(name)
        bucket = gated_energy if interlock is not None and name in interlock.sources else energy
        bucket[:, indices[node]] += [scalar(value, 0, 1e12) for value in values]
    if interlock is not None and not interlock.sources <= seen:
        raise ValueError("Thermal interlock references an unknown heat source")

    c = np.asarray(capacity)
    g_amb = np.asarray(ambient_links)
    root_c = np.sqrt(c)
    eigenvalues, modes = np.linalg.eigh(graph / np.outer(root_c, root_c))
    if eigenvalues[0] < -1e-11 * max(1., eigenvalues[-1]):
        raise RuntimeError("Thermal conductance network is not passive")
    decay_delta, response, integrated = modal_factors(np.maximum(eigenvalues, 0.), dt, np)
    initial = np.asarray(temperatures)
    previous = initial
    peak = initial.copy()
    state = modes.T @ (root_c * (initial - ambient))
    injected = to_ambient = stored_total = max_error = 0.
    blocked_energy = 0.
    with Path("board-thermal-temperatures.csv").open("x", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["timeS", *(f"temperatureC:{name}" for name in names)])
        writer.writerow([0, *initial])
        for index, step_energy in enumerate(energy, 1):
            if interlock is not None:
                if interlock.energized:
                    step_energy = step_energy + gated_energy[index - 1]
                else:
                    blocked_energy += float(gated_energy[index - 1].sum())
            drive = modes.T @ (step_energy / (dt * root_c))
            integrated_temperature_delta = (modes @ (response * state + integrated * drive)) / root_c
            delta = decay_delta * state + response * drive
            state += delta
            temperature = ambient + (modes @ state) / root_c
            if not np.isfinite(temperature).all():
                raise RuntimeError("Thermal network produced nonfinite temperatures")
            step_in = float(step_energy.sum())
            step_out = float(g_amb @ integrated_temperature_delta)
            stored = float(root_c @ (modes @ delta))
            error = abs(step_in - step_out - stored)
            if error > 1e-9 + 1e-7 * max(abs(step_in), abs(step_out), abs(stored)):
                raise RuntimeError("Board thermal energy balance exceeded numerical tolerance")
            max_error = max(max_error, error)
            injected += step_in
            to_ambient += step_out
            stored_total += stored
            peak = np.maximum(peak, temperature)
            writer.writerow([index * dt, *temperature])
            previous = temperature
            if interlock is not None:
                interlock.observe(index, temperature)
    entries = []
    for name, final, maximum, limit in zip(names, previous, peak, limits, strict=True):
        row = {"id": name, "finalC": float(final), "peakSampledC": float(maximum)}
        if limit is not None:
            row.update(temperatureLimitC=limit, sampledMarginC=limit - float(maximum))
        entries.append(row)
    report = {"schema": "panai.board-thermal.v1", "boardId": board, "stepSeconds": dt, "steps": steps,
              "ambientC": ambient, "nodes": entries, "heatInputJ": injected, "heatToAmbientJ": to_ambient,
              "storedEnergyChangeJ": stored_total, "energyBalanceErrorJ": injected - to_ambient - stored_total,
              "maximumStepBalanceErrorJ": max_error}
    filename = "board-thermal-summary.json"
    Path(filename).write_text(json.dumps(report, allow_nan=False, separators=(",", ":")), encoding="utf-8")
    files = [request.name, filename, "board-thermal-temperatures.csv"]
    if interlock is not None:
        filename = "board-thermal-interlock.json"
        result = interlock.result(board, dt, steps, blocked_energy)
        Path(filename).write_text(json.dumps(result, allow_nan=False, separators=(",", ":")), encoding="utf-8")
        files.append(filename)
        report.update(interlockEvents=len(result["transitions"]), suppressedHeatJ=blocked_energy)
    return {**report, "files": files}
