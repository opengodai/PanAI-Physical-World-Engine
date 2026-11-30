"""Pressure-dependent service and delivered-water accounting from EPANET 2.2."""
from collections import defaultdict
from contextlib import closing
import csv
from datetime import datetime, timedelta
import json
import math
from pathlib import Path
import re
import runpy
from typing import NamedTuple

validation = runpy.run_path(str(Path(__file__).with_name("physical_ai_sumo.py")))
record, scalar, integer, identified, unique_object = (
    validation[name] for name in ("record", "scalar", "integer", "identified", "unique_object")
)


def add_storage(wn, tanks):
    for name, spec in tanks.items():
        record(spec, ("id", "elevationM", "diameterM", "minimumLevelM", "initialLevelM", "maximumLevelM"))
        low = scalar(spec["minimumLevelM"], 0, 200)
        high = scalar(spec["maximumLevelM"], low + .01, 250)
        wn.add_tank(name, elevation=scalar(spec["elevationM"], -500, 9000),
                    init_level=scalar(spec["initialLevelM"], low, high), min_level=low, max_level=high,
                    diameter=scalar(spec["diameterM"], .05, 100))


def add_pumps(wn, pumps, tanks, nodes):
    from wntr.network.controls import Control, ControlAction, ValueCondition
    from wntr.network.elements import LinkStatus

    efficiency = {}
    for index, (name, spec) in enumerate(pumps.items(), 1):
        record(spec, ("id", "from", "to", "headCurve", "efficiency", "initialOn"), ("levelControl",))
        a, b = connection(spec, nodes)
        points = spec["headCurve"]
        if not isinstance(points, list) or not 3 <= len(points) <= 16:
            raise ValueError("Specify a pump curve with 3 to 16 flow-head points")
        curve = []
        for point in points:
            record(point, ("flowLps", "headM"))
            curve.append((scalar(point["flowLps"], 0, 1e5) / 1000, scalar(point["headM"], .01, 600)))
        if any(x >= u or y <= v for (x, y), (u, v) in zip(curve, curve[1:])):
            raise ValueError("Pump curve flow must increase and head must decrease")
        if type(spec["initialOn"]) is not bool:
            raise ValueError("Pump initialOn must be a boolean")
        label = f"panai-h{index}"
        wn.add_curve(label, "HEAD", curve)
        wn.add_pump(name, a, b, pump_type="HEAD", pump_parameter=label,
                    initial_status="OPEN" if spec["initialOn"] else "CLOSED")
        efficiency[name] = scalar(spec["efficiency"], .05, 1)
        if "levelControl" in spec:
            control = record(spec["levelControl"], ("tankId", "startBelowM", "stopAboveM"))
            source = control["tankId"]
            if not isinstance(source, str) or source not in tanks:
                raise ValueError("A pump level control requires a known tank")
            tank = wn.get_node(source)
            low = scalar(control["startBelowM"], tank.min_level + .01, tank.max_level - .02)
            high = scalar(control["stopAboveM"], low + .01, tank.max_level - .01)
            pump = wn.get_link(name)
            for suffix, relation, level, status in (("start", "<", low, LinkStatus.Open),
                                                    ("stop", ">", high, LinkStatus.Closed)):
                condition = ValueCondition(tank, "level", relation, level)
                action = ControlAction(pump, "status", status)
                wn.add_control(f"pump-{index}-{suffix}", Control(condition, action))
    return efficiency


def connection(spec, nodes):
    a, b = spec["from"], spec["to"]
    if any(not isinstance(value, str) or value not in nodes for value in (a, b)) or a == b:
        raise ValueError("Each connection must reference two distinct hydraulic nodes")
    return a, b


def network_from_job(wn, job, steps, interval):
    reservoirs = identified(job["reservoirs"], 16)
    junctions = identified(job["junctions"], 128)
    pipes = identified(job["pipes"], 256)
    tanks = identified(job["tanks"], 16) if "tanks" in job else {}
    pumps = identified(job["pumps"], 16) if "pumps" in job else {}
    node_names = (*reservoirs, *junctions, *tanks)
    link_names = (*pipes, *pumps)
    if (any(len(name)>31 for name in (*node_names, *link_names)) or len(set(node_names)) != len(node_names) or
            len(set(link_names)) != len(link_names)):
        raise ValueError("EPANET identifiers must be distinct within their namespace and at most 31 characters")
    pressure = record(job["pressure"], ("minimumHeadM", "requiredHeadM", "exponent"))
    low = scalar(pressure["minimumHeadM"], 0, 300)
    high = scalar(pressure["requiredHeadM"], low + .1, 600)
    wn.options.hydraulic.demand_model = "PDD"
    wn.options.hydraulic.minimum_pressure = low
    wn.options.hydraulic.required_pressure = high
    wn.options.hydraulic.pressure_exponent = scalar(pressure["exponent"], .1, 2)
    wn.options.hydraulic.headloss = "H-W"
    wn.options.hydraulic.inpfile_units = "LPS"
    wn.options.hydraulic.accuracy = .00001
    wn.options.time.duration = steps * interval
    wn.options.time.hydraulic_timestep = interval
    wn.options.time.pattern_timestep = interval
    wn.options.time.report_timestep = interval
    for name, source in reservoirs.items():
        record(source, ("id", "headM"))
        wn.add_reservoir(name, base_head=scalar(source["headM"], -100, 10000))
    add_storage(wn, tanks)
    desired = {}
    for index, (name, node) in enumerate(junctions.items(), 1):
        record(node, ("id", "elevationM", "demandLps"), ("demandFactors",))
        factors = node.get("demandFactors", [1])
        if not isinstance(factors, list) or len(factors) not in (1, steps):
            raise ValueError("Demand factors must be constant or given once per hydraulic step")
        factors = [scalar(value, 0, 20) for value in factors]
        pattern = f"panai-p{index}"
        wn.add_pattern(pattern, factors)
        demand = scalar(node["demandLps"], 0, 1e4) / 1000
        wn.add_junction(name, base_demand=demand, demand_pattern=pattern,
                        elevation=scalar(node["elevationM"], -500, 9000))
        desired[name] = [demand * factors[index % len(factors)] for index in range(steps)]
    nodes = set(node_names)
    adjacent = defaultdict(set)
    ends = {}
    for name, pipe in pipes.items():
        record(pipe, ("id", "from", "to", "lengthM", "diameterM", "hazenWilliamsC"), ("minorLoss", "checkValve"))
        a, b = connection(pipe, nodes)
        valve = pipe.get("checkValve", False)
        if type(valve) is not bool:
            raise ValueError("Pipe checkValve must be a boolean")
        wn.add_pipe(name, a, b, length=scalar(pipe["lengthM"], .1, 500000),
                    diameter=scalar(pipe["diameterM"], .005, 20),
                    roughness=scalar(pipe["hazenWilliamsC"], 20, 200),
                    minor_loss=scalar(pipe.get("minorLoss", 0), 0, 1000), check_valve=valve)
        ends[name] = (a, b)
    efficiencies = add_pumps(wn, pumps, tanks, nodes)
    ends.update({name: (spec["from"], spec["to"]) for name, spec in pumps.items()})
    for a,b in ends.values():
        adjacent[a].add(b)
        adjacent[b].add(a)
    reached = set(reservoirs)
    queue = list(reached)
    while queue:
        for name in adjacent[queue.pop()] - reached:
            reached.add(name)
            queue.append(name)
    if reached != nodes or any(not adjacent[name] for name in reservoirs):
        raise ValueError("All hydraulic nodes need a connected supply path")
    outlets = job["outlets"]
    if (not isinstance(outlets, list) or not 1 <= len(outlets) <= 16 or
            any(not isinstance(name, str) or name not in junctions for name in outlets) or len(set(outlets)) != len(outlets)):
        raise ValueError("Choose 1 to 16 distinct outlet junctions")
    return reservoirs, desired, ends, outlets, tanks, efficiencies


def add_daily(rows, when, duration, rate):
    while duration:
        midnight = (when + timedelta(days=1)).replace(hour=0, minute=0, second=0)
        elapsed = min(duration, int((midnight - when).total_seconds()))
        rows[when.date().isoformat()] += rate * elapsed
        when += timedelta(seconds=elapsed)
        duration -= elapsed


class Frame(NamedTuple):
    time: int
    duration: int
    head: dict
    pressure: dict
    demand: dict
    flow: dict
    storage: dict
    link_status: dict
    pump_speed: dict | None = None


def report_frames(result, interval, steps):
    expected_times = list(range(0, (steps+1)*interval, interval))
    tables = (result.node["head"], result.node["pressure"], result.node["demand"], result.link["flowrate"])
    if any(table.index.tolist() != expected_times for table in tables):
        raise RuntimeError("EPANET returned an incomplete hydraulic timeline")
    for stamp in expected_times:
        yield Frame(stamp, interval if stamp < steps*interval else 0,
                    *(table.loc[stamp] for table in tables), {}, {})


class PumpTrip:
    def __init__(self, second, pumps):
        self.second = second
        self.pumps = tuple(pumps)
        self.applied_at = None

    def prepare(self, tool, link_ids):
        from wntr.epanet.util import EN
        self.links = {link_ids[name] for name in self.pumps}
        for index in sorted(self.links):
            tool.ENaddcontrol(EN.TIMER, index, 0., 0, self.second)

    def apply(self, tool, stamp):
        from wntr.epanet.util import EN
        for index in range(tool.ENgetcount(EN.CONTROLCOUNT), 0, -1):
            if tool.ENgetcontrol(index)["linkindex"] in self.links:
                tool.ENdeletecontrol(index)
        for index in self.links:
            tool.ENsetlinkvalue(index, EN.STATUS, 0.)
        self.applied_at = stamp


class PumpGrid:
    def __init__(self, step, available, pumps, minimum_speed):
        self.step = step
        self.available = available
        self.efficiencies = pumps
        self.slot = -1
        self.isolated = False
        self.events = []
        self.minimum_speed = minimum_speed
        self.rated_controls = None
        self.derated_links = ()

    def prepare(self, link_ids):
        self.links = {name: link_ids[name] for name in self.efficiencies}

    def take_controls(self, tool):
        from wntr.epanet.util import EN

        indices = set(self.links.values())
        controls = [item for index in range(1, tool.ENgetcount(EN.CONTROLCOUNT) + 1)
                    if (item := tool.ENgetcontrol(index))["linkindex"] in indices]
        for item in reversed(controls):
            tool.ENdeletecontrol(item["index"])
        return controls

    def install_controls(self, tool, controls, speed_by_link):
        for item in controls:
            link = item["linkindex"]
            setting = speed_by_link.get(link, item["setting"]) if item["setting"] > 0 else item["setting"]
            tool.ENaddcontrol(item["type"], link, setting, item["nodeindex"], item["level"])

    def isolate(self, tool, stamp, reason, requested=None):
        from wntr.epanet.util import EN

        if requested is None:
            self.requested = {index: tool.ENgetlinkvalue(index, EN.STATUS) > .5 for index in self.links.values()}
        else:
            self.requested = {index: requested[name] for name, index in self.links.items()}
        self.controls = self.take_controls(tool)
        for index in self.links.values():
            tool.ENsetlinkvalue(index, EN.STATUS, 0.)
        self.isolated = True
        self.events.append({"timeSeconds": stamp, "state": "isolated", "reason": reason})

    def before_step(self, tool, stamp):
        from wntr.epanet.util import EN

        if self.rated_controls is not None:
            self.take_controls(tool)
            self.install_controls(tool, self.rated_controls, {})
            for link in self.derated_links:
                if tool.ENgetlinkvalue(link, EN.STATUS) > .5:
                    tool.ENsetlinkvalue(link, EN.SETTING, 1.)
            self.rated_controls = None
            self.derated_links = ()
        slot = min(stamp // self.step, len(self.available) - 1)
        if slot == self.slot:
            return
        self.slot = slot
        available = self.available[slot]
        if available == 0:
            if not self.isolated:
                self.isolate(tool, stamp, "no-supply")
        elif self.isolated:
            for index, wanted in self.requested.items():
                tool.ENsetlinkvalue(index, EN.STATUS, float(wanted))
            self.install_controls(tool, self.controls, {})
            self.isolated = False
            self.events.append({"timeSeconds": stamp, "state": "enabled", "availableW": available})

    def power(self, frame, ends):
        return math.fsum(pump_reading(frame, name, ends[name], efficiency)[3]
                         for name, efficiency in self.efficiencies.items())

    def reduce_speed(self, tool, rated, ends, solve):
        from wntr.epanet.util import EN

        requested = tuple(index for name, index in self.links.items() if rated.link_status[name])
        controls = self.take_controls(tool)

        def at_speed(speed):
            for link in requested:
                tool.ENsetlinkvalue(link, EN.SETTING, speed)
            return solve(rated.time)

        low, high = self.minimum_speed, 1.
        candidate = at_speed(low)
        cap = self.available[self.slot]
        if self.power(candidate, ends) > cap:
            self.install_controls(tool, controls, {})
            return None
        for _ in range(12):
            speed = (low + high) / 2
            candidate = at_speed(speed)
            if self.power(candidate, ends) <= cap:
                low = speed
            else:
                high = speed
        candidate = at_speed(low)
        if (self.power(candidate, ends) > cap + 1e-6 or
                not any(candidate.link_status[name] and candidate.flow[name] > 1e-8 for name in self.links)):
            self.install_controls(tool, controls, {})
            return None
        if any(not math.isclose(candidate.pump_speed[name], low, abs_tol=1e-7)
               for name in self.links if candidate.link_status[name]):
            raise RuntimeError("EPANET did not retain the requested variable pump speed")
        self.install_controls(tool, controls, dict.fromkeys(requested, low))
        self.rated_controls = controls
        self.derated_links = requested
        self.events.append({"timeSeconds": rated.time, "state": "speed-limited", "speedFraction": low,
                            "availableW": cap, "usedW": self.power(candidate, ends)})
        return candidate

    def accept_step(self, tool, frame, ends, solve):
        used = self.power(frame, ends)
        if self.isolated:
            if any(frame.link_status[name] or abs(frame.flow[name]) > 1e-8 for name in self.links):
                raise RuntimeError("A grid-isolated pump continued to supply water")
        elif used > self.available[self.slot] + 1e-6:
            if self.minimum_speed is not None:
                reduced = self.reduce_speed(tool, frame, ends, solve)
                if reduced is not None:
                    return reduced
            self.isolate(tool, frame.time, "power-limit", frame.link_status)
            frame = solve(frame.time)
            if any(frame.link_status[name] or abs(frame.flow[name]) > 1e-8 for name in self.links):
                raise RuntimeError("A grid-isolated pump continued to supply water")
        return frame


def pump_reading(frame, name, ends, efficiency):
    a, b = ends
    gain, flow = frame.head[b] - frame.head[a], frame.flow[name]
    opened = frame.link_status[name]
    if opened and (flow < -1e-8 or (flow > 1e-8 and gain < -1e-5)):
        raise RuntimeError("EPANET pump flow or delivered head is invalid")
    power = 1000 * 9.80665 * max(0., flow) * max(0., gain) / efficiency if opened else 0.
    if not math.isfinite(power):
        raise RuntimeError("Computed pump power is not finite")
    return opened, flow, gain, power


def event_frames(tool, nodes, ends, tanks, horizon, trip=None, grid=None):
    from wntr.epanet.util import EN

    node_ids = {name: tool.ENgetnodeindex(name) for name in nodes}
    link_ids = {name: tool.ENgetlinkindex(name) for name in ends}
    if trip is not None:
        trip.prepare(tool, link_ids)
    if grid is not None:
        grid.prepare(link_ids)

    def solve(expected):
        stamp = tool.ENrunH()
        if stamp != expected or tool.errcode in (1, 2):
            raise RuntimeError("EPANET did not converge at the expected hydraulic event")
        head = {name: tool.ENgetnodevalue(index, EN.HEAD) for name, index in node_ids.items()}
        pressure = {name: tool.ENgetnodevalue(index, EN.PRESSURE) for name, index in node_ids.items()}
        demand = {name: tool.ENgetnodevalue(index, EN.DEMAND)/1000 for name, index in node_ids.items()}
        flow = {name: tool.ENgetlinkvalue(index, EN.FLOW)/1000 for name, index in link_ids.items()}
        storage = {name: tool.ENgetnodevalue(node_ids[name], EN.TANKVOLUME) for name in tanks}
        status = {name: tool.ENgetlinkvalue(index, EN.STATUS) > .5 for name, index in link_ids.items()}
        speeds = ({name: tool.ENgetlinkvalue(index, EN.SETTING) for name, index in grid.links.items()}
                  if grid is not None else None)
        return Frame(stamp, 0, head, pressure, demand, flow, storage, status, speeds)
    tool.ENopenH()
    try:
        tool.ENinitH(EN.SAVE)
        next_stamp = 0
        last_status = {}
        for _ in range(20000):
            if trip is not None and trip.applied_at is None and next_stamp >= trip.second:
                if next_stamp > trip.second and any(last_status[name] for name in trip.pumps):
                    raise RuntimeError("EPANET skipped a cutoff while a pump was open")
                trip.apply(tool, next_stamp)
            if grid is not None:
                grid.before_step(tool, next_stamp)
            frame = solve(next_stamp)
            if grid is not None:
                frame = grid.accept_step(tool, frame, ends, solve)
            stamp, status, flow = frame.time, frame.link_status, frame.flow
            if trip is not None and stamp >= trip.second and any(
                    status[name] or abs(flow[name]) > 1e-8 for name in trip.pumps):
                raise RuntimeError("An electrically isolated pump still supplies water")
            last_status = status
            duration = tool.ENnextH()
            next_stamp = stamp + duration
            if duration < 0 or next_stamp > horizon or (duration == 0 and stamp != horizon):
                raise RuntimeError("EPANET returned an incomplete event timeline")
            if grid is not None and next_stamp > (grid.slot + 1) * grid.step:
                raise RuntimeError("EPANET stepped over a power dispatch boundary")
            yield frame._replace(duration=duration)
            if duration == 0:
                return
        raise RuntimeError("EPANET exceeded 20000 hydraulic events")
    finally:
        tool.ENcloseH()


def open_graph(ends, statuses):
    edges = defaultdict(set)
    for name, (a, b) in ends.items():
        if statuses.get(name, True):
            edges[a].add(b)
            edges[b].add(a)
    return edges


def reachable_from(edges, roots):
    reached = set(roots)
    queue = list(reached)
    while queue:
        for name in edges[queue.pop()] - reached:
            reached.add(name)
            queue.append(name)
    return reached


class StorageLedger:
    def __init__(self, tanks):
        self.initial = {}
        self.integrated = dict.fromkeys(tanks, 0.)
        self.last = {}
        self.moving_rate = dict.fromkeys(tanks, 0.)
        self.correction = dict.fromkeys(tanks, 0.)
        self.limits = {}
        for name, spec in tanks.items():
            area = math.pi * spec["diameterM"]**2 / 4
            self.limits[name] = (area * spec["minimumLevelM"], area * spec["maximumLevelM"])

    def record(self, name, volume, rate, duration):
        self.initial.setdefault(name, volume)
        if name in self.last:
            previous, gain = self.last[name]
            expected = previous + gain
            error = volume - expected
            lower, upper = self.limits[name]
            bound = min(upper, max(lower, expected))
            tolerance = 1e-8 + 1e-7 * max(abs(expected), volume)
            near_bound = min(abs(expected-lower), abs(expected-upper)) <= tolerance
            clamped = bound != expected and abs(volume-bound) <= tolerance
            if (abs(error) > tolerance and (near_bound or clamped) and
                    abs(error) <= self.moving_rate[name] + tolerance):
                # EPANET schedules events in integer seconds and can snap a tank to its volume bound.
                self.correction[name] += error
        self.last[name] = (volume, rate*duration)
        self.integrated[name] += rate*duration
        if abs(rate) > 1e-8:
            self.moving_rate[name] = abs(rate)


def storage_delivery_seconds(frame, edges, reservoirs, tanks, ledger):
    durations = {}
    for tank in tanks:
        rate = -frame.demand[tank]
        if rate <= 1e-8:
            continue
        remaining = max(0., frame.storage[tank]-ledger.limits[tank][0])
        if remaining >= rate*frame.duration:
            continue
        island = reachable_from(edges, [tank])
        if not island.intersection(reservoirs) and len(island.intersection(tanks)) == 1:
            # A tank-only island cannot deliver more water than its usable inventory,
            # even when EPANET's next native event rounds past the empty instant.
            durations.update(dict.fromkeys(island, remaining/rate))
    return durations


def archive_results(frames, start, interval, steps, reservoirs, requested, ends, outlets, tanks, pumps,
                    quality_windows=None, process_outlets=None):
    nodes = (*reservoirs, *requested, *tanks)
    daily = {name: defaultdict(float) for name in outlets}
    actual_total = requested_total = source_total = max_residual = 0.
    lowest = math.inf
    storage = StorageLedger(tanks)
    pump_Wh = dict.fromkeys(pumps, 0.)
    electrical_intervals = []
    tank_history, pump_history = [], []
    events = 0
    disconnected_seconds = 0
    storage_limited = 0.
    with (Path("hydraulic-node-state.csv").open("x", encoding="utf-8", newline="") as node_file,
          Path("hydraulic-pipe-state.csv").open("x", encoding="utf-8", newline="") as pipe_file):
        node_rows, pipe_rows = csv.writer(node_file), csv.writer(pipe_file)
        node_rows.writerow(["timeSeconds", "nodeId", "headM", "pressureHeadM", "requestedLps", "netDemandLps",
                            "supplyConnected", "serviceIntervalSeconds"])
        pipe_rows.writerow(["timeSeconds", "pipeId", "flowFromToLps"])
        for frame in frames:
            stamp, duration = frame.time, frame.duration
            index = stamp // interval
            events += 1
            inbound = dict.fromkeys(nodes, 0.)
            magnitude = dict.fromkeys(nodes, 0.)
            for name, (a, b) in ends.items():
                value = float(frame.flow[name])
                if not math.isfinite(value):
                    raise RuntimeError("Nonfinite EPANET connection flow")
                inbound[a] -= value
                inbound[b] += value
                magnitude[a] += abs(value)
                magnitude[b] += abs(value)
                if name not in pumps:
                    pipe_rows.writerow([stamp, name, 1000 * value])
            when = start + timedelta(seconds=stamp)
            edges = open_graph(ends, frame.link_status)
            reachable = reachable_from(edges, (*reservoirs,*tanks))
            service = storage_delivery_seconds(frame, edges, reservoirs, tanks, storage)
            for name, volume in frame.storage.items():
                if not math.isfinite(volume) or volume < 0:
                    raise RuntimeError("EPANET returned invalid tank storage")
                active_seconds = service.get(name, duration)
                storage.record(name, volume, frame.demand[name], active_seconds)
                tank_history.append((stamp, duration, name, volume, frame.pressure[name], frame.demand[name]*1000,
                                     active_seconds))
            frame_power = []
            outlet_flow = {}
            for name, efficiency in pumps.items():
                is_open, flow, gain, power = pump_reading(frame, name, ends[name], efficiency)
                pump_Wh[name] += power * duration / 3600
                frame_power.append(power)
                speed = (frame.pump_speed[name] if frame.pump_speed is not None else 1.) if is_open else 0.
                pump_history.append((stamp, duration, name, is_open, flow*1000, gain, power, speed))
            if pumps and duration:
                electrical_intervals.append([stamp, duration, math.fsum(frame_power)])
            for name in nodes:
                head, pressure_head, used = (float(column[name]) for column in (frame.head, frame.pressure, frame.demand))
                if not all(map(math.isfinite, (head, pressure_head, used))):
                    raise RuntimeError("EPANET returned invalid node values")
                if name in requested and name not in reachable:
                    if magnitude[name] > 1e-8 or abs(used) > 1e-7:
                        raise RuntimeError("A disconnected EPANET junction returned service flow above numerical tolerance")
                    used = 0.
                    disconnected_seconds += duration
                residual = abs(inbound[name] - used)
                error_budget = 1e-8 + 2e-5 * max(magnitude[name], abs(used))
                if residual > error_budget:
                    raise RuntimeError(f"EPANET balance did not close at {name} and {stamp} seconds")
                max_residual = max(max_residual, residual)
                wanted = requested[name][index % steps] if name in requested else 0.
                active_seconds = service.get(name, duration) if name in reachable else 0
                node_rows.writerow([stamp, name, head, pressure_head, 1000*wanted if name in requested else "",
                                    1000*used, name in reachable, active_seconds])
                if name in requested:
                    if used < -error_budget or used > wanted + error_budget:
                        raise RuntimeError("EPANET consumer flow is outside the requested demand")
                    lowest = min(lowest, pressure_head)
                if not duration:
                    continue
                if name in reservoirs:
                    source_total -= used * duration
                elif name in requested:
                    actual_total += max(0., used) * active_seconds
                    storage_limited += max(0., used) * (duration-active_seconds)
                    requested_total += wanted * duration
                    if name in daily:
                        add_daily(daily[name], when, active_seconds, max(0., used))
                        if process_outlets is not None and name in process_outlets:
                            series = process_outlets[name]
                            if len(series) >= 4096:
                                raise ValueError("Process outlet timeline exceeds 4096 native hydraulic intervals")
                            series.append([stamp, duration, active_seconds, pressure_head, max(0., used) * active_seconds])
                        if quality_windows is not None:
                            outlet_flow[name] = (max(0., used), active_seconds)
            if quality_windows is not None and duration:
                quality_windows.append((stamp, duration, outlet_flow))
    storage_change = math.fsum(frame.storage[name]-storage.initial[name] for name in tanks)
    boundary_correction = math.fsum(storage.correction.values())
    raw_balance = source_total - actual_total - storage_change
    balance_error = abs(raw_balance + boundary_correction)
    totals = {"requestedM3": requested_total, "deliveredM3": actual_total,
              "unmetM3": max(0., requested_total-actual_total), "reservoirSupplyM3": source_total,
              "minimumConsumerPressureHeadM": lowest, "maximumNodalBalanceErrorM3s": max_residual,
              "waterBalanceErrorM3": abs(raw_balance), "disconnectedConsumerSeconds": disconnected_seconds}
    if balance_error > 1e-6 + 2e-5 * max(abs(source_total), actual_total, abs(storage_change)):
        raise RuntimeError(f"Hydraulic water volumes did not balance over the run ({balance_error:.6g} m3)")
    files = []
    if tanks or pumps:
        storage_error = max((abs(frame.storage[name]-storage.initial[name]-storage.integrated[name]-storage.correction[name])
                             for name in tanks), default=0.)
        if storage_error > 1e-6 + 2e-5 * max(abs(source_total), actual_total, abs(storage_change)):
            raise RuntimeError(f"Hydraulic tank storage did not balance ({storage_error:.6g} m3)")
        for filename, columns, rows in (
            ("hydraulic-tanks.csv", "timeSeconds,intervalSeconds,tankId,volumeM3,levelM,netFlowLps,effectiveStorageSeconds", tank_history),
            ("hydraulic-pumps.csv", "timeSeconds,intervalSeconds,pumpId,open,flowLps,headGainM,electricalPowerW,speedFraction", pump_history),
        ):
            if rows:
                with Path(filename).open("x", newline="", encoding="utf-8") as stream:
                    writer = csv.writer(stream)
                    writer.writerow(columns.split(","))
                    writer.writerows(rows)
                files.append(filename)
        totals.update(hydraulicEvents=events, storageChangeM3=storage_change,
                      maximumTankBalanceErrorM3=storage_error, pumpEnergyWh=math.fsum(pump_Wh.values()),
                      tankBoundaryCorrectionM3=boundary_correction, residualAfterBoundaryCorrectionM3=balance_error,
                      storageLimitedDeliveryM3=storage_limited,
                      pumpEnergyByLinkWh=pump_Wh)
    return totals, [{"junctionId": name, "daily": [{"date": day, "volumeM3": amount}
                                                   for day,amount in sorted(daily[name].items())]}
                    for name in outlets], files, electrical_intervals


def pump_grid_clock(spec, step, horizon):
    record(spec, ("stepSeconds", "reservationFloorW"), ("minimumSpeedFraction",))
    grid_step = integer(spec["stepSeconds"], step, 3600)
    if grid_step % step or horizon % grid_step or horizon // grid_step > 256:
        raise ValueError("Pump power windows must align with the native hydraulic clock and cover the run")
    minimum = scalar(spec["minimumSpeedFraction"], .2, .99) if "minimumSpeedFraction" in spec else None
    return grid_step, horizon // grid_step, scalar(spec["reservationFloorW"], 0, 1e9), minimum


def pump_power_windows(electrical, step, count):
    peaks, energy = [0.] * count, [0.] * count
    for start, duration, watts in electrical:
        slot = start // step
        if start + duration > (slot + 1) * step or watts > 1e9:
            raise RuntimeError("Native pump power does not fit the dispatch windows")
        peaks[slot] = max(peaks[slot], watts)
        energy[slot] += watts * duration / 3600
    return peaks, energy


def configure_chloride(wn, spec, reservoirs, nodes, interval, horizon):
    record(spec, ("stepSeconds", "reservoirConcentrationMgL", "defaultInitialMgL"), ("initialNodeMgL", "reportAboveMgL"))
    step = integer(spec["stepSeconds"], 1, min(interval, 3600))
    if math.ceil(horizon / step) > 24000:
        raise ValueError("Chloride study exceeds 24000 nominal transport steps")
    sources = spec["reservoirConcentrationMgL"]
    if not isinstance(sources, dict) or sources.keys() != reservoirs.keys():
        raise ValueError("Set the chloride concentration of every supply reservoir")
    defaults = scalar(spec["defaultInitialMgL"], 0, 100000)
    initial = spec.get("initialNodeMgL", {})
    if not isinstance(initial, dict) or not initial.keys() <= set(nodes) - reservoirs.keys():
        raise ValueError("Initial chloride overrides must name junctions or tanks")
    for name in nodes:
        mg_l = scalar(sources[name] if name in sources else initial.get(name, defaults), 0, 100000)
        wn.get_node(name).initial_quality = mg_l * .001
    wn.options.quality.parameter = "CHEMICAL"
    wn.options.quality.chemical_name = "Chloride"
    wn.options.quality.inpfile_units = "mg/L"
    wn.options.quality.tolerance = .0001
    wn.options.time.quality_timestep = step
    threshold = scalar(spec["reportAboveMgL"], 0, 100000) if "reportAboveMgL" in spec else None
    return step, threshold


def chloride_transport(tool, network, start, horizon, windows, delivered, tanks, step, threshold):
    from ctypes import byref, c_double, c_long
    from wntr.epanet.util import EN

    outlets = [item["junctionId"] for item in delivered]
    observed = {name: tool.ENgetnodeindex(name) for name in (*outlets, *tanks)}
    volumes = {name: defaultdict(float) for name in outlets}
    masses = {name: defaultdict(float) for name in outlets}
    above = dict.fromkeys(outlets, 0.)
    peak = dict.fromkeys(outlets)
    filename = "hydraulic-chloride-timeline.csv"
    steps_taken = 0
    tool.ENopenQ()
    try:
        tool.ENinitQ(EN.NOSAVE)
        with Path(filename).open("x", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow(("timeSeconds", "intervalSeconds", "nodeId", "chlorideMgL", "deliveredM3", "deliveredChlorideKg"))
            initial = {name: tool.ENgetnodevalue(index, EN.QUALITY) for name, index in observed.items()}
            writer.writerows((0, 0, name, value, 0., 0.) for name, value in initial.items())
            for stamp, duration, flow in windows:
                for elapsed in range(0, duration, step):
                    instant = stamp + elapsed
                    delta = min(step, duration - elapsed)
                    steps_taken += 1
                    if steps_taken > 26000 or tool.ENrunQ() != instant:
                        raise RuntimeError("EPANET chloride and hydraulic timelines diverged")
                    tool.ENsettimeparam(EN.QUALSTEP, delta)
                    remaining = c_long()
                    tool.errcode = tool.ENlib.EN_stepQ(tool._project, byref(remaining))
                    tool._error()
                    if remaining.value != horizon - instant - delta:
                        raise RuntimeError("EPANET chloride failed to advance by the requested duration")
                    when = start + timedelta(seconds=instant)
                    for name, index in observed.items():
                        concentration = tool.ENgetnodevalue(index, EN.QUALITY)
                        if not math.isfinite(concentration) or concentration < -1e-8:
                            raise RuntimeError("EPANET returned an invalid chloride concentration")
                        concentration = max(0., concentration)
                        rate, active = flow.get(name, (0., 0.))
                        served = max(0., min(delta, active - elapsed))
                        volume = served * rate
                        mass_rate = rate * concentration * .001
                        writer.writerow((instant + delta, delta, name, concentration, volume, served * mass_rate))
                        if volume:
                            add_daily(volumes[name], when, served, rate)
                            add_daily(masses[name], when, served, mass_rate)
                            peak[name] = concentration if peak[name] is None else max(peak[name], concentration)
                            if threshold is not None and concentration > threshold:
                                above[name] += volume
        ratio = c_double()
        mass_balance_statistic = 4  # EN_MASSBALANCE in EPANET 2.2.
        tool.errcode = tool.ENlib.EN_getstatistic(tool._project, mass_balance_statistic, byref(ratio))
        tool._error()
        if not math.isfinite(ratio.value) or abs(ratio.value - 1) > .005:
            raise RuntimeError("Native chloride mass balance did not close")
    finally:
        tool.ENcloseQ()
        tool.ENsettimeparam(EN.QUALSTEP, step)
    results = []
    for outlet in delivered:
        name = outlet["junctionId"]
        daily = []
        for row in outlet["daily"]:
            day, volume = row["date"], row["volumeM3"]
            if not math.isclose(volume, volumes[name][day], rel_tol=1e-8, abs_tol=1e-9):
                raise RuntimeError("Chloride outlet volume does not match the hydraulic water ledger")
            mass = masses[name][day]
            daily.append({"date": day, "volumeM3": volume, "chlorideKg": mass,
                          "meanChlorideMgL": mass * 1000 / volume if volume else None})
        results.append({"junctionId": name, "daily": daily, "peakDeliveredMgL": peak[name],
                        **({"volumeAboveThresholdM3": above[name]} if threshold is not None else {})})
    summary = {"schema": "panai.hydraulic-chloride.v1", "networkId": network, "solute": "chloride",
               "startAt": start.isoformat().replace("+00:00", "Z"), "durationSeconds": horizon, "dayBoundary": "UTC",
               "nativeMassBalanceRatio": ratio.value, "qualitySteps": steps_taken, "outlets": results,
               **({"reportAboveMgL": threshold} if threshold is not None else {})}
    report = "hydraulic-chloride.json"
    Path(report).write_text(json.dumps(summary, allow_nan=False, separators=(",", ":")), encoding="utf-8")
    return summary, [filename, report]


def run_job(_backend, _device, request):
    import wntr

    job = record(json.loads(request.read_bytes(), object_pairs_hook=unique_object),
                 ("schemaVersion", "networkId", "startAt", "stepSeconds", "steps", "pressure",
                  "reservoirs", "junctions", "pipes", "outlets"),
                  ("tanks", "pumps", "pumpPowerCutoffSeconds", "pumpGridClock", "pumpGridW", "chloride", "processOutlets"))
    integer(job["schemaVersion"], 1, 1)
    name = job["networkId"]
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", name):
        raise ValueError("Expected a stable hydraulic network ID")
    stamp = job["startAt"]
    if not isinstance(stamp, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", stamp):
        raise ValueError("Expected a UTC start time with integer seconds")
    start = datetime.fromisoformat(stamp)
    interval = integer(job["stepSeconds"], 1, 86400)
    steps = integer(job["steps"], 1, 2000)
    if steps * interval > 366 * 86400:
        raise ValueError("Hydraulic jobs are limited to one year")
    wn = wntr.network.WaterNetworkModel()
    reservoirs, requested, ends, outlets, tanks, pumps = network_from_job(wn, job, steps, interval)
    requested_process = job.get("processOutlets", [])
    if (not isinstance(requested_process, list) or len(requested_process) > 8 or
            any(not isinstance(outlet, str) or outlet not in outlets for outlet in requested_process) or
            len(set(requested_process)) != len(requested_process)):
        raise ValueError("Select up to eight distinct published outlets for process flow")
    process_outlets = {outlet: [] for outlet in requested_process}
    horizon = steps * interval
    clock = None
    if "pumpGridClock" in job:
        if not pumps or "pumpPowerCutoffSeconds" in job:
            raise ValueError("Pump dispatch requires native pumps and a single supply model")
        clock = pump_grid_clock(job["pumpGridClock"], interval, horizon)
    grid = None
    if "pumpGridW" in job:
        supply = job["pumpGridW"]
        if clock is None or not isinstance(supply, list) or len(supply) != clock[1]:
            raise ValueError("Provide one pump supply cap per configured dispatch window")
        available = [scalar(value, 0, 1e9) for value in supply]
        grid = PumpGrid(clock[0], [value if value > 1e-9 else 0. for value in available], pumps, clock[3])
        if grid.minimum_speed is not None:
            # Bound absolute flow changes so a warm-started speed trial resolves pressure-driven demand.
            wn.options.hydraulic.flowchange = 1e-9
    trip = None
    if "pumpPowerCutoffSeconds" in job:
        if not pumps:
            raise ValueError("An electrical cutoff requires at least one hydraulic pump")
        trip = PumpTrip(integer(job["pumpPowerCutoffSeconds"], 0, steps*interval), pumps)
    archive_args = (start, interval, steps, reservoirs, requested, ends, outlets, tanks, pumps)
    nodes = (*reservoirs, *requested, *tanks)
    quality = (configure_chloride(wn, job["chloride"], reservoirs, nodes, interval, horizon)
               if "chloride" in job else None)
    if tanks or pumps or quality:
        from wntr.epanet.toolkit import ENepanet
        wntr.network.write_inpfile(wn, "hydraulic.inp", units="LPS", version=2.2)
        tool = ENepanet(version=2.2)
        tool.ENopen("hydraulic.inp", "hydraulic.rpt", "hydraulic.bin")
        try:
            windows = [] if quality else None
            with closing(event_frames(tool, nodes, ends, tanks, horizon, trip, grid)) as frames:
                totals, delivered, additional_files, electrical = archive_results(
                    frames, *archive_args, windows, process_outlets)
            if quality:
                summary, files = chloride_transport(tool, name, start, horizon, windows, delivered, tanks, *quality)
                totals["chloride"] = {"nativeMassBalanceRatio": summary["nativeMassBalanceRatio"],
                                      "qualitySteps": summary["qualitySteps"]}
                additional_files.extend(files)
            tool.ENsolveQ()
            tool.ENreport()
        finally:
            tool.ENclose()
        if trip is not None:
            totals.update(pumpPowerCutoffSeconds=trip.second, pumpIsolationHydraulicEventSeconds=trip.applied_at)
    else:
        result = wntr.sim.EpanetSimulator(wn).run_sim(file_prefix="hydraulic", version=2.2, convergence_error=True)
        totals, delivered, additional_files, electrical = archive_results(
            report_frames(result, interval, steps), *archive_args, process_outlets=process_outlets)
    payload = {"schema": "panai.hydraulic-delivery.v1", "networkId": name, "startAt": stamp,
               "stopAt": (start+timedelta(seconds=steps*interval)).isoformat().replace("+00:00", "Z"),
               "dayBoundary": "UTC", "outlets": delivered}
    with Path("hydraulic-delivery.json").open("x", encoding="utf-8") as output:
        json.dump(payload, output, allow_nan=False, separators=(",", ":"))
    if process_outlets:
        daily_volume = {row["junctionId"]: math.fsum(item["volumeM3"] for item in row["daily"]) for row in delivered}
        for outlet, intervals in process_outlets.items():
            if not math.isclose(math.fsum(row[4] for row in intervals), daily_volume[outlet], rel_tol=1e-9, abs_tol=1e-8):
                raise RuntimeError("Process outlet volume did not match the archived daily delivery")
        payload = {"schema": "panai.hydraulic-process-flow.v1", "networkId": name, "startAt": stamp,
                   "durationSeconds": horizon, "outlets": process_outlets}
        filename = "hydraulic-process-flow.json"
        Path(filename).write_text(json.dumps(payload, allow_nan=False, separators=(",", ":")), encoding="utf-8")
        additional_files.append(filename)
    if pumps:
        load_energy = math.fsum(duration * watts / 3600 for _, duration, watts in electrical)
        if not math.isclose(load_energy, totals["pumpEnergyWh"], abs_tol=1e-8, rel_tol=1e-10):
            raise RuntimeError("Hydraulic electric load did not match pump energy")
        with Path("hydraulic-electrical-load.json").open("x", encoding="utf-8") as output:
            json.dump({"schema": "panai.electrical-load.v1", "sourceKind": "hydraulic-pumps",
                       "sourceId": name, "startAt": stamp, "horizonSeconds": steps*interval,
                       "energyWh": load_energy, "intervals": electrical}, output, allow_nan=False, separators=(",", ":"))
        additional_files.append("hydraulic-electrical-load.json")
    if clock:
        grid_step, count, floor, minimum_speed = clock
        peaks, energy = pump_power_windows(electrical, grid_step, count)
        if grid is None:
            reservation = [max(floor, peak) for peak in peaks]
            payload = {"schema": "panai.electrical-load.v1", "sourceKind": "hydraulic-pump-reservation",
                       "sourceId": name, "startAt": stamp, "horizonSeconds": horizon,
                       "energyWh": math.fsum(reservation) * grid_step / 3600,
                       "intervals": [[index * grid_step, grid_step, watts] for index, watts in enumerate(reservation)]}
            filename = "hydraulic-pump-reservation.json"
            Path(filename).write_text(json.dumps(payload, allow_nan=False, separators=(",", ":")), encoding="utf-8")
            additional_files.append(filename)
        else:
            if any(peak > cap + 1e-6 for peak, cap in zip(peaks, grid.available, strict=True)):
                raise RuntimeError("Hydraulic replay exceeded its electrical supply")
            report = {"stepSeconds": grid_step, "availableW": grid.available, "usedPeakW": peaks,
                      "usedWh": energy, "events": grid.events}
            speed_events = sum(event["state"] == "speed-limited" for event in grid.events)
            totals["gridReplay"] = {"usedWh": math.fsum(energy), "switchEvents": len(grid.events) - speed_events}
            if minimum_speed is not None:
                report["minimumSpeedFraction"] = minimum_speed
                totals["gridReplay"]["speedLimitedEvents"] = speed_events
            filename = "hydraulic-grid-replay.json"
            Path(filename).write_text(json.dumps(report, allow_nan=False, separators=(",", ":")), encoding="utf-8")
            additional_files.append(filename)
    return {"networkId": name, "engine": "EPANET 2.2", "steps": steps, "demandModel": "PDD", **totals,
            "files": [request.name, "hydraulic.inp", "hydraulic.rpt", "hydraulic.bin",
                      "hydraulic-node-state.csv", "hydraulic-pipe-state.csv", "hydraulic-delivery.json", *additional_files]}
