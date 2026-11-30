"""Nonlinear replay of served loads and linear active-power dispatch."""

from collections import defaultdict
import csv
import math
from pathlib import Path
import runpy


validation = runpy.run_path(str(Path(__file__).with_name("physical_ai_world.py")))
record, scalar = (validation[name] for name in ("record", "scalar"))
KW_PER_MW = 1000
BALANCE_TOLERANCE_KW = .0001
LIMIT_TOLERANCE = 1e-7


def ac_settings(config, assets):
    buses, lines, generators, _, demand = assets
    record(config, ("slackGeneratorId", "powerFactorByBus", "minVoltagePu", "maxVoltagePu"),
           ("slackVoltagePu", "slackMaxAbsKvar"))
    slack = config["slackGeneratorId"]
    if not isinstance(slack, str) or slack not in generators:
        raise ValueError("AC replay requires a declared slack generator")
    power_factors = config["powerFactorByBus"]
    if not isinstance(power_factors, dict) or set(power_factors) != {key for key, loads in demand.items() if max(loads) > 0}:
        raise ValueError("AC replay requires a power factor for every bus with demand")
    factors = {key: math.tan(math.acos(scalar(value, .1, 1))) for key, value in power_factors.items()}
    low = scalar(config["minVoltagePu"], .1, 1)
    high = scalar(config["maxVoltagePu"], 1, 2)
    limits = (low, high, scalar(config.get("slackMaxAbsKvar", 1e9), 0, 1e9))
    slack_voltage = scalar(config.get("slackVoltagePu", 1), low, high)
    links = defaultdict(set)
    for key, line in lines.items():
        if "apparentCapacityKVA" not in line:
            raise ValueError(f"AC replay requires apparentCapacityKVA on line {key}")
        scalar(line["apparentCapacityKVA"], .001, 1e6)
        a, b = line["fromBus"], line["toBus"]
        links[a].add(b)
        links[b].add(a)
    seen = {generators[slack]["busId"]}
    pending = list(seen)
    while pending:
        for other in links[pending.pop()] - seen:
            seen.add(other)
            pending.append(other)
    if seen != buses.keys():
        raise ValueError("AC replay requires one grid connected to its declared slack generator")
    return slack, factors, limits, slack_voltage


def build_replay(pypsa, pd, dispatch, assets, settings):
    buses, lines, generators, storage, demand = assets
    slack, factors, _, slack_voltage = settings
    grid = pypsa.Network()
    grid.set_snapshots(dispatch.snapshots)
    grid.add("Carrier", "AC")
    slack_bus = generators[slack]["busId"]
    for bus, item in buses.items():
        grid.add("Bus", bus, carrier="AC", v_nom=item["nominalKV"],
                 v_mag_pu_set=slack_voltage if bus == slack_bus else 1.)
        if max(demand[bus]) > 0:
            shed = dispatch.generators_t.p["shed-" + bus]
            served = (pd.Series(demand[bus], index=grid.snapshots) / KW_PER_MW - shed).clip(lower=0)
            grid.add("Load", bus, bus=bus, p_set=served, q_set=served * factors[bus])
    for name, item in lines.items():
        grid.add("Line", name, bus0=item["fromBus"], bus1=item["toBus"], x=item["reactanceOhm"],
                 r=item.get("resistanceOhm", 0), s_nom=item["apparentCapacityKVA"] / KW_PER_MW)
    for name, item in generators.items():
        grid.add("Generator", "supply-" + name, bus=item["busId"], carrier="AC",
                 control="Slack" if name == slack else "PQ", p_set=dispatch.generators_t.p["supply-" + name])
    for name, item in storage.items():
        net = dispatch.storage_units_t.p_dispatch[name] - dispatch.storage_units_t.p_store[name]
        grid.add("StorageUnit", name, bus=item["busId"], carrier="AC", control="PQ", p_set=net)
    return grid


def read_ac(grid, dispatch, assets, settings, utc, hours):
    buses, lines, generators, _, _ = assets
    slack, _, (min_voltage, max_voltage, kvar_limit), _ = settings
    slack_key = "supply-" + slack
    p_limit = generators[slack]["capacityKW"]
    availability = generators[slack].get("availability", [1.] * len(utc))
    lowest, highest = math.inf, -math.inf
    losses, adjustments = [], []
    voltage_count = overload_count = slack_count = 0
    worst_balance = 0.
    with (Path("grid-ac-buses.csv").open("x", newline="", encoding="utf-8") as bus_stream,
          Path("grid-ac-lines.csv").open("x", newline="", encoding="utf-8") as line_stream,
          Path("grid-ac-slack.csv").open("x", newline="", encoding="utf-8") as slack_stream):
        bus_writer, line_writer, slack_writer = map(csv.writer, (bus_stream, line_stream, slack_stream))
        bus_writer.writerow(("startAt", "busId", "voltagePu", "angleDeg", "netKW", "netKvar", "voltageViolation"))
        line_writer.writerow(("startAt", "lineId", "fromKW", "fromKvar", "toKW", "toKvar", "lossKW",
                              "peakTerminalKVA", "capacityKVA", "overloaded"))
        slack_writer.writerow(("startAt", "generatorId", "scheduledKW", "solvedKW", "solvedKvar", "adjustmentKW", "violation"))
        for index, (snapshot, time) in enumerate(zip(grid.snapshots, utc)):
            stamp = time.isoformat().replace("+00:00", "Z")
            line_losses = []
            for key, item in lines.items():
                p0, q0, p1, q1 = (float(getattr(grid.lines_t, key_t).at[snapshot, key]) * KW_PER_MW
                                  for key_t in ("p0", "q0", "p1", "q1"))
                loss = p0 + p1
                if not all(map(math.isfinite, (p0, q0, p1, q1))) or loss < -BALANCE_TOLERANCE_KW:
                    raise ValueError(f"Invalid AC loss on line {key} at {stamp}")
                kva = max(math.hypot(p0, q0), math.hypot(p1, q1))
                overloaded = kva > item["apparentCapacityKVA"] + LIMIT_TOLERANCE
                overload_count += overloaded
                line_losses.append(loss)
                line_writer.writerow((stamp, key, p0, q0, p1, q1, loss, kva, item["apparentCapacityKVA"], int(overloaded)))
            for bus in buses:
                voltage, angle, p, q = (float(getattr(grid.buses_t, key_t).at[snapshot, bus])
                                       for key_t in ("v_mag_pu", "v_ang", "p", "q"))
                if not all(map(math.isfinite, (voltage, angle, p, q))) or voltage <= 0:
                    raise ValueError(f"Invalid AC bus result for {bus} at {stamp}")
                lowest, highest = min(lowest, voltage), max(highest, voltage)
                outside = not min_voltage - LIMIT_TOLERANCE <= voltage <= max_voltage + LIMIT_TOLERANCE
                voltage_count += outside
                bus_writer.writerow((stamp, bus, voltage, math.degrees(angle), p * KW_PER_MW, q * KW_PER_MW, int(outside)))
            scheduled = float(dispatch.generators_t.p.at[snapshot, slack_key]) * KW_PER_MW
            solved = float(grid.generators_t.p.at[snapshot, slack_key]) * KW_PER_MW
            q = float(grid.generators_t.q.at[snapshot, slack_key]) * KW_PER_MW
            adjustment = solved - scheduled
            loss = math.fsum(line_losses)
            deviation = abs(adjustment - loss)
            if not all(map(math.isfinite, (scheduled, solved, q))) or deviation > BALANCE_TOLERANCE_KW:
                raise ValueError(f"AC loss and slack balance disagree at {stamp}")
            worst_balance = max(worst_balance, deviation)
            violation = (not -LIMIT_TOLERANCE <= solved <= p_limit * availability[index] + LIMIT_TOLERANCE or
                         abs(q) > kvar_limit + LIMIT_TOLERANCE)
            slack_count += violation
            losses.append(loss * hours)
            adjustments.append(adjustment * hours)
            slack_writer.writerow((stamp, slack, scheduled, solved, q, adjustment, int(violation)))
    return {"model": "balanced-nonlinear-ac-replay", "voltageMinimumPu": lowest, "voltageMaximumPu": highest,
            "lineLossKWh": math.fsum(losses), "slackAdjustmentKWh": math.fsum(adjustments),
            "maxSlackLossResidualKW": worst_balance, "busVoltageViolations": voltage_count,
            "lineOverloads": overload_count, "slackViolations": slack_count,
            "operatingLimitsSatisfied": not (voltage_count or overload_count or slack_count)}


def run_ac_replay(pypsa, pd, dispatch, assets, settings, utc, hours):
    grid = build_replay(pypsa, pd, dispatch, assets, settings)
    result = grid.pf(x_tol=1e-10)
    for snapshot, converged in zip(grid.snapshots, result["converged"].all(axis=1), strict=True):
        if not converged:
            raise ValueError(f"AC power flow did not converge at {snapshot.isoformat()}Z")
    return read_ac(grid, dispatch, assets, settings, utc, hours)
