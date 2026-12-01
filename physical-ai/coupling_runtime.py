"""Transactional synchronous exchange for independently implemented solvers."""

from contextlib import ExitStack
from dataclasses import asdict, dataclass, replace
import math
import re
from typing import Protocol


@dataclass(frozen=True)
class Port:
    quantity: str
    unit: str
    shape: str = "scalar"
    time_kind: str = "point"
    reference_frame: str = "none"


@dataclass(frozen=True)
class Balance:
    quantity: str
    unit: str
    terms: dict
    absolute_tolerance: float
    relative_tolerance: float

    def verify(self):
        if not all(math.isfinite(value) for value in self.terms.values()):
            raise ValueError(f"{self.quantity} balance contains a nonfinite term")
        residual = math.fsum(self.terms.values())
        tolerance = self.absolute_tolerance + self.relative_tolerance * math.fsum(map(abs, self.terms.values()))
        if abs(residual) > tolerance:
            raise RuntimeError(f"{self.quantity} balance residual {residual:g} {self.unit} exceeds {tolerance:g}")
        return {"quantity": self.quantity, "unit": self.unit, "terms": self.terms,
                "residual": residual, "tolerance": tolerance}


@dataclass(frozen=True)
class BalanceRule:
    id: str
    participant: str
    quantity: str
    unit: str
    absolute_tolerance: float
    relative_tolerance: float


@dataclass(frozen=True)
class InterfaceBalanceRule:
    id: str
    source: str
    target: str
    absolute_tolerance: float
    relative_tolerance: float


@dataclass(frozen=True)
class Adapter:
    inputs: dict[str, Port]
    outputs: dict[str, Port]
    asset_kinds: tuple[str, ...]
    balances: dict[str, str]


WATER_LEVEL = Port("water-level", "m", reference_frame="tank-base")
PUMP_ENABLE = Port("pump-enable", "1", "boolean")
POWER_REQUEST = Port("electrical-demand", "Wh", "power-request", "window-proposal")
POWER_SUPPLY = Port("electrical-supply", "Wh", "power-allocation", "window-allocation")
ADAPTERS = {
    "tank": Adapter({"enable": PUMP_ENABLE}, {"level": WATER_LEVEL}, ("tank", "water-body"), {"water-volume": "m3"}),
    "fmi-controller": Adapter({"level": WATER_LEVEL}, {"enable": PUMP_ENABLE},
                              ("controller", "control-device", "simulation-object"), {}),
    "electric-tank": Adapter({"supply": POWER_SUPPLY}, {"level": WATER_LEVEL, "demand": POWER_REQUEST},
                             ("tank", "water-body"), {"water-volume": "m3"}),
    "controlled-electric-tank": Adapter({"enable": PUMP_ENABLE, "supply": POWER_SUPPLY},
                                        {"level": WATER_LEVEL, "demand": POWER_REQUEST},
                                        ("tank", "water-body"), {"water-volume": "m3"}),
    "battery": Adapter({"demand": POWER_REQUEST}, {"supply": POWER_SUPPLY}, ("battery", "battery-pack"), {}),
}


def declared_adapter_metadata():
    def port_data(port):
        return {"quantity": port.quantity, "unit": port.unit, "shape": port.shape,
                "timeKind": port.time_kind, "referenceFrame": port.reference_frame}
    return {kind: {"inputs": {name: port_data(port) for name, port in adapter.inputs.items()},
                   "outputs": {name: port_data(port) for name, port in adapter.outputs.items()},
                   "assetKinds": adapter.asset_kinds, "balances": adapter.balances}
            for kind, adapter in ADAPTERS.items()}


def validate_connections(participants, connections):
    drivers = set()
    for source, output, target, input_port in connections:
        offered = participants[source].outputs.get(output)
        expected = participants[target].inputs.get(input_port)
        if offered is None or expected is None:
            raise ValueError(f"Unknown physical port: {source}.{output} -> {target}.{input_port}")
        if offered != expected:
            mismatch = ", ".join(key for key, value in asdict(offered).items() if value != getattr(expected, key))
            raise ValueError(f"Incompatible physical ports: {source}.{output} -> {target}.{input_port} ({mismatch})")
        address = (target, input_port)
        if address in drivers:
            raise ValueError(f"Multiple drivers for {target}.{input_port}")
        drivers.add(address)
    declared = {(name, port) for name, participant in participants.items() for port in participant.inputs}
    if missing := declared - drivers:
        raise ValueError(f"Missing drivers for {', '.join(f'{name}.{port}' for name, port in sorted(missing))}")


def graph_record(value, required, optional=()):
    if not isinstance(value, dict) or not set(required) <= value.keys() <= set(required) | set(optional):
        raise ValueError(f"Expected graph fields {', '.join(required)}")


def graph_identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
        raise ValueError("Expected a stable graph identifier")
    return value


def graph_endpoint(value, participants):
    if not isinstance(value, list) or len(value) != 2:
        raise ValueError("A connection endpoint is [participant, port]")
    role, port = map(graph_identifier, value)
    if role not in participants:
        raise ValueError(f"Connection references unknown participant {role}")
    return role, port


def compile_declaration(case, *, resuming=None):
    graph_record(case, ("schemaVersion", "participants", "connections", "balances", "stepSeconds", "steps"),
                 ("resume", "resumeFrom", "interfaceBalances", "eventPolicy", "execution"))
    if type(case["schemaVersion"]) is not int or case["schemaVersion"] != 1:
        raise ValueError("Expected coupled-world schema version 1")
    for key, limit in (("stepSeconds", 3600), ("steps", 10000)):
        if type(case[key]) is not int or not 1 <= case[key] <= limit:
            raise ValueError(f"{key} must be an integer between 1 and {limit}")
    entries = case["participants"]
    if not isinstance(entries, dict) or not 2 <= len(entries) <= 8:
        raise ValueError("Declare 2 to 8 participants")
    if resuming is None:
        resuming = "resume" in case
    if "execution" in case and case["execution"] != "process-isolated":
        raise ValueError("The only explicit coupled-world execution mode is process-isolated")
    adapters = {}
    assets = set()
    for name, item in entries.items():
        graph_identifier(name)
        graph_record(item, ("kind", "assetId", "model"), ("forcing",))
        kind = graph_identifier(item["kind"])
        asset = graph_identifier(item["assetId"])
        if kind not in ADAPTERS:
            raise ValueError(f"Participant {name} has an unsupported adapter {kind}")
        if asset in assets or not isinstance(item["model"], dict):
            raise ValueError("Each participant needs a distinct world asset and a model object")
        assets.add(asset)
        adapters[name] = ADAPTERS[kind]
        if kind in ("tank", "electric-tank", "controlled-electric-tank"):
            required = ("tank", "pump", "controller") + (("busEfficiency",) if kind != "tank" else ())
            graph_record(item["model"], required, ("initial", "outlet", "startAt"))
            if kind != "tank":
                efficiency = item["model"]["busEfficiency"]
                if type(efficiency) not in (int, float) or not .01 <= efficiency <= 1.:
                    raise ValueError(f"Tank {name} bus efficiency must be between 0.01 and 1")
            if ("initial" in item["model"]) == resuming:
                raise ValueError(f"Tank {name} needs its initial state only for a fresh run")
            forcing = item.get("forcing")
            if not isinstance(forcing, list) or not 1 <= len(forcing) <= 256 or any(
                    not isinstance(period, dict) or type(period.get("steps")) is not int
                    or period["steps"] < 1 for period in forcing):
                raise ValueError(f"Tank {name} needs a valid forcing table")
            if sum(period["steps"] for period in forcing) != case["steps"]:
                raise ValueError(f"Tank {name} forcing must cover every communication window")
        elif kind == "fmi-controller":
            graph_record(item["model"], ("modelId", "levelInput", "command"), ("untypedLevelUnit", "startValues"))
            if "forcing" in item:
                raise ValueError(f"Controller {name} receives its inputs exclusively through graph connections")
        else:
            graph_record(item["model"], ("model", "parameterSet", "seriesCells", "parallelCells", "initialSoc",
                                         "temperatureK", "disconnectBelowCellVoltageV"))
            if "forcing" in item or case["steps"] > 512 or case["steps"] * case["stepSeconds"] > 604800:
                raise ValueError(f"Battery {name} requires graph-supplied demand within 512 windows and seven days")
    raw = case["connections"]
    if not isinstance(raw, list) or not 1 <= len(raw) <= 32:
        raise ValueError("Declare 1 to 32 physical connections")
    connections = []
    for link in raw:
        graph_record(link, ("from", "to"))
        connections.append((*graph_endpoint(link["from"], entries), *graph_endpoint(link["to"], entries)))
    validate_connections(adapters, connections)

    raw_balances = case["balances"]
    if not isinstance(raw_balances, list) or len(raw_balances) > 16:
        raise ValueError("Declare at most 16 conservation balances")
    rules = []
    used = set()
    names = set()
    for item in raw_balances:
        graph_record(item, ("id", "participant", "quantity", "unit", "absoluteTolerance", "relativeTolerance"))
        name, participant, quantity = (graph_identifier(item[key]) for key in ("id", "participant", "quantity"))
        key = (participant, quantity)
        unit = adapters[participant].balances.get(quantity) if participant in adapters else None
        if unit is None or item["unit"] != unit or name in names or key in used:
            raise ValueError(f"Conservation rule {name} must name a distinct declared quantity in its native unit")
        absolute, relative = (item[key] for key in ("absoluteTolerance", "relativeTolerance"))
        if (type(absolute) not in (int, float) or not 0 <= absolute <= 1e6 or
                type(relative) not in (int, float) or not 0 <= relative <= .01):
            raise ValueError(f"Conservation rule {name} tolerance is outside its supported range")
        rules.append(BalanceRule(name, participant, quantity, unit, absolute, relative))
        names.add(name)
        used.add(key)
    if used != {(name, quantity) for name, adapter in adapters.items() for quantity in adapter.balances}:
        raise ValueError("Declare a conservation rule for every participant balance")
    interfaces = compile_interface_balances(case.get("interfaceBalances", []), connections, names)
    if "eventPolicy" in case:
        event_policy(case["eventPolicy"])
        if not interfaces:
            raise ValueError("Event localization requires an event-capable electrical interface")
    return tuple(sorted(connections)), tuple(sorted(rules, key=lambda rule: rule.id)), interfaces


def compile_interface_balances(value, connections, names):
    supplies = {(source, target) for source, output, target, port in connections if (output, port) == ("supply", "supply")}
    demands = {(target, source) for source, output, target, port in connections if (output, port) == ("demand", "demand")}
    if supplies != demands or len({source for source, _ in supplies}) != len(supplies):
        raise ValueError("Each electrical supply must have exactly one paired demand and one load")
    if not isinstance(value, list) or len(value) != len(supplies):
        raise ValueError("Declare one electrical interface balance for each supply connection")
    result, used = [], set()
    for item in value:
        graph_record(item, ("id", "source", "target", "quantity", "unit", "absoluteTolerance", "relativeTolerance"))
        name, source, target = (graph_identifier(item[key]) for key in ("id", "source", "target"))
        pair = (source, target)
        absolute, relative = (item[key] for key in ("absoluteTolerance", "relativeTolerance"))
        if (pair not in supplies or pair in used or name in names or item["quantity"] != "electrical-energy"
                or item["unit"] != "Wh" or type(absolute) not in (int, float) or not 0 <= absolute <= 1e6
                or type(relative) not in (int, float) or not 0 <= relative <= .01):
            raise ValueError("Electrical interface balance requires a unique connected supply, quantity and Wh tolerances")
        result.append(InterfaceBalanceRule(name, source, target, absolute, relative))
        used.add(pair)
        names.add(name)
    return tuple(sorted(result, key=lambda rule: rule.id))


def declaration_identity(case, connections, rules, interfaces):
    identity = {"participants": {name: {"kind": item["kind"], "assetId": item["assetId"],
                                    "model": {key: value for key, value in item["model"].items() if key != "initial"}}
                             for name, item in case["participants"].items()},
            "connections": connections, "balances": [asdict(rule) for rule in rules], "stepSeconds": case["stepSeconds"]}
    if interfaces:
        identity["interfaceBalances"] = [asdict(rule) for rule in interfaces]
    if "eventPolicy" in case:
        identity["eventPolicy"] = case["eventPolicy"]
    if "execution" in case:
        identity["execution"] = case["execution"]
    return identity


def event_policy(value):
    graph_record(value, ("mode", "toleranceSeconds", "maxIterations"))
    tolerance, iterations = value["toleranceSeconds"], value["maxIterations"]
    if (value["mode"] != "localize" or type(tolerance) not in (int, float) or not .001 <= tolerance <= 1
            or type(iterations) is not int or not 1 <= iterations <= 32):
        raise ValueError("Event localization needs a tolerance of 0.001 to 1 s and 1 to 32 iterations")
    return float(tolerance), iterations


class TrialEvents(Exception):
    def __init__(self, events):
        super().__init__("A trial detected a window event")
        self.events = events


class Participant(Protocol):
    elapsed: int | float
    inputs: dict[str, Port]
    outputs: dict[str, Port]

    def observe(self) -> dict: ...
    def capture(self, stack: ExitStack): ...
    def restore(self, snapshot) -> None: ...
    def advance(self, start: int | float, width: int | float, inputs: dict, forcing) -> tuple[dict, tuple[Balance, ...]]: ...
    def checkpoint(self) -> dict: ...
    def restore_checkpoint(self, state: dict, elapsed: int) -> None: ...


class CouplingRuntime:
    def __init__(self, participants, connections, elapsed=0, balance_rules=(), interface_rules=()):
        self.participants = participants
        self.elapsed = elapsed
        self.connections = tuple(connections)
        validate_connections(participants, self.connections)
        self.balance_rules = {name: {rule.quantity: rule for rule in balance_rules if rule.participant == name}
                              for name in participants} if balance_rules else {}
        self.interface_rules = interface_rules
        self.verify_clocks(elapsed)

    @classmethod
    def from_checkpoint(cls, participants, connections, elapsed, states, balance_rules=(), interface_rules=()):
        if states.keys() != participants.keys():
            raise ValueError("Checkpoint must contain every participant")
        with ExitStack() as stack:
            snapshots = {name: model.capture(stack) for name, model in participants.items()}
            try:
                for name, model in participants.items():
                    model.restore_checkpoint(states[name], elapsed)
                return cls(participants, connections, elapsed, balance_rules, interface_rules)
            except Exception as error:
                restore_participants(participants, snapshots, f"Checkpoint at {elapsed} s", error)
                raise

    def verify_clocks(self, expected):
        for name, participant in self.participants.items():
            if not math.isclose(participant.elapsed, expected, rel_tol=0., abs_tol=1e-8):
                raise RuntimeError(f"Participant {name} differs from the common clock at {expected} s")

    def observe(self):
        values = {name: participant.observe() for name, participant in self.participants.items()}
        for name, participant in self.participants.items():
            points = {port for port, spec in participant.outputs.items() if spec.time_kind == "point"}
            if values[name].keys() != points:
                raise RuntimeError(f"Participant {name} did not publish all its declared output ports")
            for port, value in values[name].items():
                shape = participant.outputs[port].shape
                valid = type(value) is bool if shape == "boolean" else (
                    type(value) in (int, float) and math.isfinite(value))
                if not valid:
                    raise RuntimeError(f"Invalid {shape} output on {name}.{port}")
        return values

    def route(self, values, inputs, stage):
        for source, output, target, input_port in self.connections:
            if self.participants[source].outputs[output].time_kind == stage:
                inputs[target][input_port] = values[source][output]

    def window_phase(self, method, stage, start, width, inputs, forcing):
        values = {}
        for name, model in self.participants.items():
            ports = {port for port, spec in model.outputs.items() if spec.time_kind == stage}
            if ports:
                outputs = getattr(model, method)(start, width, inputs[name], forcing.get(name))
                if outputs.keys() != ports:
                    raise RuntimeError(f"Participant {name} did not publish all {stage} ports")
                for port, output in outputs.items():
                    validate_power_packet(output, model.outputs[port].shape, width)
                values[name] = outputs
        self.route(values, inputs, stage)
        return values

    def advance(self, width, forcing):
        if type(width) is not int or width <= 0:
            raise ValueError("Communication windows require a positive integer duration")
        return self.advance_fragment(width, forcing)

    def advance_fragment(self, width, forcing, *, localizing=False):
        start = self.elapsed
        if type(width) not in (int, float) or not math.isfinite(width) or width <= 0 or start + width <= start:
            raise ValueError("Communication fragment requires a finite, advancing duration")
        if forcing.keys() - self.participants.keys():
            raise ValueError("Forcing references an unknown participant")
        self.verify_clocks(start)
        before = self.observe()
        inputs = {name: {} for name in self.participants}
        self.route(before, inputs, "point")
        ledger, proposals, allocations = [], {}, {}
        with ExitStack() as stack:
            snapshots = {name: model.capture(stack) for name, model in self.participants.items()}
            balances, diagnostics = {}, {}
            try:
                if self.interface_rules:
                    proposals = self.window_phase("propose", "window-proposal", start, width, inputs, forcing)
                    allocations = self.window_phase("allocate", "window-allocation", start, width, inputs, forcing)
                    if localizing:
                        events = reported_events(allocations, start, start + width)
                        if events:
                            raise TrialEvents(events)
                for name, model in self.participants.items():
                    diagnostics[name], reported = model.advance(start, width, inputs[name], forcing.get(name))
                    balances[name] = self.verify_balances(name, reported)
                ledger = self.verify_interfaces(proposals, allocations, diagnostics)
                self.verify_clocks(start + width)
                after = self.observe()
            except Exception as error:
                restore_participants(self.participants, snapshots, f"Window at {start} s", error)
                if isinstance(error, TrialEvents):
                    raise
                raise RuntimeError(f"Window {start} to {start + width} s rolled back: {error}") from error
        self.elapsed = start + width
        result = {"startSeconds": start, "stopSeconds": self.elapsed, "before": before, "inputs": inputs,
                  "after": after, "balances": balances, "diagnostics": diagnostics}
        if self.interface_rules:
            result.update(windowProposals=proposals, windowAllocations=allocations, interfaceBalances=ledger)
        return result

    def probe_fragment(self, width, forcing):
        start = self.elapsed
        with ExitStack() as stack:
            snapshots = {name: model.capture(stack) for name, model in self.participants.items()}
            try:
                self.advance_fragment(width, forcing, localizing=True)
            except TrialEvents as trial:
                return trial.events
            restore_participants(self.participants, snapshots, f"Probe at {start} s", None)
            self.elapsed = start
        return ()

    def localize_event(self, width, forcing, events, tolerance, maximum):
        start = self.elapsed
        immediate = tuple(event for event in events if event["trialSeconds"] == start)
        if immediate:
            return 0., 0., immediate
        lower, upper = 0., float(width)
        for _ in range(maximum):
            if upper - lower <= tolerance:
                break
            candidate = (lower + upper) / 2
            found = self.probe_fragment(candidate, forcing)
            if found:
                upper, events = candidate, found
            else:
                lower = candidate
        if upper - lower > tolerance:
            raise RuntimeError(f"Event localization did not reach {tolerance:g} s at clock {start:g}")
        return lower, upper, events

    def advance_event_window(self, width, forcing, policy):
        if type(width) is not int or width <= 0:
            raise ValueError("Event windows require a positive integer nominal duration")
        origin = self.elapsed
        stop = origin + width
        windows, pending, applied = [], [], set()
        with ExitStack() as stack:
            snapshots = {name: model.capture(stack) for name, model in self.participants.items()}
            try:
                while self.elapsed < stop:
                    start = self.elapsed
                    remaining = stop - start
                    try:
                        fragment = self.advance_fragment(remaining, forcing, localizing=True)
                    except TrialEvents as trial:
                        lower, upper, events = self.localize_event(remaining, forcing, trial.events, *policy)
                        if lower:
                            fragment = self.advance_fragment(lower, forcing, localizing=True)
                            if pending:
                                fragment["events"] = pending
                            windows.append(fragment)
                            pending = []
                        for event in events:
                            key = (event["participant"], event["type"])
                            if key in applied:
                                raise RuntimeError("A committed event repeated in the same communication window")
                            applied.add(key)
                            aligned = {**event, "effectiveSeconds": self.elapsed,
                                       "bracketStartSeconds": start + lower, "bracketEndSeconds": start + upper}
                            self.participants[event["participant"]].apply_event(aligned)
                            pending.append(aligned)
                    else:
                        if pending:
                            fragment["events"] = pending
                        windows.append(fragment)
                        break
                self.verify_clocks(stop)
                self.elapsed = stop
            except Exception as error:
                restore_participants(self.participants, snapshots, f"Nominal window at {origin} s", error)
                self.elapsed = origin
                raise RuntimeError(f"Nominal window {origin:g} to {stop:g} s rolled back: {error}") from error
        return windows

    def verify_interfaces(self, proposals, allocations, diagnostics):
        ledger = []
        for rule in self.interface_rules:
            request = proposals[rule.target]["demand"]
            allocation = allocations[rule.source]["supply"]
            load = diagnostics[rule.target]
            supplied = allocation["suppliedWh"]
            terms = {"batterySuppliedWh": supplied, "pumpConsumedWh": -load["pumpConsumedWh"],
                     "busLossWh": -load["busLossWh"]}
            balance = Balance("electrical-energy", "Wh", terms, rule.absolute_tolerance, rule.relative_tolerance).verify()
            demand_terms = {"requestedWh": request["requestedWh"], "suppliedWh": -supplied,
                            "unservedWh": -allocation["unservedWh"]}
            service = Balance("electrical-demand", "Wh", demand_terms, rule.absolute_tolerance, rule.relative_tolerance).verify()
            ledger.append({"id": rule.id, "source": rule.source, "target": rule.target, **balance, "service": service})
        return ledger

    def verify_balances(self, name, reported):
        if not self.balance_rules:
            return [balance.verify() for balance in reported]
        rules = self.balance_rules[name]
        if len(reported) != len(rules) or {balance.quantity for balance in reported} != rules.keys():
            raise RuntimeError(f"Participant {name} did not report its declared conservation quantities")
        ledger = []
        for balance in reported:
            rule = rules[balance.quantity]
            if balance.unit != rule.unit:
                raise RuntimeError(f"Conservation rule {rule.id} received {balance.unit}, expected {rule.unit}")
            controlled = replace(balance, absolute_tolerance=rule.absolute_tolerance, relative_tolerance=rule.relative_tolerance)
            ledger.append({"id": rule.id, **controlled.verify()})
        return ledger

    def checkpoint(self):
        self.verify_clocks(self.elapsed)
        return {name: model.checkpoint() for name, model in self.participants.items()}


def restore_participants(participants, snapshots, label, original):
    failed = []
    for name, model in reversed(list(participants.items())):
        try:
            model.restore(snapshots[name])
        except Exception:
            failed.append(name)
    if failed:
        raise RuntimeError(f"{label} could not restore: {', '.join(failed)}") from original


def reported_events(allocations, start, stop):
    events = []
    for participant, outputs in allocations.items():
        for packet in outputs.values():
            for event in packet.get("events", ()):
                graph_record(event, ("type", "trialSeconds"))
                graph_identifier(event["type"])
                trial = event["trialSeconds"]
                if type(trial) not in (int, float) or not start - 1e-8 <= trial <= stop + 1e-8:
                    raise ValueError("Trial event timestamp is outside the communication fragment")
                events.append({**event, "participant": participant, "trialSeconds": min(stop, max(start, trial))})
    return tuple(sorted(events, key=lambda event: (event["trialSeconds"], event["participant"])))


def validate_power_packet(packet, shape, width):
    def nonnegative(name):
        value = packet.get(name) if isinstance(packet, dict) else None
        if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
            raise ValueError(f"Invalid electrical window value {name}")
        return value

    if shape == "power-request":
        energy, power = nonnegative("requestedWh"), nonnegative("meanPowerW")
    elif shape == "power-allocation":
        energy, power = nonnegative("suppliedWh"), nonnegative("meanSuppliedPowerW")
        nonnegative("unservedWh")
        if type(packet.get("energized")) is not bool or (not packet["energized"] and energy != 0):
            raise ValueError("Invalid electrical window energization")
    else:
        raise ValueError(f"Unknown window port shape {shape}")
    if not math.isclose(energy * 3600, power * width, rel_tol=1e-10, abs_tol=1e-8):
        raise ValueError("Electrical window power and energy do not agree")
