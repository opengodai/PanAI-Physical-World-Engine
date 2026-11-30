"""Run a registered FMI 2.0 Co-Simulation model with FMPy."""
import csv
from contextlib import ExitStack
from graphlib import CycleError, TopologicalSorter
import hashlib
import json
import math
import os
from pathlib import Path
import re
import runpy
import shutil
import tempfile
from typing import NamedTuple

_validation = runpy.run_path(str(Path(__file__).with_name("physical_ai_world.py")))
record = _validation["record"]
scalar = _validation["scalar"]
unique_object = _validation["unique_object"]


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_object)


def registered_model(model_id):
    if not isinstance(model_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", model_id):
        raise ValueError("Expected a registered model ID")
    registry = Path(os.environ["PANAI_FMI_REGISTRY"]).resolve(strict=True)
    models = read_json(registry)
    if not isinstance(models, dict) or model_id not in models:
        raise ValueError("Unknown FMI model ID")
    model = record(models[model_id], ("file", "sha256"))
    relative = Path(model["file"])
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError("FMI registry must use relative model paths")
    path = (registry.parent / relative).resolve(strict=True)
    if registry.parent not in path.parents or path.suffix.lower() != ".fmu" or not path.is_file():
        raise ValueError("Invalid registered FMU file")
    digest = model["sha256"]
    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("Invalid registered model checksum")
    return path, digest


def signal_values(values, variables, causality):
    if not isinstance(values, dict) or len(values) > 32:
        raise ValueError("Expected up to 32 named scalar Real signal values")
    if any(name not in variables or variables[name].causality not in causality for name in values):
        raise ValueError("Signal has the wrong type or causality")
    return {name: scalar(value, -1e100, 1e100) for name, value in values.items()}


def model_snapshot(model_id, directory, read_model_description):
    path, digest = registered_model(model_id)
    snapshot = directory / "model.fmu"
    shutil.copyfile(path, snapshot)
    with snapshot.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
            raise ValueError("Registered FMU checksum mismatch")
    description = read_model_description(snapshot, validate=True)
    if description.fmiVersion != "2.0" or description.coSimulation is None:
        raise ValueError("Expected an FMI 2.0 Co-Simulation model")
    variables = {v.name: v for v in description.modelVariables if v.type == "Real" and v.name != "time"}
    return snapshot, digest, description, variables


def time_grid(job):
    dt = scalar(job["stepSeconds"], 1e-6, 60)
    steps = job["steps"]
    if type(steps) is not int or not 1 <= steps <= 10000:
        raise ValueError("Expected 1 to 10000 simulation steps")
    return dt, steps, steps * dt


def input_data(rows, variables, stop, np):
    if not isinstance(rows, list) or not 2 <= len(rows) <= 1024:
        raise ValueError("Input series requires 2 to 1024 samples")
    points = []
    previous = -1
    names = None
    for row in rows:
        record(row, ("timeSeconds", "values"))
        time = scalar(row["timeSeconds"], 0, stop + 1e-9)
        values = signal_values(row["values"], variables, {"input"})
        if names is None:
            names = sorted(values)
        if not names or sorted(values) != names or time <= previous:
            raise ValueError("Input series needs identical signals and increasing times")
        points.append((time, *(values[name] for name in names)))
        previous = time
    if points[0][0] != 0 or not math.isclose(points[-1][0], stop, abs_tol=1e-9):
        raise ValueError("Input series must span the simulation")
    points[-1] = (stop, *points[-1][1:])
    return np.array(points, dtype=[(name, "f8") for name in ["time", *names]])


def run_job(_backend, _device, request):
    import numpy as np
    from fmpy import read_model_description, simulate_fmu

    job = read_json(request)
    if isinstance(job, dict) and "models" in job:
        return run_network(job, request, np, read_model_description)
    record(job, ("modelId", "stepSeconds", "steps", "outputs"), ("startValues", "inputs"))
    dt, _, stop = time_grid(job)
    fields = job["outputs"]
    if (not isinstance(fields, list) or not 1 <= len(fields) <= 32 or
            any(not isinstance(name, str) or name == "time" for name in fields) or len(set(fields)) != len(fields)):
        raise ValueError("Expected 1 to 32 distinct named outputs")
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as temp:
        snapshot, digest, description, variables = model_snapshot(job["modelId"], Path(temp), read_model_description)
        if any(name not in variables or variables[name].causality != "output" for name in fields):
            raise ValueError("Requested signals must be model outputs of type Real")
        starts = signal_values(job.get("startValues", {}), variables, {"parameter", "input"})
        inputs = input_data(job["inputs"], variables, stop, np) if "inputs" in job else None
        result = simulate_fmu(str(snapshot), model_description=description, fmi_type="CoSimulation",
                              start_time=0, stop_time=stop, output_interval=dt, start_values=starts,
                              input=inputs, output=fields, timeout=90)
        names = ["time", *fields]
        times = result["time"]
        if (not len(times) >= 2 or not math.isclose(times[-1], stop, abs_tol=1e-9) or
                any(not np.isfinite(result[name]).all() for name in names)):
            raise RuntimeError("FMI simulation did not return a finite complete time series")
        with Path("signals.csv").open("x", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow(["timeSeconds", *fields])
            writer.writerows(zip(*(result[name].tolist() for name in names)))
    return {"modelId": job["modelId"], "modelSha256": digest, "samples": len(result), "stopSeconds": stop,
            "units": {name: variables[name].unit for name in fields},
            "files": [request.name, "signals.csv"]}


def endpoint(value, models, causality):
    if not isinstance(value, list) or len(value) != 2 or not all(isinstance(part, str) for part in value):
        raise ValueError("Signal endpoint must be [instance, variable]")
    instance, name = value
    model = models.get(instance)
    variable = model["variables"].get(name) if model else None
    if variable is None or variable.causality != causality:
        raise ValueError(f"{instance}.{name} is not a Real {causality}")
    return instance, variable


def units(variable):
    return variable.unit or getattr(variable.declaredType, "unit", None)


class Link(NamedTuple):
    source: tuple
    target: int
    initial: float | None
    label: str
    unit: str | None


def network_connections(connections, models):
    dependencies = {instance: set() for instance in models}
    incoming = {instance: [] for instance in models}
    if not isinstance(connections, list) or not 1 <= len(connections) <= 64:
        raise ValueError("Expected 1 to 64 FMU connections")
    targets = set()
    for connection in connections:
        record(connection, ("from", "to"), ("initialValue",))
        source, output = endpoint(connection["from"], models, "output")
        target, signal = endpoint(connection["to"], models, "input")
        key = (target, signal.valueReference)
        if key in targets or signal.valueReference in models[target]["external"]:
            raise ValueError("Every connected FMI input must have exactly one driver")
        source_unit, target_unit = units(output), units(signal)
        if source_unit and target_unit and source_unit != target_unit:
            raise ValueError(f"FMI connection has incompatible units: {source_unit} and {target_unit}")
        initial = scalar(connection["initialValue"], -1e100, 1e100) if "initialValue" in connection else None
        targets.add(key)
        incoming[target].append(Link((source, output.valueReference), signal.valueReference, initial,
                                     f"{source}.{output.name}->{target}.{signal.name}", source_unit or target_unit))
        if initial is None:
            dependencies[target].add(source)
    try:
        order = tuple(TopologicalSorter(dependencies).static_order())
    except CycleError as error:
        raise ValueError("FMI initialization cycle needs an initialValue on a feedback connection") from error
    return order, incoming


def read_real(instance, reference):
    value, = instance.getReal([reference])
    if not math.isfinite(value):
        raise RuntimeError("FMU returned a nonfinite signal")
    return value


def set_network_inputs(model, incoming, sample, time, np, *, initialize=False):
    values = {link.target: link.initial if initialize and link.initial is not None else sample(*link.source)
              for link in incoming}
    if model["inputs"] is not None:
        points = model["inputs"]
        values.update({model["variables"][name].valueReference: np.interp(time, points["time"], points[name])
                       for name in points.dtype.names[1:]})
    if values:
        model["instance"].setReal(list(values), list(values.values()))


def run_network(job, request, np, read_model_description):
    from fmpy import extract
    from fmpy.fmi2 import FMU2Slave

    record(job, ("models", "connections", "stepSeconds", "steps", "outputs"))
    dt, steps, stop = time_grid(job)
    entries = job["models"]
    if not isinstance(entries, dict) or not 2 <= len(entries) <= 8:
        raise ValueError("Expected 2 to 8 named FMU instances")
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as temp:
        models = {}
        reused = set()
        for name, spec in entries.items():
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,48}", name):
                raise ValueError("Invalid FMU instance name")
            record(spec, ("modelId",), ("startValues", "inputs", "assetId"))
            if "assetId" in spec and (not isinstance(spec["assetId"], str) or not spec["assetId"]):
                raise ValueError("FMI assetId must be a nonempty string")
            directory = Path(temp) / name
            directory.mkdir()
            snapshot, digest, description, variables = model_snapshot(spec["modelId"], directory,
                                                                      read_model_description)
            if description.coSimulation.canBeInstantiatedOnlyOncePerProcess and digest in reused:
                raise ValueError("This FMU permits only one instance per process")
            reused.add(digest)
            starts = signal_values(spec.get("startValues", {}), variables, {"parameter", "input"})
            inputs = input_data(spec["inputs"], variables, stop, np) if "inputs" in spec else None
            external = set(starts) | (set(inputs.dtype.names[1:]) if inputs is not None else set())
            models[name] = {"snapshot": snapshot, "digest": digest, "description": description,
                            "modelId": spec["modelId"], "variables": variables, "starts": starts,
                            "inputs": inputs, "assetId": spec.get("assetId"),
                            "external": {variables[signal].valueReference for signal in external}}
        order, incoming = network_connections(job["connections"], models)
        if not isinstance(job["outputs"], list) or not 1 <= len(job["outputs"]) <= 32:
            raise ValueError("Expected 1 to 32 output endpoints")
        outputs = [endpoint(value, models, "output") for value in job["outputs"]]
        headings = [f"{name}.{variable.name}" for name, variable in outputs]
        if len(set(headings)) != len(headings):
            raise ValueError("Output endpoints must be distinct")
        requested = [(name, variable.valueReference) for name, variable in outputs]
        links = [link for group in incoming.values() for link in group]
        observed = dict.fromkeys([*requested, *(link.source for link in links)])
        with ExitStack() as cleanup:
            instances = {}

            def sample_live(name, reference):
                return read_real(instances[name], reference)

            for name in order:
                model = models[name]
                description = model["description"]
                directory = extract(str(model["snapshot"]), str(model["snapshot"].parent / "extracted"))
                instance = FMU2Slave(guid=description.guid, unzipDirectory=directory,
                                     modelIdentifier=description.coSimulation.modelIdentifier, instanceName=name)
                instance.instantiate()
                cleanup.callback(instance.freeInstance)
                instances[name] = model["instance"] = instance
                instance.setupExperiment(startTime=0, stopTime=stop)
                starts = model["starts"]
                if starts:
                    instance.setReal([model["variables"][signal].valueReference for signal in starts],
                                     list(starts.values()))
                set_network_inputs(model, incoming[name], sample_live, 0., np, initialize=True)
                instance.enterInitializationMode()
                instance.exitInitializationMode()
            with (Path("signals.csv").open("x", newline="", encoding="utf-8") as stream,
                  Path("connections.csv").open("x", newline="", encoding="utf-8") as exchange):
                writer = csv.writer(stream)
                writer.writerow(["timeSeconds", *headings])
                transfers = csv.writer(exchange)
                transfers.writerow(["timeSeconds", *(link.label for link in links)])
                for step in range(steps + 1):
                    time = step * dt
                    # FMI 2.0 Co-Simulation forbids reading outputs after writing inputs
                    # until the instance has advanced. Sample the whole network first.
                    values = {signal: sample_live(*signal) for signal in observed}
                    writer.writerow([time, *(values[signal] for signal in requested)])
                    if step == steps:
                        break
                    transfers.writerow([time, *(values[link.source] for link in links)])

                    def sample_cached(name, reference):
                        return values[name, reference]

                    for name in order:
                        set_network_inputs(models[name], incoming[name], sample_cached, time, np)
                    for name in order:
                        instances[name].doStep(currentCommunicationPoint=time, communicationStepSize=dt)
            for name in reversed(order):
                instances[name].terminate()
    return {"models": {name: {"modelId": model["modelId"], "sha256": model["digest"],
                             **({"assetId": model["assetId"]} if model["assetId"] is not None else {})}
                       for name, model in models.items()},
            "connectionCount": len(job["connections"]), "samples": steps + 1, "stopSeconds": stop,
            "exchangeMethod": "explicit-fixed-step",
            "connections": [{"link": link.label, "unit": link.unit, "initialValue": link.initial} for link in links],
            "units": {heading: units(variable) for heading, (_, variable) in zip(headings, outputs)},
            "files": [request.name, "signals.csv", "connections.csv"]}
