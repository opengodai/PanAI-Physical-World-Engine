"""Fixed-capacity linear active-power dispatch using PyPSA and HiGHS."""

from collections import defaultdict
import csv
from datetime import datetime, timedelta
import json
import math
from pathlib import Path
import re
import runpy


validation = runpy.run_path(str(Path(__file__).with_name("physical_ai_world.py")))
record, scalar, unique_object = (validation[name] for name in ("record", "scalar", "unique_object"))
KW_PER_MW = 1000
TOLERANCE_KW = 1e-4
TOLERANCE_KWH = 1e-4
RENEWABLE_REPORTS = (("solarGeneration", "pvId", "grid-solar-dispatch.csv"),
                     ("windGeneration", "windId", "grid-wind-dispatch.csv"))


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
        raise ValueError("Expected a stable grid component ID")
    return value


def collection(items, bounds, fields, optional=()):
    lower, upper = bounds
    if not isinstance(items, list) or not lower <= len(items) <= upper:
        raise ValueError(f"Expected {lower} to {upper} instances for {fields}")
    result = {}
    for item in items:
        record(item, ("id", *fields), optional)
        name = identifier(item["id"])
        if name in result:
            raise ValueError(f"Duplicate grid component {name}")
        result[name] = item
    return result


def interval_clock(job):
    label, step, count = (job[key] for key in ("startAt", "stepSeconds", "steps"))
    if not isinstance(label, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", label):
        raise ValueError("Grid startAt must be a UTC timestamp with whole seconds")
    if type(step) is not int or type(count) is not int or not 1 <= step <= 3600 or not 1 <= count <= 256:
        raise ValueError("Grid supports 1 to 256 intervals of 1 to 3600 seconds")
    start = datetime.fromisoformat(label)
    return [start + timedelta(seconds=step * offset) for offset in range(count)], step / 3600


def profile(values, steps, high):
    if not isinstance(values, list) or len(values) != steps:
        raise ValueError("Grid series must match the number of dispatch intervals")
    return [scalar(value, 0, high) for value in values]


def setup_network(network, job, count, pd):
    buses = collection(job["buses"], (1, 32), ("nominalKV",))
    lines = collection(job["lines"], (0, 64), ("fromBus", "toBus", "reactanceOhm", "capacityKW"),
                       ("resistanceOhm", "apparentCapacityKVA"))
    generators = collection(job["generators"], (1, 64), ("busId", "capacityKW", "marginalCostPerMWh"), ("availability",))
    renewable = {}
    for field, id_key, _ in RENEWABLE_REPORTS:
        entries = renewable_generation(job.get(field, {}), generators, count, id_key)
        if renewable.keys() & entries.keys():
            raise ValueError("A grid generator cannot receive both wind and solar schedules")
        renewable.update(entries)
    loads = collection(job["loads"], (0, 64), ("busId", "powerKW"))
    storage = collection(job["storage"], (0, 32), ("busId", "powerKW", "energyKWh", "initialKWh",
                         "chargeEfficiency", "dischargeEfficiency"), ("finalKWh", "cyclingCostPerMWh"))
    penalty = scalar(job["unservedCostPerMWh"], .1, 1e7)
    network.add("Carrier", "AC")
    voltage = {name: scalar(config["nominalKV"], .1, 1000) for name, config in buses.items()}
    demand = {name: [0.] * count for name in buses}
    for bus, nominal in voltage.items():
        network.add("Bus", bus, carrier="AC", v_nom=nominal)

    def bus_for(value):
        name = identifier(value)
        if name not in buses:
            raise ValueError(f"Unknown grid bus {name}")
        return name

    for key, item in lines.items():
        first, last = bus_for(item["fromBus"]), bus_for(item["toBus"])
        if first == last or voltage[first] != voltage[last]:
            raise ValueError(f"Line {key} must connect distinct buses with the same nominal voltage")
        network.add("Line", key, bus0=first, bus1=last,
                    x=scalar(item["reactanceOhm"], .00001, 1e6), r=scalar(item.get("resistanceOhm", 0), 0, 1e6),
                    s_nom=scalar(item["capacityKW"], .001, 1e6) / KW_PER_MW)
    for key, item in generators.items():
        cost = scalar(item["marginalCostPerMWh"], 0, 1e7)
        if cost >= penalty:
            raise ValueError("Unserved energy must be priced above generation")
        capacity = scalar(item["capacityKW"], .001, 1e6) / KW_PER_MW
        if key in renewable:
            available = [value / item["capacityKW"] for value in renewable[key]["powerKW"]]
        else:
            available = profile(item["availability"], count, 1) if "availability" in item else [1.] * count
        network.add("Generator", "supply-" + key, bus=bus_for(item["busId"]), carrier="AC",
                    p_nom=capacity, p_max_pu=pd.Series(available, index=network.snapshots), marginal_cost=cost)
    for key, item in storage.items():
        power = scalar(item["powerKW"], .001, 1e6)
        energy = scalar(item["energyKWh"], .001, 1e8)
        initial = scalar(item["initialKWh"], 0, energy)
        cost = scalar(item.get("cyclingCostPerMWh", 1), .0001, 1e7)
        if cost >= penalty:
            raise ValueError("Unserved energy must be priced above storage cycling")
        options = {}
        if "finalKWh" in item:
            final = scalar(item["finalKWh"], 0, energy)
            options["state_of_charge_set"] = pd.Series([float("nan")] * (count - 1) + [final / KW_PER_MW],
                                                        index=network.snapshots)
        network.add("StorageUnit", key, bus=bus_for(item["busId"]), carrier="AC", p_nom=power / KW_PER_MW,
                    max_hours=energy / power, state_of_charge_initial=initial / KW_PER_MW, marginal_cost=cost,
                    efficiency_store=scalar(item["chargeEfficiency"], .01, 1),
                    efficiency_dispatch=scalar(item["dischargeEfficiency"], .01, 1), **options)
    for item in loads.values():
        bus = bus_for(item["busId"])
        demand[bus] = [a + b for a, b in zip(demand[bus], profile(item["powerKW"], count, 1e6))]
    if "externalLoad" in job:
        external = record(job["externalLoad"], ("busId", "powerKW", "sourceId"), ("sourceKind",))
        identifier(external["sourceId"])
        bus = bus_for(external["busId"])
        demand[bus] = [a + b for a, b in zip(demand[bus], profile(external["powerKW"], count, 1e6))]
    if "externalLoads" in job:
        for item in shared_loads(job, count):
            bus = bus_for(item["busId"])
            demand[bus] = [a + b for a, b in zip(demand[bus], item["powerKW"], strict=True)]
    for bus, values in demand.items():
        power = [value / KW_PER_MW for value in values]
        maximum = max(power)
        if not maximum:
            continue
        network.add("Load", bus, bus=bus, p_set=pd.Series(power, index=network.snapshots))
        network.add("Generator", "shed-" + bus, bus=bus, carrier="AC", p_nom=maximum, marginal_cost=penalty,
                    p_max_pu=pd.Series([value / maximum for value in power], index=network.snapshots))
    return buses, lines, generators, storage, demand


def shared_loads(job, count):
    rows = job["externalLoads"]
    if "externalLoad" in job or not isinstance(rows, list) or not 1 <= len(rows) <= 16:
        raise ValueError("Shared dispatch requires 1 to 16 loads and no single external load")
    seen = set()
    for item in rows:
        record(item, ("busId", "powerKW", "sourceId", "sourceKind", "priority"), ("priorityByInterval",))
        identity = identifier(item["sourceId"])
        identifier(item["sourceKind"])
        priority = item["priority"]
        if identity in seen or type(priority) is not int or not 0 <= priority <= 100:
            raise ValueError("Shared dispatch needs unique load assets and priorities from 0 to 100")
        if "priorityByInterval" in item:
            priorities = item["priorityByInterval"]
            if (not isinstance(priorities, list) or len(priorities) != count or
                    any(type(value) is not int or not 0 <= value <= 100 for value in priorities)):
                raise ValueError("Shared dispatch needs one valid priority per electrical interval")
        seen.add(identity)
        yield {**item, "powerKW": profile(item["powerKW"], count, 1e6)}


def shared_allocations(job, network, feedback, hours):
    rows = list(shared_loads(job, job["steps"]))
    groups = defaultdict(list)
    for item in rows:
        groups[item["busId"]].append(item)
    allocated = {row["sourceId"]: [] for row in rows}
    for bus, loads in groups.items():
        shed = network.generators_t.p.get("shed-" + bus)
        for slot in range(job["steps"]):
            demand = math.fsum(row["powerKW"][slot] for row in loads)
            unserved = max(0., float(shed.iloc[slot]) * KW_PER_MW) if shed is not None else 0.
            available = max(0., demand - unserved)
            remaining = available
            bands = defaultdict(list)
            for row in loads:
                priorities = row.get("priorityByInterval")
                bands[priorities[slot] if priorities is not None else row["priority"]].append(row)
            for priority in sorted(bands):
                band = bands[priority]
                request = math.fsum(row["powerKW"][slot] for row in band)
                share = min(1., remaining / request) if request else 0.
                for row in band:
                    allocated[row["sourceId"]].append(row["powerKW"][slot] * share * 1000)
                remaining = max(0., remaining - request * share)
            if not math.isclose(math.fsum(allocated[row["sourceId"]][-1] for row in loads),
                                available * 1000, rel_tol=1e-9, abs_tol=1e-6):
                raise ValueError("Shared supply allocation does not match the native bus surplus")
    entries, summaries = [], []
    for row in rows:
        identity, kind, bus = (row[key] for key in ("sourceId", "sourceKind", "busId"))
        schema, id_field, _ = feedback.get(kind, ("panai.grid-allocated-load.v1", "sourceId", None))
        supply = {"schema": schema, id_field: identity, "busId": bus, "gridId": job["gridId"],
                  "startAt": job["startAt"], "stepSeconds": job["stepSeconds"],
                  "requestedW": [kw * 1000 for kw in row["powerKW"]], "availableW": allocated[identity]}
        context = {"sourceId": identity, "sourceKind": kind, "priority": row["priority"]}
        if "priorityByInterval" in row:
            context["priorityByInterval"] = row["priorityByInterval"]
        entries.append({**context, "supply": supply})
        demand = math.fsum(row["powerKW"]) * hours
        served = math.fsum(allocated[identity]) * hours / 1000
        summaries.append({**context, "busId": bus, "demandKWh": demand, "suppliedKWh": served,
                          "shortfallKWh": max(0., demand - served),
                          "allocationBasis": "interval-peak-reservation" if kind.endswith("reservation") else "interval-mean-load"})
    return {"schema": "panai.shared-grid-supply.v1", "gridId": job["gridId"], "allocations": entries}, summaries


def renewable_generation(inputs, generators, count, id_key):
    if not isinstance(inputs, dict) or len(inputs) > len(generators):
        raise ValueError("Renewable generation must identify declared grid generators")
    output, plants = {}, set()
    for generator, item in inputs.items():
        record(item, (id_key, "powerKW"))
        name = identifier(item[id_key])
        if generator not in generators or "availability" in generators[generator] or name in plants:
            raise ValueError("Renewable generation must bind a unique plant and generator without manual availability")
        plants.add(name)
        capacity = scalar(generators[generator]["capacityKW"], .001, 1e6)
        output[generator] = {id_key: name, "powerKW": profile(item["powerKW"], count, capacity)}
    return output


def dump_renewable(network, entries, utc, hours, id_key, filename):
    totals = []
    with Path(filename).open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("startAt", "generatorId", id_key, "availableKW", "dispatchedKW", "curtailedKW"))
        for generator, item in entries.items():
            dispatch = network.generators_t.p["supply-" + generator]
            dispatched, curtailed = [], []
            for stamp, available, mw in zip(utc, item["powerKW"], dispatch, strict=True):
                used = float(mw) * KW_PER_MW
                if not math.isfinite(used) or not -TOLERANCE_KW <= used <= available + TOLERANCE_KW:
                    raise ValueError("Native grid dispatch exceeded modeled renewable availability")
                used = min(available, max(0., used))
                unused = available - used
                dispatched.append(used)
                curtailed.append(unused)
                writer.writerow((stamp.isoformat().replace("+00:00", "Z"), generator, item[id_key], available, used, unused))
            totals.append({"generatorId": generator, id_key: item[id_key],
                           "availableKWh": math.fsum(item["powerKW"]) * hours,
                           "dispatchedKWh": math.fsum(dispatched) * hours, "curtailedKWh": math.fsum(curtailed) * hours})
    return totals


def dump_dispatch(network, assets, utc, hours):
    buses, lines, generators, storage, demand = assets
    total = defaultdict(float)
    min_storage = {}
    line_peaks = {key: 0. for key in lines}
    worst_balance = 0.
    generation = network.generators_t.p
    flow = network.lines_t.p0
    discharge = network.storage_units_t.p_dispatch
    charge = network.storage_units_t.p_store
    soc = network.storage_units_t.state_of_charge
    previous_soc = {key: item["initialKWh"] for key, item in storage.items()}
    with (Path("grid-hourly-buses.csv").open("x", newline="", encoding="utf-8") as bus_stream,
          Path("grid-hourly-lines.csv").open("x", newline="", encoding="utf-8") as line_stream,
          Path("grid-hourly-storage.csv").open("x", newline="", encoding="utf-8") as storage_stream,
          Path("grid-hourly-generators.csv").open("x", newline="", encoding="utf-8") as generator_stream):
        bus_writer, line_writer, storage_writer, generator_writer = map(csv.writer, (bus_stream, line_stream, storage_stream, generator_stream))
        bus_writer.writerow(("startAt", "busId", "demandKW", "generationKW", "storageDischargeKW", "storageChargeKW",
                             "netImportKW", "unservedKW", "balanceResidualKW"))
        line_writer.writerow(("startAt", "lineId", "fromBus", "toBus", "powerKW", "capacityKW"))
        storage_writer.writerow(("startAt", "storageId", "busId", "chargeKW", "dischargeKW", "endKWh"))
        generator_writer.writerow(("startAt", "generatorId", "busId", "generationKW"))
        for index, (snapshot, start) in enumerate(zip(network.snapshots, utc)):
            stamp = start.isoformat().replace("+00:00", "Z")
            produced, imported, charged, discharged = (defaultdict(float) for _ in range(4))
            for key, item in generators.items():
                power = float(generation.at[snapshot, "supply-" + key]) * KW_PER_MW
                produced[item["busId"]] += power
                generator_writer.writerow((stamp, key, item["busId"], power))
            for key, item in lines.items():
                power = float(flow.at[snapshot, key]) * KW_PER_MW
                capacity = item["capacityKW"]
                if not math.isfinite(power) or abs(power) > capacity + TOLERANCE_KW:
                    raise ValueError(f"Native dispatch violated the capacity of line {key}")
                line_peaks[key] = max(line_peaks[key], abs(power))
                imported[item["fromBus"]] -= power
                imported[item["toBus"]] += power
                line_writer.writerow((stamp, key, item["fromBus"], item["toBus"], power, capacity))
            for key, item in storage.items():
                incoming = float(charge.at[snapshot, key]) * KW_PER_MW
                outgoing = float(discharge.at[snapshot, key]) * KW_PER_MW
                end = float(soc.at[snapshot, key]) * KW_PER_MW
                expected = previous_soc[key] + hours * (incoming * item["chargeEfficiency"] - outgoing / item["dischargeEfficiency"])
                if (not all(map(math.isfinite, (incoming, outgoing, end))) or
                        min(incoming, outgoing) < -TOLERANCE_KW or end < -TOLERANCE_KWH or
                        min(incoming, outgoing) > TOLERANCE_KW or
                        max(incoming, outgoing) > item["powerKW"] + TOLERANCE_KW or
                        end > item["energyKWh"] + TOLERANCE_KWH or abs(end - expected) > TOLERANCE_KWH):
                    raise ValueError(f"Native dispatch violated the limits or energy balance of storage {key}")
                previous_soc[key] = end
                min_storage[key] = min(min_storage.get(key, end), end)
                charged[item["busId"]] += incoming
                discharged[item["busId"]] += outgoing
                storage_writer.writerow((stamp, key, item["busId"], incoming, outgoing, end))
            for bus in buses:
                shed_key = "shed-" + bus
                shed = float(generation.at[snapshot, shed_key]) * KW_PER_MW if shed_key in generation else 0.
                load = demand[bus][index]
                residual = produced[bus] + imported[bus] + discharged[bus] - charged[bus] + shed - load
                if not math.isfinite(residual) or abs(residual) > TOLERANCE_KW or not -TOLERANCE_KW <= shed <= load + TOLERANCE_KW:
                    raise ValueError(f"Native dispatch violated the active power balance at bus {bus}")
                worst_balance = max(worst_balance, abs(residual))
                total["demandKWh"] += load * hours
                total["unservedKWh"] += shed * hours
                total["generationKWh"] += produced[bus] * hours
                total["chargeKWh"] += charged[bus] * hours
                total["dischargeKWh"] += discharged[bus] * hours
                bus_writer.writerow((stamp, bus, load, produced[bus], discharged[bus], charged[bus], imported[bus], shed, residual))
    for key, item in storage.items():
        if "finalKWh" in item and abs(previous_soc[key] - item["finalKWh"]) > TOLERANCE_KWH:
            raise ValueError(f"Native dispatch did not meet the final stored energy for {key}")
    return {**total, "servedKWh": total["demandKWh"] - total["unservedKWh"], "maxBusBalanceResidualKW": worst_balance,
            "lines": [{"lineId": key, "capacityKW": item["capacityKW"], "peakAbsoluteKW": line_peaks[key]}
                      for key, item in lines.items()],
            "storage": [{"storageId": key, "minimumKWh": min_storage[key], "finalKWh": previous_soc[key]} for key in storage]}


def external_supply(job, network, schema, id_field):
    external = job["externalLoad"]
    shed = network.generators_t.p.get("shed-" + external["busId"])
    requested = [value * 1000 for value in external["powerKW"]]
    # Local loads receive available capacity first. Assign remaining curtailment to the imported load.
    served = [max(0., want - max(0., float(shed.iloc[index]) * 1e6)) if shed is not None else want
              for index, want in enumerate(requested)]
    return {"schema": schema, "gridId": job["gridId"],
            id_field: external["sourceId"], "busId": external["busId"], "startAt": job["startAt"],
            "stepSeconds": job["stepSeconds"], "requestedW": requested, "availableW": served}


def run_job(backend, device, request):
    import pandas as pd
    import pypsa

    job = json.loads(request.read_bytes(), object_pairs_hook=unique_object)
    record(job, ("schemaVersion", "gridId", "startAt", "stepSeconds", "steps", "buses", "lines",
                 "generators", "loads", "storage", "unservedCostPerMWh"),
           ("externalLoad", "externalLoads", "acReplay", *(field for field, _, _ in RENEWABLE_REPORTS)))
    if type(job["schemaVersion"]) is not int or job["schemaVersion"] != 1:
        raise ValueError("Expected grid schema version 1")
    grid = identifier(job["gridId"])
    utc, hours = interval_clock(job)
    network = pypsa.Network()
    network.set_snapshots(pd.DatetimeIndex([value.replace(tzinfo=None) for value in utc]))
    network.snapshot_weightings = pd.DataFrame(hours, index=network.snapshots,
                                               columns=network.snapshot_weightings.columns, dtype=float)
    assets = setup_network(network, job, len(utc), pd)
    ac = None
    if "acReplay" in job:
        replay = runpy.run_path(str(Path(__file__).with_name("physical_ai_power_grid_ac.py")))
        ac = replay["ac_settings"](job["acReplay"], assets)
    status, condition = network.optimize(solver_name="highs", solver_options={
        "threads": 1, "time_limit": 45, "primal_feasibility_tolerance": 1e-9, "dual_feasibility_tolerance": 1e-9})
    if (status, condition) != ("ok", "optimal"):
        raise ValueError(f"PyPSA/HiGHS did not find an optimal dispatch: {status}, {condition}")
    summary = {"schema": "panai.grid-dispatch.v1", "gridId": grid, "startAt": job["startAt"],
               "stepSeconds": job["stepSeconds"], "steps": len(utc), "solver": "highs", "model": "linear-active-power",
               "objectiveCost": float(network.objective), **dump_dispatch(network, assets, utc, hours)}
    if "externalLoad" in job:
        external = job["externalLoad"]
        summary["externalLoad"] = {"sourceId": external["sourceId"], "busId": external["busId"],
                                   "demandKWh": math.fsum(external["powerKW"]) * hours}
    files = [request.name, "grid-summary.json", "grid-hourly-buses.csv", "grid-hourly-lines.csv",
             "grid-hourly-storage.csv", "grid-hourly-generators.csv"]
    for field, id_key, filename in RENEWABLE_REPORTS:
        if job.get(field):
            summary[field] = dump_renewable(network, job[field], utc, hours, id_key, filename)
            files.append(filename)
    feedback = {"ev-charging": ("panai.charging-grid-supply.v1", "stationId", "grid-charging-supply.json"),
                "cold-storage": ("panai.cold-grid-supply.v1", "storeId", "grid-cold-supply.json"),
                "milling-machine": ("panai.milling-grid-supply.v1", "machineId", "grid-milling-supply.json"),
                "milling-reservation": ("panai.milling-grid-supply.v1", "machineId", "grid-milling-supply.json"),
                "mineral-processing": ("panai.mineral-grid-supply.v1", "plantId", "grid-mineral-supply.json"),
                "barn-ventilation": ("panai.barn-grid-supply.v1", "barnId", "grid-barn-supply.json"),
                "mushroom-room-ventilation": ("panai.mushroom-room-grid-supply.v1", "facilityId", "grid-mushroom-room-supply.json"),
                "food-thermal-reservation": ("panai.food-thermal-grid-supply.v1", "batchId", "grid-food-thermal-supply.json"),
                "hydraulic-pump-reservation": ("panai.hydraulic-grid-supply.v1", "networkId", "grid-hydraulic-supply.json"),
                "shore-power-reservation": ("panai.shore-grid-supply.v1", "facilityId", "grid-shore-supply.json"),
                "airport-stand": ("panai.airport-stand-grid-supply.v1", "airportId", "grid-airport-stand-supply.json"),
                "pond-aerator": ("panai.pond-aerator-grid-supply.v1", "waterBodyId", "grid-pond-aerator-supply.json"),
                "wood-kiln-heater": ("panai.wood-kiln-grid-supply.v1", "facilityId", "grid-wood-kiln-supply.json"),
                "auxiliary-heat-reservation": ("panai.auxiliary-heat-grid-supply.v1", "heaterId", "grid-auxiliary-heat-supply.json"),
                "fluid-manifold-pump": ("panai.fluid-pump-grid-supply.v1", "manifoldId", "grid-fluid-pump-supply.json"),
                "orchard-wind-machine-reservation": ("panai.orchard-wind-grid-supply.v1", "orchardId", "grid-orchard-wind-supply.json"),
                "quay-crane-reservation": ("panai.quay-crane-grid-supply.v1", "craneId", "grid-quay-crane-supply.json"),
                "rail-traction-reservation": ("panai.rail-grid-supply.v1", "trainId", "grid-rail-supply.json"),
                "rail-fleet-traction-reservation": ("panai.rail-fleet-grid-supply.v1", "feederId", "grid-rail-fleet-supply.json"),
                "surface-pump-reservation": ("panai.surface-pump-grid-supply.v1", "surfaceId", "grid-surface-pump-supply.json"),
                "stormwater-pump-reservation": ("panai.stormwater-pump-grid-supply.v1", "networkId", "grid-stormwater-pump-supply.json")}
    source_kind = job.get("externalLoad", {}).get("sourceKind")
    if source_kind in feedback:
        schema, id_field, filename = feedback[source_kind]
        supply = external_supply(job, network, schema, id_field)
        Path(filename).write_text(json.dumps(supply, allow_nan=False), encoding="utf-8")
        summary["externalLoad"]["suppliedKWh"] = math.fsum(supply["availableW"]) * hours / 1000
        if source_kind in {"milling-machine", "milling-reservation", "mineral-processing", "barn-ventilation",
                           "mushroom-room-ventilation",
                           "airport-stand", "pond-aerator", "wood-kiln-heater", "orchard-wind-machine-reservation",
                           "auxiliary-heat-reservation",
                           "fluid-manifold-pump",
                           "surface-pump-reservation", "stormwater-pump-reservation", "food-thermal-reservation",
                           "hydraulic-pump-reservation", "shore-power-reservation", "quay-crane-reservation"}:
            summary["externalLoad"]["shortfallKWh"] = math.fsum(
                want - served for want, served in zip(supply["requestedW"], supply["availableW"], strict=True)) * hours / 1000
            summary["externalLoad"]["allocationBasis"] = (
                "interval-peak-reservation" if source_kind.endswith("reservation") else "interval-mean-load")
        files.append(filename)
    if "externalLoads" in job:
        allocation, summary["externalLoads"] = shared_allocations(job, network, feedback, hours)
        filename = "grid-shared-supply.json"
        Path(filename).write_text(json.dumps(allocation, allow_nan=False, separators=(",", ":")), encoding="utf-8")
        files.append(filename)
    if ac is not None:
        summary["acReplay"] = replay["run_ac_replay"](pypsa, pd, network, assets, ac, utc, hours)
        files.extend(("grid-ac-buses.csv", "grid-ac-lines.csv", "grid-ac-slack.csv"))
    Path("grid-summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False), encoding="utf-8")
    return {**summary, "files": files}
