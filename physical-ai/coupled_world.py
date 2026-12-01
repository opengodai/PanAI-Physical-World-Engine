"""Run a declared participant graph through the shared transactional engine."""

import csv
from contextlib import ExitStack
import hashlib
from importlib.metadata import version
from importlib.util import find_spec
import json
import os
from pathlib import Path
import platform
import runpy
import tempfile


pair = runpy.run_path(str(Path(__file__).with_name("physical_ai_fmi_tank.py")))
graph, tank_api, fmi_api = (pair[key] for key in ("runtime", "tank_api", "fmi_api"))
record, integer, unique = (pair[key] for key in ("record", "integer", "unique"))
TankParticipant, FmiController, CouplingRuntime = (
    pair[key] for key in ("TankParticipant", "FmiController", "CouplingRuntime"))
SCHEMA = "panai.coupled-world-checkpoint.v1"
CHECKPOINT_LIMIT = 32768
RECOVERY = "coupled-world-recovery.json"


def checkpoint_content(exchange, digest):
    state = {"schema": SCHEMA, "modelSha256": digest, "elapsedSeconds": exchange.elapsed,
             "participants": exchange.checkpoint()}
    content = json.dumps(state, allow_nan=False, separators=(",", ":")).encode()
    if len(content) > CHECKPOINT_LIMIT:
        raise ValueError("Graph checkpoint exceeds the 32 KiB transfer budget")
    return content


def publish_recovery(content):
    with tempfile.NamedTemporaryFile(prefix=".coupled-recovery-", dir=Path.cwd(), delete=False) as stream:
        staged = Path(stream.name)
        try:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            staged.replace(RECOVERY)
        finally:
            staged.unlink(missing_ok=True)


def run_job(_backend, _device, request):
    case = json.loads(request.read_bytes(), object_pairs_hook=unique)
    edges, rules, interfaces = graph["compile_declaration"](case)
    if "resumeFrom" in case:
        raise ValueError("Resolve resumeFrom through the workbench before running the native solver")
    isolated = case.get("execution") == "process-isolated"
    if isolated:
        RemoteParticipant = runpy.run_path(str(Path(__file__).with_name("physical_ai_coupling_process.py")),
                                           init_globals={"graph": graph})["RemoteParticipant"]
    policy = graph["event_policy"](case["eventPolicy"]) if "eventPolicy" in case else None
    entries = dict(sorted(case["participants"].items()))
    kinds = {entry["kind"] for entry in entries.values()}
    runtime_versions = [platform.system(), platform.machine()]
    if "fmi-controller" in kinds:
        if not Path(os.environ.get("PANAI_FMI_REGISTRY", "")).is_absolute():
            raise ValueError("An FMI participant requires a trusted PANAI_FMI_REGISTRY file")
    if "fmi-controller" in kinds and not isolated:
        if find_spec("fmpy") is None:
            raise ValueError("FMI participants require FMPy in the coupled-world environment")
        from fmpy import extract, read_model_description
        from fmpy.fmi2 import FMU2Slave
        runtime_versions.append(version("fmpy"))
    if "battery" in kinds:
        if not isolated and find_spec("pybamm") is None:
            raise ValueError("Battery participants require PyBaMM in the coupled-world environment")
        power = runpy.run_path(str(Path(__file__).with_name("physical_ai_coupled_power.py")), init_globals={"pair": pair})
        if not isolated:
            runtime_versions.append(["pybamm", version("pybamm")])
    states, elapsed, checkpoint = None, 0, case.get("resume")
    if "resume" in case:
        record(checkpoint, ("schema", "modelSha256", "elapsedSeconds", "participants"))
        if checkpoint["schema"] != SCHEMA or len(json.dumps(checkpoint).encode()) > CHECKPOINT_LIMIT:
            raise ValueError("Invalid or oversized coupled-world checkpoint")
        states = record(checkpoint["participants"], tuple(entries))
        elapsed = integer(checkpoint["elapsedSeconds"], 0, 10**12)
    width = case["stepSeconds"]
    if "battery" in kinds and (elapsed % width or elapsed + case["steps"] * width > min(512 * width, 604800)):
        raise ValueError("Battery graph exceeds its total 512-window or seven-day clock budget")
    level_sources = {target: source for source, _, target, port in edges if port == "level"}
    loaded, digests, instances = {}, {}, {}
    plants, batteries, schedules, reused = {}, {}, {}, set()
    workers, controls = {}, {}
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as staging, ExitStack() as stack:
        for name, entry in entries.items():
            if entry["kind"] in ("tank", "electric-tank", "controlled-electric-tank"):
                spec = {**entry["model"], "tankId": entry["assetId"]}
                efficiency = spec.pop("busEfficiency", None)
                model, digest = tank_api["tank_model"](spec)
                schedules[name] = pair["forcing_schedule"](entry["forcing"], model)
                plant_input = {**spec, "checkpoint": states[name]} if states is not None else spec
                plants[name] = (TankParticipant(plant_input, model, digest) if efficiency is None else
                                power["ElectricTank"](plant_input, model, digest, efficiency,
                                                      controlled=entry["kind"] == "controlled-electric-tank"))
            elif entry["kind"] == "battery":
                spec = {**entry["model"], "batteryId": entry["assetId"]}
                cutoff = spec.pop("disconnectBelowCellVoltageV")
                if isolated:
                    battery = RemoteParticipant(name, entry["kind"], {"spec": spec, "cutoff": cutoff, "width": width,
                                                "localize": policy is not None}, staging, stack)
                    batteries[name] = battery
                    workers[name] = battery.identity
                    digest = battery.identity["sha256"]
                else:
                    batteries[name] = power["BatteryParticipant"](spec, cutoff, width, localize=policy is not None)
                    digest = hashlib.sha256(json.dumps(entry["model"], sort_keys=True, separators=(",", ":"),
                                                       allow_nan=False).encode()).hexdigest()
            else:
                spec = {**entry["model"], "assetId": entry["assetId"]}
                pair["validate_controller"](spec)
                if isolated:
                    loaded[name] = spec
                    continue
                folder = Path(staging) / ("participant-" + name)
                folder.mkdir()
                snapshot, digest, description, variables = fmi_api["model_snapshot"](
                    spec["modelId"], folder, read_model_description)
                caps = description.coSimulation
                if not (caps.canGetAndSetFMUstate and caps.canSerializeFMUstate):
                    raise ValueError(f"Participant {name} cannot save and restore its FMI state")
                if policy is not None and not caps.canHandleVariableCommunicationStepSize:
                    raise ValueError(f"Participant {name} cannot advance on event-aligned variable communication steps")
                if caps.canBeInstantiatedOnlyOncePerProcess and digest in reused:
                    raise ValueError(f"Participant {name} cannot share this FMU in one process")
                reused.add(digest)
                loaded[name] = (spec, snapshot, description, variables)
            digests[name] = digest
        for name, controller in loaded.items():
            if isolated:
                level = plants[level_sources[name]].observe()["level"]
                remote = RemoteParticipant(name, "fmi-controller", {"spec": controller, "initialLevel": level,
                                           "localize": policy is not None}, staging, stack)
                controls[name] = remote
                workers[name] = remote.identity
                digests[name] = remote.identity["sha256"]
        if isolated:
            runtime_versions.append({name: {key: value for key, value in meta.items() if key != "pid"}
                                     for name, meta in workers.items()})
        identity = {**graph["declaration_identity"](case, edges, rules, interfaces), "modelDigests": digests,
                    "runtime": runtime_versions, "schema": SCHEMA}
        digest = hashlib.sha256(json.dumps(identity, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()
        if checkpoint is not None and checkpoint["modelSha256"] != digest:
            raise ValueError("Checkpoint does not match this topology, model versions, conservation rules or clock")
        for name, (spec, snapshot, description, variables) in (loaded.items() if not isolated else ()):
            directory = extract(str(snapshot), str(snapshot.parent / "extracted"))
            instance = FMU2Slave(guid=description.guid, unzipDirectory=directory,
                                modelIdentifier=description.coSimulation.modelIdentifier, instanceName=name)
            level = plants[level_sources[name]].observe()["level"]
            controls[name] = FmiController(instance, spec, description, variables, level, stack)
            instances[name] = instance
        participants = {**plants, **controls, **batteries}
        models = {name: participants[name] for name in entries}
        exchange = (CouplingRuntime.from_checkpoint(models, edges, elapsed, states, rules, interfaces) if states is not None
                    else CouplingRuntime(models, edges, balance_rules=rules, interface_rules=interfaces))
        if isolated:
            with Path("coupled-world-workers.json").open("x", encoding="utf-8") as stream:
                json.dump(workers, stream, allow_nan=False)
        result = run_windows(request, case, exchange, plants, schedules, digest, digests, policy, isolated)
        for instance in reversed(list(instances.values())):
            instance.terminate()
    return result


def run_windows(request, case, exchange, plants, schedules, digest, digests, policy, isolated):
    table, trace = "coupled-world-state.csv", "coupled-world-exchange.jsonl"
    start, maximum = exchange.elapsed, 0.
    electric = {}
    electrical_events = []
    fragments = 0
    max_energy = max_service = 0.
    assets = {name: item["assetId"] for name, item in case["participants"].items()}
    initial_water = {name: plant.model.totals.copy() for name, plant in plants.items()}
    minimum_levels = {name: plant.observe()["level"] for name, plant in plants.items()}
    with (Path(table).open("x", newline="", encoding="utf-8") as stream,
          Path(trace).open("x", encoding="utf-8") as log):
        writer = csv.writer(stream)
        writer.writerow(("assetId", "timeSeconds", "levelM", "volumeM3"))
        for name, plant in plants.items():
            writer.writerow((assets[name], start, plant.observe()["level"], plant.model.volume))
        if isolated:
            commit_boundary(exchange, digest, stream, log)
        for step in range(case["steps"]):
            width = case["stepSeconds"]
            forcing = {name: values[step] for name, values in schedules.items()}
            windows = exchange.advance_event_window(width, forcing, policy) if policy else [exchange.advance(width, forcing)]
            next_checkpoint = checkpoint_content(exchange, digest) if isolated else None
            for window in windows:
                fragments += 1
                maximum = max(maximum, max((abs(item["residual"]) for row in window["balances"].values()
                                            for item in row), default=0.))
                residual, service = record_electrical(window, assets, electric, electrical_events)
                max_energy = max(max_energy, residual)
                max_service = max(max_service, service)
                log.write(json.dumps(window, allow_nan=False, separators=(",", ":")) + "\n")
                for name in plants:
                    level, diagnostics = window["after"][name]["level"], window["diagnostics"][name]
                    minimum_levels[name] = min(minimum_levels[name], level,
                                               *(event["levelM"] for event in diagnostics["switches"]))
                    writer.writerow((assets[name], window["stopSeconds"], level, diagnostics["volumeM3"]))
            if isolated:
                commit_boundary(exchange, digest, stream, log, next_checkpoint)
    checkpoint = "coupled-world-checkpoint.json"
    with Path(checkpoint).open("xb") as stream:
        stream.write(Path(RECOVERY).read_bytes() if isolated else checkpoint_content(exchange, digest))
    files = [request.name, table, trace, checkpoint]
    if isolated:
        files.extend([RECOVERY, "coupled-world-workers.json"])
    if electric:
        event_file = "coupled-world-undervoltage.json"
        with Path(event_file).open("x", encoding="utf-8") as stream:
            json.dump({"schema": "panai.coupled-undervoltage-events.v1", "startSeconds": start,
                       "stopSeconds": exchange.elapsed, "events": electrical_events}, stream, allow_nan=False,
                      separators=(",", ":"))
        files.append(event_file)
    water = {}
    for name, plant in plants.items():
        previous, current = initial_water[name], plant.model.totals
        water[assets[name]] = {"deliveredM3": current["servedM3"] - previous["servedM3"],
                               "unmetM3": current["unmetM3"] - previous["unmetM3"],
                               "naturalInM3": current["naturalInM3"] - previous["naturalInM3"],
                               "minimumLevelM": minimum_levels[name],
                               "pumpConsumedWh": 1000 * (current["energyKWh"] - previous["energyKWh"])}
    account_file = "coupled-world-accounts.json"
    with Path(account_file).open("x", encoding="utf-8") as stream:
        json.dump({"schema": "panai.coupled-world-accounts.v1", "modelSha256": digest, "startSeconds": start,
                   "stopSeconds": exchange.elapsed, "water": water, "electrical": electric}, stream,
                  allow_nan=False, separators=(",", ":"))
    files.append(account_file)
    return {"modelSha256": digest, "modelDigests": digests, "startSeconds": start, "stopSeconds": exchange.elapsed,
            "windowCount": case["steps"], "assets": assets, "maximumWaterBalanceResidualM3": maximum,
            **({"communicationFragmentCount": fragments, "eventPolicy": case["eventPolicy"]} if policy else {}),
            **({"electricalInterfaces": electric, "maximumElectricalBalanceResidualWh": max_energy,
                "maximumElectricalServiceResidualWh": max_service} if electric else {}),
            "finalTankLevelsM": {assets[name]: plant.observe()["level"] for name, plant in plants.items()},
            "files": files}


def commit_boundary(exchange, digest, stream, log, content=None):
    content = checkpoint_content(exchange, digest) if content is None else content
    for handle in (stream, log):
        handle.flush()
        os.fsync(handle.fileno())
    publish_recovery(content)


def record_electrical(window, assets, electric, electrical_events):
    max_energy = max_service = 0.
    for balance in window.get("interfaceBalances", []):
        participant = balance["source"]
        allocation = window["windowAllocations"][participant]["supply"]
        account = electric.setdefault(balance["id"], {"batterySuppliedWh": 0., "pumpConsumedWh": 0.,
                                                       "busLossWh": 0., "unservedWh": 0., "waterDeliveredM3": 0.,
                                                       "undervoltageEvents": [], "maximumWindowMeanSuppliedW": 0.})
        for key, value in balance["terms"].items():
            account[key] += abs(value)
        account["unservedWh"] += allocation["unservedWh"]
        account["maximumWindowMeanSuppliedW"] = max(account["maximumWindowMeanSuppliedW"], allocation["meanSuppliedPowerW"])
        account["waterDeliveredM3"] -= window["balances"][balance["target"]][0]["terms"]["servedM3"]
        events = [event for event in window.get("events", ()) if event["participant"] == participant]
        if allocation["undervoltage"] is not None:
            events.append(allocation["undervoltage"])
        for event in events:
            account["undervoltageEvents"].append(event)
            electrical_events.append({"assetId": assets[participant], "interfaceId": balance["id"], **event})
        max_energy = max(max_energy, abs(balance["residual"]))
        max_service = max(max_service, abs(balance["service"]["residual"]))
    return max_energy, max_service
