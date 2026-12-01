"""Couple a registered FMI controller to the native PanAI tank solver."""

import base64
import csv
from contextlib import ExitStack
import hashlib
from importlib.metadata import version
import json
import math
import platform
from pathlib import Path
import re
import runpy
import tempfile


def sibling(filename):
    return runpy.run_path(str(Path(__file__).with_name(filename)))


tank_api = sibling("physical_ai_tank_loop.py")
fmi_api = sibling("physical_ai_fmi.py")
runtime = sibling("physical_ai_coupling_runtime.py")
record, scalar, integer, unique = (tank_api[name] for name in ("record", "scalar", "integer", "unique_object"))
WATER_LEVEL, PUMP_ENABLE, Balance, CouplingRuntime = (
    runtime[name] for name in ("WATER_LEVEL", "PUMP_ENABLE", "Balance", "CouplingRuntime"))
SCHEMA = "panai.cross-solver-checkpoint.v1"
CHECKPOINT_LIMIT = 32768
LINKS = (("tank", "level", "controller", "level"), ("controller", "enable", "tank", "enable"))


class TankParticipant:
    inputs = {"enable": PUMP_ENABLE}
    outputs = {"level": WATER_LEVEL}

    def __init__(self, request, model, digest):
        self.model = tank_api["TankLoop"](request, model, digest)
        self.model.switch_at(self.model.elapsed)
        self.model.events.clear()

    @property
    def elapsed(self):
        return self.model.elapsed

    def observe(self):
        return {"level": self.model.volume / self.model.area}

    def capture(self, _stack):
        return self.model.fork()

    def restore(self, snapshot):
        self.model = snapshot

    def checkpoint(self):
        state = self.model.checkpoint()
        boundary = round(state["elapsedSeconds"])
        if not math.isclose(state["elapsedSeconds"], boundary, abs_tol=1e-8, rel_tol=0.):
            raise ValueError("Tank checkpoints require an integer-second nominal boundary")
        return {**state, "elapsedSeconds": boundary}

    def restore_checkpoint(self, state, elapsed):
        model = self.model
        replacement = tank_api["TankLoop"]({"checkpoint": state}, model.model, model.digest)
        if replacement.elapsed != elapsed:
            raise ValueError("Tank checkpoint differs from the common clock")
        self.model = replacement

    def advance(self, start, width, inputs, forcing):
        model = self.model
        inflow, demand, allowed = forcing
        initial, totals = model.volume, model.totals.copy()
        model.advance(width, inflow, demand, allowed, powered=inputs["enable"])
        terms = {name: sign * (model.totals[name] - totals[name])
                 for name, sign in (("naturalInM3", 1), ("pumpInM3", 1), ("servedM3", -1), ("overflowM3", -1))}
        terms["storageChangeM3"] = initial - model.volume
        switches, model.events = model.events, []
        diagnostics = {"volumeM3": model.volume, "pumpRequested": model.on,
                       "pumpEnergyKWh": model.totals["energyKWh"] - totals["energyKWh"], "switches": switches}
        return diagnostics, (Balance("water-volume", "m3", terms, 1e-8, 1e-9),)


class FmiController:
    inputs = {"level": WATER_LEVEL}
    outputs = {"enable": PUMP_ENABLE}

    def __init__(self, instance, spec, description, variables, initial_level, stack):
        self.instance = instance
        self.elapsed = 0
        inlet = variables.get(spec["levelInput"])
        if inlet is None or inlet.causality != "input":
            raise ValueError("Controller levelInput must name a Real FMU input")
        inlet_unit = fmi_api["units"](inlet)
        if inlet_unit != "m" and not (inlet_unit is None and spec.get("untypedLevelUnit") == "m"):
            raise ValueError("Controller levelInput requires metres")
        self.level_reference = inlet.valueReference
        command = spec["command"]
        output = next((item for item in description.modelVariables if item.name == command["output"]), None)
        if output is None or output.causality != "output":
            raise ValueError("Controller command must name an FMU output")
        self.command_reference = output.valueReference
        self.command = command
        if "threshold" in command:
            if output.type != "Real" or fmi_api["units"](output) not in (None, command["unit"]):
                raise ValueError("Threshold control requires a Real FMU output in the declared unit")
        elif output.type != "Boolean":
            raise ValueError("Controller output must be Boolean or have an explicit threshold")
        instance.instantiate()
        stack.callback(instance.freeInstance)
        instance.setupExperiment(startTime=0)
        starts = fmi_api["signal_values"](spec.get("startValues", {}), variables, {"parameter", "input"})
        if spec["levelInput"] in starts:
            raise ValueError("The tank drives the controller level input")
        if starts:
            instance.setReal([variables[name].valueReference for name in starts], list(starts.values()))
        instance.setReal([self.level_reference], [initial_level])
        instance.enterInitializationMode()
        instance.exitInitializationMode()

    def signal(self):
        if "threshold" in self.command:
            return fmi_api["read_real"](self.instance, self.command_reference)
        value, = self.instance.getBoolean([self.command_reference])
        return bool(value)

    def observe(self):
        signal = self.signal()
        if "threshold" not in self.command:
            return {"enable": signal}
        threshold = self.command["threshold"]
        return {"enable": signal <= threshold if self.command["direction"] == "at-or-below" else signal >= threshold}

    def capture(self, stack):
        state = self.instance.getFMUstate()
        if not state:
            raise RuntimeError("Controller FMU did not return a rollback state")
        stack.callback(self.instance.freeFMUstate, state)
        return state, self.elapsed

    def restore(self, snapshot):
        state, self.elapsed = snapshot
        self.instance.setFMUstate(state)

    def restore_checkpoint(self, checkpoint, elapsed):
        record(checkpoint, ("encoding", "state"))
        encoded = checkpoint["state"]
        if checkpoint["encoding"] != "fmi2-base64" or not isinstance(encoded, str):
            raise ValueError("Invalid serialized FMI controller state")
        content = base64.b64decode(encoded, validate=True)
        if not content:
            raise ValueError("Empty serialized FMI controller state")
        state = self.instance.deSerializeFMUstate(content)
        if not state:
            raise ValueError("Controller FMU could not deserialize its state")
        try:
            self.restore((state, elapsed))
        finally:
            self.instance.freeFMUstate(state)

    def checkpoint(self):
        with ExitStack() as stack:
            state, _ = self.capture(stack)
            encoded = base64.b64encode(self.instance.serializeFMUstate(state)).decode("ascii")
        return {"encoding": "fmi2-base64", "state": encoded}

    def advance(self, start, width, inputs, _forcing):
        self.instance.setReal([self.level_reference], [inputs["level"]])
        self.instance.doStep(currentCommunicationPoint=start, communicationStepSize=width,
                             noSetFMUStatePriorToCurrentPoint=False)
        self.elapsed += width
        return {"output": self.signal()}, ()


def validate_controller(spec):
    record(spec, ("assetId", "modelId", "levelInput", "command"), ("untypedLevelUnit", "startValues"))
    if not isinstance(spec["assetId"], str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", spec["assetId"]):
        raise ValueError("Controller needs a stable world asset ID")
    if not isinstance(spec["levelInput"], str) or spec.get("untypedLevelUnit", "m") != "m":
        raise ValueError("Controller requires a named level input in metres")
    command = record(spec["command"], ("output",), ("threshold", "direction", "unit"))
    if not isinstance(command["output"], str):
        raise ValueError("Controller requires a named command output")
    if "threshold" in command:
        scalar(command["threshold"], -1e100, 1e100)
        if (command.get("direction") not in ("at-or-below", "at-or-above") or
                not isinstance(command.get("unit"), str) or not command["unit"]):
            raise ValueError("A Real threshold needs a direction and output unit")
    elif "direction" in command or "unit" in command:
        raise ValueError("Direction and unit are only valid for a Real threshold")


def forcing_schedule(periods, model):
    if not isinstance(periods, list) or not 1 <= len(periods) <= 256:
        raise ValueError("Provide 1 to 256 forcing periods")
    schedule = []
    for period in periods:
        record(period, ("steps", "inflowM3PerHour", "demandM3PerHour"), ("valveOpenFraction",))
        count = integer(period["steps"], 1, 10000 - len(schedule))
        inflow = scalar(period["inflowM3PerHour"], 0, 1e6) / 3600
        demand = scalar(period["demandM3PerHour"], 0, 1e6) / 3600
        outlet = model["outletFlowM3PerHour"]
        if "valveOpenFraction" in period and outlet is None:
            raise ValueError("A valve command requires a rated outlet")
        opening = scalar(period.get("valveOpenFraction", 1.), 0, 1)
        allowed = min(demand, outlet * opening / 3600) if outlet is not None else demand
        schedule.extend([(inflow, demand, allowed)] * count)
    return schedule


def run_job(_backend, _device, request):
    from fmpy import extract, read_model_description
    from fmpy.fmi2 import FMU2Slave

    case = record(json.loads(request.read_bytes(), object_pairs_hook=unique),
                  ("schemaVersion", "tank", "controller", "stepSeconds", "periods"), ("resume",))
    integer(case["schemaVersion"], 1, 1)
    dt = integer(case["stepSeconds"], 1, 3600)
    tank = record(case["tank"], ("tankId", "tank", "pump", "controller"), ("outlet", "initial", "startAt"))
    controller = case["controller"]
    validate_controller(controller)
    model, tank_sha = tank_api["tank_model"](tank)
    if model["tankId"] == controller["assetId"]:
        raise ValueError("Tank and controller must have distinct world asset IDs")
    forcing = forcing_schedule(case["periods"], model)
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as temporary, ExitStack() as stack:
        snapshot, fmu_sha, description, variables = fmi_api["model_snapshot"](
            controller["modelId"], Path(temporary), read_model_description)
        capabilities = description.coSimulation
        if not (capabilities.canGetAndSetFMUstate and capabilities.canSerializeFMUstate):
            raise ValueError("Controller FMU must support state capture, rollback and serialization")
        identity = {"solver": "fmi-tank-v1", "tankSha256": tank_sha, "controllerSha256": fmu_sha,
                    "controller": controller, "stepSeconds": dt,
                    "runtime": [platform.system(), platform.machine(), version("fmpy")]}
        digest = hashlib.sha256(json.dumps(identity, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()
        saved = case.get("resume")
        elapsed = 0
        if ("initial" in tank) == (saved is not None):
            raise ValueError("Provide either initial tank state or a joint checkpoint, without both")
        if saved is not None:
            record(saved, ("schema", "modelSha256", "elapsedSeconds", "participants"))
            if (saved["schema"] != SCHEMA or saved["modelSha256"] != digest or
                    len(json.dumps(saved, separators=(",", ":")).encode()) > CHECKPOINT_LIMIT):
                raise ValueError("Joint checkpoint does not match the models, roles, bindings and clock")
            states = record(saved["participants"], ("tank", "controller"))
            elapsed = integer(saved["elapsedSeconds"], 0, 10**12)
            tank = {**tank, "checkpoint": states["tank"]}
        plant = TankParticipant(tank, model, tank_sha)
        directory = extract(str(snapshot), str(Path(temporary) / "extracted"))
        instance = FMU2Slave(guid=description.guid, unzipDirectory=directory,
                            modelIdentifier=capabilities.modelIdentifier, instanceName="panai-controller")
        control = FmiController(instance, controller, description, variables, plant.observe()["level"], stack)
        participants = {"tank": plant, "controller": control}
        exchange = (CouplingRuntime.from_checkpoint(participants, LINKS, elapsed, states) if saved is not None
                    else CouplingRuntime(participants, LINKS))
        result = run_windows(exchange, dt, forcing, plant, request, digest)
        instance.terminate()
    return result


def run_windows(exchange, dt, forcing, tank, request, digest):
    table, trace, checkpoint = "coupled-tank-state.csv", "coupled-exchange.jsonl", "coupled-checkpoint.json"
    start, maximum = exchange.elapsed, 0.
    with (Path(table).open("x", encoding="utf-8", newline="") as stream,
          Path(trace).open("x", encoding="utf-8") as log):
        writer = csv.writer(stream)
        writer.writerow(("timeSeconds", "levelM", "volumeM3", "controllerEnable", "windowBalanceResidualM3"))
        before = exchange.observe()
        writer.writerow((start, before["tank"]["level"], tank.model.volume, before["controller"]["enable"], 0.))
        for flows in forcing:
            window = exchange.advance(dt, {"tank": flows})
            residual = window["balances"]["tank"][0]["residual"]
            maximum = max(maximum, abs(residual))
            log.write(json.dumps(window, separators=(",", ":"), allow_nan=False) + "\n")
            writer.writerow((exchange.elapsed, window["after"]["tank"]["level"], tank.model.volume,
                             window["after"]["controller"]["enable"], residual))
    content = json.dumps({"schema": SCHEMA, "modelSha256": digest, "elapsedSeconds": exchange.elapsed,
                          "participants": exchange.checkpoint()}, separators=(",", ":"), allow_nan=False)
    if len(content.encode()) > CHECKPOINT_LIMIT:
        raise ValueError("Joint checkpoint exceeds the 32 KiB inline transfer budget")
    with Path(checkpoint).open("x", encoding="utf-8") as stream:
        stream.write(content)
    return {"modelSha256": digest, "startSeconds": start, "stopSeconds": exchange.elapsed,
            "windowCount": len(forcing), "maximumWaterBalanceResidualM3": maximum,
            "finalLevelM": tank.observe()["level"], "finalVolumeM3": tank.model.volume,
            "files": [request.name, table, trace, checkpoint]}
