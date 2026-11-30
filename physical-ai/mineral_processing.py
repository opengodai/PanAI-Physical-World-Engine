"""Mass-balanced steady-state grinding and classification for each operating interval."""

import csv
from datetime import timedelta
import json
import math
from pathlib import Path
import runpy


grid_helpers = runpy.run_path(str(Path(__file__).with_name("physical_ai_power_grid.py")))
record, scalar, unique_object, interval_clock, identifier = (grid_helpers[key] for key in (
    "record", "scalar", "unique_object", "interval_clock", "identifier"))


def series(values, size, low, high):
    if not isinstance(values, list) or len(values) != size:
        raise ValueError("Mineral circuit arrays must match their declared size")
    return [scalar(value, low, high) for value in values]


def circuit(fresh, mill, recycle):
    """Solve from coarse to fine: incoming = fresh + classifier return of mill output."""
    count = len(fresh)
    incoming, discharge = [0.] * count, [0.] * count
    for size in range(count - 1, -1, -1):
        coarser = math.fsum(mill[parent][size] * incoming[parent] for parent in range(size + 1, count))
        arriving = fresh[size] + recycle[size] * coarser
        denominator = 1 - recycle[size] * mill[size][size]
        if arriving > 0 and denominator <= 1e-10:
            raise ValueError("A fed size class cannot leave the grinding circuit")
        incoming[size] = arriving / denominator if arriving else 0.
        discharge[size] = coarser + mill[size][size] * incoming[size]
    returned = [mass * fraction for mass, fraction in zip(discharge, recycle, strict=True)]
    product = [mass * (1 - fraction) for mass, fraction in zip(discharge, recycle, strict=True)]
    if (not math.isclose(math.fsum(product), math.fsum(fresh), rel_tol=1e-9, abs_tol=1e-10) or
            any(not math.isclose(x, f + r, rel_tol=1e-9, abs_tol=1e-10)
                for x, f, r in zip(incoming, fresh, returned, strict=True))):
        raise ValueError("Mineral circuit did not close its feed, recycle and product balances")
    return fresh, incoming, discharge, returned, product


def passing_diameter(edges, distribution, fraction):
    target = math.fsum(distribution) * fraction
    cumulative = 0.
    for index, value in enumerate(distribution):
        if value > 0 and cumulative + value >= target:
            share = (target - cumulative) / value
            return edges[index] * (edges[index + 1] / edges[index]) ** share
        cumulative += value
    raise ValueError("Size distribution needs nonzero material")


def model(job):
    edges = job["sizeEdgesUm"]
    if not isinstance(edges, list) or not 3 <= len(edges) <= 33:
        raise ValueError("Choose 2 to 32 particle size bins")
    edges = series(edges, len(edges), 1, 1e7)
    if any(left >= right for left, right in zip(edges, edges[1:])):
        raise ValueError("Particle size edges must increase from fine to coarse")
    count = len(edges) - 1
    recycle = series(job["classifierReturnFractions"], count, 0, 1)
    if any(left > right for left, right in zip(recycle, recycle[1:])):
        raise ValueError("Classifier coarse return fraction must be nondecreasing with particle size")
    materials = job["components"]
    if not isinstance(materials, list) or not 1 <= len(materials) <= 8:
        raise ValueError("Choose 1 to 8 mineral components")
    components = {}
    for item in materials:
        record(item, ("id", "feedMassFractions", "millPassFractions"))
        name = identifier(item["id"])
        if name in components:
            raise ValueError("Mineral component IDs must be distinct")
        fresh = series(item["feedMassFractions"], count, 0, 1)
        rows = item["millPassFractions"]
        if not isinstance(rows, list) or len(rows) != count:
            raise ValueError("Mill breakage model requires one row for each parent bin")
        rows = [series(row, parent + 1, 0, 1) for parent, row in enumerate(rows)]
        if any(not math.isclose(math.fsum(row), 1., rel_tol=0, abs_tol=1e-10) for row in rows):
            raise ValueError("A mill pass must conserve the mass of each parent bin")
        components[name] = circuit(fresh, rows, recycle)
    total_feed = math.fsum(value for streams in components.values() for value in streams[0])
    if not math.isclose(total_feed, 1., rel_tol=0, abs_tol=1e-10):
        raise ValueError("Combined mineral feed fractions must sum to one")
    multiplier = math.fsum(value for streams in components.values() for value in streams[1])
    if not .9999999 <= multiplier <= 10000:
        raise ValueError("Closed-circuit throughput exceeds the supported recycle range")
    return edges, components, multiplier


def write_sizes(edges, components):
    feed, product = [], []
    with Path("mineral-size-balance.csv").open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("component", "lowerUm", "upperUm", "freshPerTonne", "millFeedPerTonne", "millDischargePerTonne",
                         "returnPerTonne", "productPerTonne", "productGradeInBin"))
        for index, (low, high) in enumerate(zip(edges, edges[1:])):
            feed.append(math.fsum(item[0][index] for item in components.values()))
            product.append(math.fsum(item[4][index] for item in components.values()))
            for name, streams in components.items():
                cell = [item[index] for item in streams]
                grade = cell[-1] / product[-1] if product[-1] else ""
                writer.writerow((name, low, high, *cell, grade))
    return passing_diameter(edges, feed, .8), passing_diameter(edges, product, .8)


def water_model(value, count):
    record(value, ("millSolidsMassFraction", "waterDensityKgM3", "classifierReturnWaterFraction",
                   "productWaterRecoveryFraction", "makeupAvailableM3h"), ("makeupPumpingKWhPerM3", "buffer"))
    solids = scalar(value["millSolidsMassFraction"], .05, .95)
    density = scalar(value["waterDensityKgM3"], 800, 1500)
    split = scalar(value["classifierReturnWaterFraction"], 0, 1)
    recovery = scalar(value["productWaterRecoveryFraction"], 0, 1)
    pumping = scalar(value.get("makeupPumpingKWhPerM3", 0), 0, 1000)
    gross = 1000 * (1 - solids) / (solids * density)
    sent = gross * (1 - split)
    makeup = sent * (1 - recovery)
    factors = {"circulating": gross, "classifierReturn": gross * split, "productSlurry": sent,
               "dewateringReturn": sent * recovery, "productRetained": makeup, "makeup": makeup}
    return factors, series(value["makeupAvailableM3h"], count, 0, 1e7), pumping


class ReturnBuffer:
    def __init__(self, spec, count, hours):
        record(spec, ("capacityM3", "initialM3", "returnDelaySteps"), ("initialInTransitM3",))
        self.capacity = scalar(spec["capacityM3"], .001, 1e9)
        self.volume = scalar(spec["initialM3"], 0, self.capacity)
        self.delay = spec["returnDelaySteps"]
        if type(self.delay) is not int or not 1 <= self.delay <= 256:
            raise ValueError("Dewatering return delay must be 1 to 256 intervals")
        self.hours = hours
        pending = series(spec.get("initialInTransitM3", [0.] * self.delay), self.delay, 0., 1e9)
        self.returns = pending + [0.] * count
        self.initial_in_transit = math.fsum(pending)

    def start_interval(self, index):
        incoming = self.returns[index]
        row = {"bufferStartM3": self.volume, "dewateringArrivedM3": incoming}
        self.volume += incoming
        row["overflowM3"] = max(0., self.volume - self.capacity)
        self.volume = min(self.volume, self.capacity)
        return row

    def finish_interval(self, index, draw_m3h, recovered_m3h):
        draw = min(self.volume, draw_m3h * self.hours)
        self.volume -= draw
        self.returns[index + self.delay] = recovered_m3h * self.hours
        return {"bufferDrawM3h": draw / self.hours, "bufferEndM3": self.volume,
                "dewateringInTransitM3": math.fsum(self.returns[index + 1:index + self.delay + 1])}


def power_limited_gross(available_kw, gross, specific, auxiliary, pumping, water_use, stored_rate):
    if available_kw < auxiliary:
        return 0.
    net_kw = available_kw - auxiliary
    if specific:
        gross = min(gross, net_kw / specific)
    # Pumping contributes only for the portion above the recoverable inventory this interval.
    pumped_specific = specific + pumping * water_use
    if pumping and pumped_specific:
        gross = min(gross, (net_kw + pumping * stored_rate) / pumped_specific)
    return gross


def process_profile(job, feed, multiplier, capacity, specific, auxiliary):
    count, step = job["steps"], job["stepSeconds"]
    hours = step / 3600
    limits = series(job["availableGridW"], count, 0, 1e9) if "availableGridW" in job else [math.inf] * count
    water = water_model(job["water"], count) if "water" in job else None
    if water:
        factors, available, pumping = water
        buffer = ReturnBuffer(job["water"]["buffer"], count, hours) if "buffer" in job["water"] else None
        water_use = factors["productSlurry" if buffer else "makeup"]
    else:
        factors, available, pumping, buffer, water_use = {}, [0.] * count, 0., None, 0.
    schedule, water_rows = [], []
    for index, (requested, available_w) in enumerate(zip(feed, limits, strict=True)):
        state = buffer.start_interval(index) if buffer else {}
        stored_rate = buffer.volume / hours if buffer else 0.
        mechanical = min(requested, capacity)
        water_ready = min(mechanical, (available[index] + stored_rate) / (water_use * multiplier)) if water_use else mechanical
        cap = available_w / 1000
        ready_gross = water_ready * multiplier
        gross = power_limited_gross(cap, ready_gross, specific, auxiliary, pumping, water_use, stored_rate)
        actual = water_ready if gross == ready_gross else gross / multiplier
        freshwater = max(0., water_use * gross - stored_rate)
        pumping_kw = pumping * freshwater
        demand = specific * gross + pumping_kw + (auxiliary if gross else 0.)
        if demand > 1e6 or demand > cap + 1e-8:
            raise ValueError("Mineral-process demand exceeds its power contract")
        schedule.append({"startSeconds": index * step, "durationSeconds": step, "offeredFeedTph": requested,
                         "processedFeedTph": actual, "unprocessedFeedTph": requested - actual,
                         "millThroughputTph": gross, "recycleTph": max(0., gross - actual), "productTph": actual,
                         "demandKW": demand, "mechanicalDeferredTph": requested - mechanical,
                         "waterDeferredTph": mechanical - water_ready, "powerDeferredTph": water_ready - actual})
        if water:
            streams = {key + "M3h": factor * gross for key, factor in factors.items()}
            streams["makeupM3h"] = freshwater
            if buffer:
                state.update(buffer.finish_interval(index, water_use * gross - freshwater, streams["dewateringReturnM3h"]))
            water_rows.append({"startSeconds": index * step, "durationSeconds": step, "makeupAvailableM3h": available[index],
                               **streams, "makeupPumpingKW": pumping_kw, **state})
    return schedule, water_rows, buffer


def water_summary(rows, hours, buffer):
    water = {key.removesuffix("h"): math.fsum(row[key] for row in rows) * hours
             for key in rows[0] if key.endswith("M3h")}
    water["makeupPumpingKWh"] = math.fsum(row["makeupPumpingKW"] for row in rows) * hours
    input_keys = ("classifierReturnM3", "makeupM3", "dewateringReturnM3")
    if "bufferStartM3" in rows[0]:
        arrived = math.fsum(row["dewateringArrivedM3"] for row in rows)
        overflow = math.fsum(row["overflowM3"] for row in rows)
        initial, final, pending = rows[0]["bufferStartM3"], rows[-1]["bufferEndM3"], rows[-1]["dewateringInTransitM3"]
        basin_in, basin_out = initial + arrived, math.fsum((final, overflow, water["bufferDrawM3"]))
        if (not math.isclose(basin_in, basin_out, rel_tol=1e-9, abs_tol=1e-8) or
                not math.isclose(water["dewateringReturnM3"] + buffer.initial_in_transit, arrived + pending,
                                 rel_tol=1e-9, abs_tol=1e-8)):
            raise ValueError("Dewatering queue or return buffer balance did not close")
        water["buffer"] = {"initialM3": initial, "finalM3": final, "arrivedM3": arrived, "overflowM3": overflow,
                           "initialInTransitM3": buffer.initial_in_transit, "inTransitM3": pending,
                           "balanceResidualM3": basin_in - basin_out}
        input_keys = ("classifierReturnM3", "makeupM3", "bufferDrawM3")
    water["circulationResidualM3"] = water["circulatingM3"] - math.fsum(water[key] for key in input_keys)
    external_in, external_out = water["makeupM3"], water["productRetainedM3"]
    if "buffer" in water:
        state = water["buffer"]
        external_in += state["initialM3"] + state["initialInTransitM3"]
        external_out += math.fsum(state[key] for key in ("finalM3", "overflowM3", "inTransitM3"))
    water["externalBalanceResidualM3"] = external_in - external_out
    if (not math.isclose(external_in, external_out, rel_tol=1e-9, abs_tol=1e-8) or
            not math.isclose(water["circulatingM3"], math.fsum(water[key] for key in input_keys), rel_tol=1e-9, abs_tol=1e-8)):
        raise ValueError("Mineral processing water balance did not close")
    return water


def write_profile(filename, rows):
    with Path(filename).open("x", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def run_job(_backend, _device, request):
    job = record(json.loads(request.read_bytes(), object_pairs_hook=unique_object), (
        "schemaVersion", "plantId", "startAt", "stepSeconds", "steps", "sizeEdgesUm", "classifierReturnFractions",
        "components", "freshFeedTph", "millCapacityTph", "classifierCapacityTph", "power"),
        ("productP80LimitUm", "bondWorkIndexKWhPerTonne", "water", "availableGridW"))
    if type(job["schemaVersion"]) is not int or job["schemaVersion"] != 1:
        raise ValueError("Expected mineral-processing schema version 1")
    name = identifier(job["plantId"])
    times, hours = interval_clock(job)
    steps, step = job["steps"], job["stepSeconds"]
    feed = series(job["freshFeedTph"], steps, 0, 1e6)
    mill_capacity = scalar(job["millCapacityTph"], .001, 1e6)
    screen_capacity = scalar(job["classifierCapacityTph"], .001, 1e6)
    power = record(job["power"], ("millKWhPerThroughputTonne", "classifierKWhPerThroughputTonne", "auxiliaryKW"))
    mill_coefficient, screen_coefficient, auxiliary = (scalar(power[key], 0, 1e5) for key in (
        "millKWhPerThroughputTonne", "classifierKWhPerThroughputTonne", "auxiliaryKW"))
    edges, components, multiplier = model(job)
    f80, p80 = write_sizes(edges, components)
    limit = scalar(job["productP80LimitUm"], 1, 1e7) if "productP80LimitUm" in job else None
    meets = None if limit is None else p80 <= limit
    bond = None
    if "bondWorkIndexKWhPerTonne" in job:
        work_index = scalar(job["bondWorkIndexKWhPerTonne"], .001, 1000)
        # The GMG reference applies to size reduction down to approximately 70 micrometres.
        if 70 <= p80 < f80:
            bond = work_index * (10 / math.sqrt(p80) - 10 / math.sqrt(f80))
    capacity = min(mill_capacity, screen_capacity) / multiplier
    schedule, water_rows, buffer = process_profile(job, feed, multiplier, capacity,
                                                   mill_coefficient + screen_coefficient, auxiliary)
    demand_kw = [row["demandKW"] for row in schedule]
    energy = math.fsum(demand_kw) * hours
    intervals = [[index * step, step, kw * 1000] for index, kw in enumerate(demand_kw)]
    load = {"schema": "panai.electrical-load.v1", "sourceKind": "mineral-processing", "sourceId": name,
            "startAt": job["startAt"], "horizonSeconds": steps * step, "energyWh": energy * 1000, "intervals": intervals}
    Path("mineral-electrical-load.json").write_text(json.dumps(load, allow_nan=False), encoding="utf-8")
    write_profile("mineral-process-timeline.csv", schedule)
    def tonnes(key):
        return math.fsum(row[key] for row in schedule) * hours

    processed_t = tonnes("processedFeedTph")
    offered_t = math.fsum(feed) * hours
    recycled_t = tonnes("recycleTph")
    parts = {key: math.fsum(value[4]) * processed_t for key, value in components.items()}
    summary = {
        "schema": "panai.mineral-processing-result.v1", "plantId": name, "startAt": job["startAt"],
        "stepSeconds": step, "steps": steps, "feedF80Um": f80, "productP80Um": p80, "productP80LimitUm": limit,
        "meetsProductP80": meets, "bondReferenceKWhPerFreshTonne": bond,
        "offeredFeedTonnes": offered_t, "processedFeedTonnes": processed_t, "unprocessedFeedTonnes": offered_t - processed_t,
        "mechanicalDeferredTonnes": tonnes("mechanicalDeferredTph"), "waterDeferredTonnes": tonnes("waterDeferredTph"),
        "powerDeferredTonnes": tonnes("powerDeferredTph"),
        "productTonnes": math.fsum(parts.values()), "productComponentsTonnes": parts, "recycledTonnes": recycled_t,
        "massBalanceResidualTonnes": math.fsum(parts.values()) - processed_t,
        "circulatingLoadRatio": max(0., multiplier - 1), "maximumFreshFeedTph": capacity,
        "millPeakThroughputTph": max(row["millThroughputTph"] for row in schedule),
        "demandKWh": energy, "peakDemandKW": max(demand_kw),
    }
    extra_files = []
    if water_rows:
        write_profile("mineral-water-balance.csv", water_rows)
        extra_files.append("mineral-water-balance.csv")
        summary["water"] = water_summary(water_rows, hours, buffer)
    if buffer:
        next_start = (times[-1] + timedelta(seconds=step)).isoformat(timespec="seconds").replace("+00:00", "Z")
        state = {"schema": "panai.mineral-return-buffer.v1", "plantId": name, "nextStartAt": next_start,
                 "stepSeconds": step, "capacityM3": buffer.capacity, "returnDelaySteps": buffer.delay,
                 "volumeM3": buffer.volume, "inTransitM3": buffer.returns[steps:]}
        Path("mineral-return-buffer.json").write_text(json.dumps(state, allow_nan=False), encoding="utf-8")
        extra_files.append("mineral-return-buffer.json")
    if "availableGridW" in job:
        budget = math.fsum(job["availableGridW"]) * hours / 1000
        summary["gridSupply"] = {"availableKWh": budget, "usedKWh": energy, "unusedKWh": max(0., budget - energy)}
    Path("mineral-process-summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False), encoding="utf-8")
    return {**summary, "files": [request.name, "mineral-process-summary.json", "mineral-size-balance.csv",
                                 "mineral-process-timeline.csv", "mineral-electrical-load.json", *extra_files]}
