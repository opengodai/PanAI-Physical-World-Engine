"""Electric trains on a directed corridor, simulated by Eclipse SUMO."""
import csv
from datetime import datetime
from collections import defaultdict
from contextlib import chdir
import json
import math
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as xml

validation = runpy.run_path(str(Path(__file__).with_name("physical_ai_sumo.py")))
record, scalar, integer, identified, unique_object, milliseconds = (
    validation[name] for name in ("record", "scalar", "integer", "identified", "unique_object", "seconds_to_milliseconds")
)


def write(root, path):
    xml.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)


def corridor(job, directory):
    nodes = xml.Element("nodes")
    positions = {}
    signals = job.get("railSignals", [])
    if (not isinstance(signals, list) or any(not isinstance(item, str) for item in signals) or
            len(set(signals)) != len(signals)):
        raise ValueError("Rail signals must identify distinct route nodes")
    for name, item in identified(job["nodes"], 256).items():
        record(item, ("id", "xM", "yM", "zM"))
        xyz = tuple(scalar(item[key], -1e6, 1e6) for key in ("xM", "yM", "zM"))
        positions[name] = xyz
        xml.SubElement(nodes, "node", id=name, x=str(xyz[0]), y=str(xyz[1]), z=str(xyz[2]),
                       type="rail_signal" if name in signals else "priority")
    tracks = {}
    edges = xml.Element("edges")
    for name, item in identified(job["tracks"], 256).items():
        record(item, ("id", "from", "to", "speedMps"))
        origin, destination = item["from"], item["to"]
        if any(not isinstance(key, str) or key not in positions for key in (origin, destination)):
            raise ValueError("Track must refer to two known nodes")
        a, b = positions[origin], positions[destination]
        horizontal = math.dist(a[:2], b[:2])
        if horizontal < 10 or abs(b[2] - a[2]) / horizontal > .15:
            raise ValueError("Track needs at least 10 metres horizontally and a grade within 15 percent")
        tracks[name] = (origin, destination)
        speed = scalar(item["speedMps"], 2, 160)
        xml.SubElement(edges, "edge", {"id": name, "from": origin, "to": destination, "speed": str(speed),
                                      "allow": "rail_electric", "numLanes": "1", "spreadType": "center"})
    route = job["route"]
    if (not isinstance(route, list) or not 1 <= len(route) <= len(tracks) or
            any(not isinstance(edge, str) or edge not in tracks for edge in route) or
            len(set(route)) != len(route) or
            any(tracks[a][1] != tracks[b][0] for a, b in zip(route, route[1:]))):
        raise ValueError("Expected a connected route with distinct track IDs")
    if not set(signals) <= {tracks[edge][1] for edge in route[:-1]}:
        raise ValueError("Configure block signals at interior junctions of the route")
    write(nodes, directory / "nodes.xml")
    write(edges, directory / "tracks.xml")
    return route


def vehicle_type(route_xml, type_id, train):
    record(train, ("massKg", "lengthM", "maxSpeedMps", "serviceBrakeMps2", "maxTractionKN",
                                     "maxPowerKW", "davisKN", "energy"))
    length = scalar(train["lengthM"], 10, 600)
    mass = scalar(train["massKg"], 10000, 2e6)
    energy = record(train["energy"], ("propulsionEfficiency", "recuperationEfficiency", "auxiliaryPowerW",
                                     "rollingCoefficient", "dragCoefficient", "frontAreaM2"))
    davis = record(train["davisKN"], ("constant", "linearPerMps", "quadraticPerMpsSquared"))
    kind = xml.SubElement(route_xml, "vType", id=type_id, vClass="rail_electric",
                          carFollowModel="Rail", trainType="custom", emissionClass="Energy/unknown", speedFactor="1",
                          length=str(length), mass=str(mass), maxSpeed=str(scalar(train["maxSpeedMps"], 2, 160)),
                          decel=str(scalar(train["serviceBrakeMps2"], .1, 4)),
                          maxTraction=str(scalar(train["maxTractionKN"], 1, 2000)),
                          maxPower=str(scalar(train["maxPowerKW"], 1, 40000)),
                          resCoef_constant=str(scalar(davis["constant"], 0, 500)),
                          resCoef_linear=str(scalar(davis["linearPerMps"], 0, 10)),
                          resCoef_quadratic=str(scalar(davis["quadraticPerMpsSquared"], 0, 1)))
    for key, source, low, high in (
        ("propulsionEfficiency", "propulsionEfficiency", .01, 1),
        ("recuperationEfficiency", "recuperationEfficiency", 0, 1),
        ("constantPowerIntake", "auxiliaryPowerW", 0, 2e6),
        ("rollDragCoefficient", "rollingCoefficient", 0, .1),
        ("airDragCoefficient", "dragCoefficient", 0, 5),
        ("frontSurfaceArea", "frontAreaM2", 1, 40),
    ):
        xml.SubElement(kind, "param", key=key, value=str(scalar(energy[source], low, high)))
    return length


def train_config(job, trains, route, lanes, stop):
    route_xml = xml.Element("routes")
    lengths = {name: vehicle_type(route_xml, "type-" + name, item["vehicle"]) for name,item in trains.items()}
    xml.SubElement(route_xml, "route", id="corridor", edges=" ".join(route))
    platforms = xml.Element("additional")
    order = {edge: i for i, edge in enumerate(route)}
    previous = (-1, 0.)
    planned = {}
    longest = max(lengths.values())
    for name, station in identified(job["stations"], 128).items():
        record(station, ("id", "track", "startM", "endM", "dwellSeconds"))
        edge = station["track"]
        if not isinstance(edge, str) or edge not in order:
            raise ValueError("Every station must lie on the train route")
        lane = edge + "_0"
        start = scalar(station["startM"], 0, lanes[lane][0])
        end = scalar(station["endM"], start, lanes[lane][0])
        dwell = scalar(station["dwellSeconds"], .1, 7200)
        if end - start < longest or (order[edge], start) <= previous:
            raise ValueError("Stations must fit the train and be ordered without overlapping platforms")
        previous = (order[edge], end)
        xml.SubElement(platforms, "trainStop", id=name, lane=lane, startPos=str(start), endPos=str(end))
        planned[name] = (lane, dwell)
    departures = [(scalar(item["departSeconds"], 0, stop), name) for name,item in trains.items()]
    for departure, name in sorted(departures):
        if departure >= stop or lengths[name] + 10 > lanes[route[0] + "_0"][0]:
            raise ValueError("The train must fit on the first track and depart before the horizon")
        overrides = trains[name].get("stationDwellSeconds", {})
        if not isinstance(overrides, dict) or not overrides.keys() <= planned.keys():
            raise ValueError("Train dwell overrides must reference known stations")
        vehicle = xml.SubElement(route_xml, "vehicle", id=name, type="type-" + name, route="corridor",
                                 depart=str(departure), departSpeed="0", departPos="base")
        for station, (_, dwell) in planned.items():
            xml.SubElement(vehicle, "stop", trainStop=station, duration=str(scalar(overrides.get(station,dwell), .1, 7200)))
    write(route_xml, "rail-route.xml")
    write(platforms, "rail-stations.xml")
    return {name: lane for name,(lane,_) in planned.items()}


def trace(lanes, trains, horizon, fleet):
    stats = {name: {"vehicleDrawnWh": 0., "vehicleRegeneratedWh": 0., "maximumSpeedMps": 0.,
                    "maximumSpeedLimitExcessMps": 0., "samples": 0} for name in trains}
    last = -1
    concurrent = 0
    with Path("rail-state.csv").open("x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["timeSeconds", *(["trainId"] if fleet else []),
                         "lane", "lanePositionM", "speedMps", "xM", "yM", "busEnergyWh"])
        for frame in xml.parse("rail-emissions.xml").getroot().findall("timestep"):
            stamp = float(frame.attrib["time"])
            time = milliseconds(stamp, horizon)
            if time <= last:
                raise RuntimeError("Native train samples are out of order")
            last = time
            rows = frame.findall("vehicle")
            concurrent += len(rows) > 1
            for row in rows:
                lane = row.attrib["lane"]
                train = row.attrib["id"]
                if train not in trains or lane not in lanes:
                    raise RuntimeError("Unexpected train or lane in the native railway trace")
                position, speed, x, y, energy = (float(row.attrib[name]) for name in ("pos", "speed", "x", "y", "electricity"))
                if not all(map(math.isfinite, (position, speed, x, y, energy))) or speed < 0:
                    raise RuntimeError("Invalid native railway sample")
                view = stats[train]
                view["samples"] += 1
                view["vehicleDrawnWh"] += max(energy, 0.)
                view["vehicleRegeneratedWh"] += max(-energy, 0.)
                view["maximumSpeedMps"] = max(view["maximumSpeedMps"], speed)
                view["maximumSpeedLimitExcessMps"] = max(view["maximumSpeedLimitExcessMps"], speed - lanes[lane][1])
                writer.writerow([stamp, *([train] if fleet else []), lane, position, speed, x, y, energy])
    if not any(view["samples"] for view in stats.values()):
        raise RuntimeError("SUMO did not insert the train into this scenario")
    for view in stats.values():
        view["vehicleNetWh"] = view["vehicleDrawnWh"] - view["vehicleRegeneratedWh"]
    return stats, concurrent


class WaysideStorage:
    def __init__(self, config, step_ms, supply_efficiency):
        record(config, ("capacityKWh", "initialKWh", "maximumChargeKW", "maximumDischargeKW",
                        "chargeEfficiency", "dischargeEfficiency"), ("gridDischargeTargetKW",))
        self.capacity = scalar(config["capacityKWh"], .001, 1e6) * 1000
        self.initial = scalar(config["initialKWh"], 0, self.capacity / 1000) * 1000
        self.stored = self.initial
        self.maximum_charge = scalar(config["maximumChargeKW"], 0, 1e6) * step_ms / 3600
        self.maximum_discharge = scalar(config["maximumDischargeKW"], 0, 1e6) * step_ms / 3600
        self.charge_efficiency = scalar(config["chargeEfficiency"], .01, 1)
        self.discharge_efficiency = scalar(config["dischargeEfficiency"], .01, 1)
        self.target = scalar(config.get("gridDischargeTargetKW", 0), 0, 1e6) * supply_efficiency * step_ms / 3600

    def exchange(self, surplus, demand):
        charge = min(surplus, self.maximum_charge, max(0., self.capacity - self.stored) / self.charge_efficiency)
        discharge = min(max(0., demand - self.target), self.maximum_discharge, self.stored * self.discharge_efficiency)
        delta = charge * self.charge_efficiency - discharge / self.discharge_efficiency
        self.stored = min(self.capacity, max(0., self.stored + delta))
        loss = charge * (1 - self.charge_efficiency) + discharge * (1 / self.discharge_efficiency - 1)
        return charge, discharge, loss


def rail_supply(job, stats, step_ms, horizon_ms, fleet):
    config = record(job["tractionSupply"], ("startAt", "stepSeconds", "supplyEfficiency", "regenerationTransferEfficiency"),
                    ("waysideStorage", "feederId", "reservationFloorW") if fleet else ("waysideStorage", "reservationFloorW"))
    source = config.get("feederId") if fleet else job["trainId"]
    if not isinstance(source, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", source):
        raise ValueError("Rail traction needs a train or fleet feeder asset ID")
    start = config["startAt"]
    if (not isinstance(start, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", start) or
            ("startAt" in job and start != job["startAt"])):
        raise ValueError("Rail power and train operations must share the same UTC origin")
    datetime.fromisoformat(start)
    period = integer(config["stepSeconds"], 1, 3600)
    period_ms = period * 1000
    count = horizon_ms // period_ms
    if not 1 <= count <= 256 or horizon_ms % period_ms or period_ms % step_ms:
        raise ValueError("Rail power windows must align to SUMO steps and cover the complete scenario")
    efficiency = scalar(config["supplyEfficiency"], .01, 1)
    transfer = scalar(config["regenerationTransferEfficiency"], 0, 1)
    storage = WaysideStorage(config["waysideStorage"], step_ms, efficiency) if "waysideStorage" in config else None
    frames = defaultdict(lambda: [0., 0.])
    with Path("rail-state.csv").open(newline="", encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            stamp = milliseconds(float(row["timeSeconds"]), horizon_ms / 1000)
            if stamp % step_ms or stamp + step_ms > horizon_ms:
                raise ValueError("Native rail energy sample is outside its electrical clock")
            energy = float(row["busEnergyWh"])
            frames[stamp][0] += max(0., energy)
            frames[stamp][1] += max(0., -energy)
    slots = [[0.] * 7 for _ in range(count)]
    store_slots = [[0.] * 4 for _ in range(count)] if storage else []
    for stamp in range(0, horizon_ms, step_ms):
        drawn, regenerated = frames.get(stamp, (0., 0.))
        reused = min(drawn, regenerated * transfer)
        demand = max(0., drawn - reused)
        charge = discharge = 0.
        slot = stamp // period_ms
        if storage:
            surplus = max(0., regenerated * transfer - reused)
            charge, discharge, loss = storage.exchange(surplus, demand)
            history = store_slots[slot]
            history[0] += charge
            history[1] += discharge
            history[2] += loss
            history[3] = storage.stored
        brake_used = min(regenerated, (reused + charge) / transfer) if transfer else 0.
        inlet = (demand - discharge) / efficiency
        watts = inlet * 3600000 / step_ms
        row = slots[slot]
        for index, value in enumerate((drawn, regenerated, reused, max(0., brake_used - reused - charge),
                                       regenerated - brake_used, inlet)):
            row[index] += value
        row[6] = max(row[6], watts)
    filename = "rail-traction-profile.csv"
    with Path(filename).open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        store_columns = ("storageChargeWh", "storageDischargeWh", "storageConversionLossWh", "storedWhEnd") if storage else ()
        writer.writerow(("startSeconds", "durationSeconds", "vehicleDrawnWh", "vehicleRegeneratedWh",
                         "reusedWh", "transferLossWh", "unusedRegenerationWh", "gridImportWh", "gridPeakW", *store_columns))
        for index, row in enumerate(slots):
            writer.writerow((index * period, period, *row, *(store_slots[index] if storage else ())))
    drawn, regenerated, reused, loss, unused, imported, _ = map(math.fsum, zip(*slots, strict=True))
    charge_total = math.fsum(row[0] for row in store_slots)
    discharge_total = math.fsum(row[1] for row in store_slots)
    if (not math.isclose(drawn, math.fsum(row["vehicleDrawnWh"] for row in stats.values()), abs_tol=1e-7) or
            not math.isclose(regenerated, math.fsum(row["vehicleRegeneratedWh"] for row in stats.values()), abs_tol=1e-7) or
            not math.isclose(regenerated, reused + loss + unused + charge_total, abs_tol=1e-7) or
            not math.isclose(drawn, imported * efficiency + reused + discharge_total, abs_tol=1e-7)):
        raise ValueError("Rail vehicle and traction supply energy do not balance")
    load_file, reservation_file = "rail-electrical-load.json", "rail-power-reservation.json"
    mean = [row[5] * 3600 / period for row in slots]
    peaks = [row[6] for row in slots]
    if max(peaks) > 1e9:
        raise ValueError("Rail traction power exceeds the grid transfer contract")
    floor = scalar(config.get("reservationFloorW", 0), 0, 1e9)
    reservation = [max(floor, value) for value in peaks]
    reservation_kind = "rail-fleet-traction-reservation" if fleet else "rail-traction-reservation"
    for name, kind, profile in ((load_file, "rail-traction", mean), (reservation_file, reservation_kind, reservation)):
        result = {"schema": "panai.electrical-load.v1", "sourceKind": kind, "sourceId": source,
                  "startAt": start, "horizonSeconds": len(profile) * period,
                  "energyWh": math.fsum(profile) * period / 3600,
                  "intervals": [[index * period, period, value] for index, value in enumerate(profile)]}
        Path(name).write_text(json.dumps(result, allow_nan=False, separators=(",", ":")), encoding="utf-8")
    summary = {"sourceId": source, "gridImportWh": imported, "vehicleDrawnWh": drawn, "vehicleRegeneratedWh": regenerated,
            "reusedWh": reused, "transferLossWh": loss, "unusedRegenerationWh": unused,
            "supplyLossWh": imported * (1 - efficiency), "peakImportW": max(peaks)}
    if storage:
        conversions = math.fsum(row[2] for row in store_slots)
        residual = math.fsum((storage.initial, charge_total, -discharge_total, -conversions, -storage.stored))
        if abs(residual) > 1e-7 + 1e-10 * (storage.initial + charge_total):
            raise ValueError("Rail wayside storage does not close")
        summary["waysideStorage"] = {"capacityWh": storage.capacity, "initialWh": storage.initial,
                                      "finalWh": storage.stored, "chargeWh": charge_total,
                                      "dischargeWh": discharge_total, "conversionLossWh": conversions,
                                      "balanceResidualWh": residual}
    return summary, [filename, load_file, reservation_file]


def station_events(stations, train_stops, horizon):
    events = {}
    for row in train_stops:
        attrs = row.attrib
        station = attrs.get("busStop", attrs.get("trainStop"))
        if station not in stations or station in events or attrs["lane"] != stations[station]:
            raise RuntimeError("Unexpected simulated station event")
        began = milliseconds(float(attrs["started"]), horizon)
        ended = float(attrs["ended"])
        departure = milliseconds(ended, horizon) if ended >= 0 else None
        if departure is not None and departure < began:
            raise RuntimeError("Train left the platform before arriving")
        events[station] = (began, departure)
    if list(events) != list(stations)[:len(events)]:
        raise RuntimeError("Train station events do not match route order")
    return [{"stationId": name, "arrivalMs": events.get(name, (None, None))[0],
             "departureMs": events.get(name, (None, None))[1]} for name in stations]


def read_trains(job, fleet):
    if not fleet:
        train = job["trainId"]
        if not isinstance(train, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", train):
            raise ValueError("Expected a stable train ID")
        return {train: {"departSeconds": job["departSeconds"], "vehicle": job["vehicle"]}}
    trains = job["trains"]
    if not isinstance(trains, dict) or not 2 <= len(trains) <= 32 or not job["railSignals"]:
        raise ValueError("A railway fleet requires 2 to 32 trains and explicit block signals")
    seen = set()
    configured = {}
    for name, train in trains.items():
        record(train, ("assetId", "departSeconds"), ("stationDwellSeconds", "vehicle"))
        asset = train["assetId"]
        if (not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,47}", name) or
                not isinstance(asset, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", asset) or asset in seen):
            raise ValueError("Each train requires a distinct valid world asset ID")
        seen.add(asset)
        configured[name] = {**train, "vehicle": train.get("vehicle", job.get("vehicle"))}
    return configured


def collect_events(stations, trains, stats, horizon):
    trips = {}
    for trip in xml.parse("rail-trip.xml").getroot().findall("tripinfo"):
        name = trip.attrib["id"]
        if name not in trains or name in trips:
            raise RuntimeError("Unexpected native rail trip")
        trips[name] = trip.attrib
    grouped = defaultdict(list)
    for stop in xml.parse("rail-stop-events.xml").getroot().findall("stopinfo"):
        name = stop.attrib["id"]
        if name not in trains:
            raise RuntimeError("Unexpected train in native stop events")
        grouped[name].append(stop)
    events = []
    for name, train in trains.items():
        trip = trips.get(name)
        if trip is None and stats[name]["samples"]:
            raise RuntimeError("Native rail trip report is missing")
        departure = float(trip["depart"]) if trip is not None else -1.
        arrival = float(trip["arrival"]) if trip is not None else -1.
        complete = arrival >= 0 and trip["vaporized"] == ""
        stops = station_events(stations, grouped[name], horizon)
        if complete and any(item["departureMs"] is None for item in stops):
            raise RuntimeError("Train completed without serving its scheduled stations")
        view = {"trainId": name, "routeComplete": complete,
                "routeArrivalMs": milliseconds(arrival, horizon) if complete else None, "stations": stops}
        if "assetId" in train:
            view.update(assetId=train["assetId"], requestedDepartMs=milliseconds(train["departSeconds"], horizon),
                        actualDepartMs=milliseconds(departure,horizon) if departure>=0 else None)
        events.append(view)
    return events


def headways(events, stations):
    rows = []
    for index, station in enumerate(stations):
        for event_name in ("arrivalMs", "departureMs"):
            stamps = sorted((train["stations"][index][event_name], train["trainId"]) for train in events
                            if train["stations"][index][event_name] is not None)
            for (first, leader), (last, follower) in zip(stamps, stamps[1:]):
                rows.append({"stationId": station, "event": event_name, "leader": leader,
                             "follower": follower, "headwayMs": last - first})
    return rows


def block_occupancy(path, trains, horizon):
    intervals = []
    overlaps = 0
    for signal in xml.parse(path).getroot().iter("railSignal"):
        for block in signal.iter("driveWay"):
            active = {}
            last = -1
            for event in block:
                if event.tag not in ("entry", "exit"):
                    continue
                train = event.attrib["id"]
                at = milliseconds(float(event.attrib["time"]), horizon)
                if train not in trains or at < last:
                    raise RuntimeError("Unexpected train or time in native block occupancy")
                last = at
                if event.tag == "entry":
                    if train in active:
                        raise RuntimeError("Repeated train entry without block exit")
                    overlaps += len(active)
                    view = {"signalId": signal.attrib["id"], "blockId": block.attrib["id"], "trainId": train,
                            "entryMs": at, "exitMs": None}
                    active[train] = view
                    intervals.append(view)
                else:
                    if train not in active:
                        raise RuntimeError("Train left a block without a recorded entry")
                    active.pop(train)["exitMs"] = at
    with Path("rail-block-intervals.json").open("x", encoding="utf-8") as stream:
        json.dump({"schema": "panai.rail-block-intervals.v1", "intervals": intervals}, stream,
                  separators=(",", ":"), allow_nan=False)
    return len(intervals), overlaps


def freight_load(job):
    cargo = record(job["cargoLoad"], ("sourceFacilityId", "destinationFacilityId", "tareMassKg", "payloadMassGrams",
                                     "readyRailOffsetMs", "batches"))
    for name in (cargo["sourceFacilityId"], cargo["destinationFacilityId"]):
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", name):
            raise ValueError("Rail cargo needs valid loading and destination facilities")
    start = job.get("startAt")
    if not isinstance(start, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", start):
        raise ValueError("Rail freight needs an absolute UTC start")
    datetime.fromisoformat(start)
    rows = cargo["batches"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= 512:
        raise ValueError("Rail freight requires a bounded shipment list")
    total, names = 0, set()
    ready = integer(cargo["readyRailOffsetMs"], -10**15, 7200000)
    for batch in rows:
        record(batch, ("jobId", "massGrams", "availableRailOffsetMs"))
        name = batch["jobId"]
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", name) or name in names:
            raise ValueError("Rail freight needs unique batch IDs")
        names.add(name)
        integer(batch["availableRailOffsetMs"], -10**15, ready)
        total += integer(batch["massGrams"], 1, 10**12)
    tare = scalar(cargo["tareMassKg"], 10000, 2e6)
    gross = scalar(job["vehicle"]["massKg"], 10000, 2e6)
    if (total != cargo["payloadMassGrams"] or not math.isclose(gross, tare + total / 1000, rel_tol=1e-12) or
            scalar(job["departSeconds"], 0, 7200) * 1000 + 1e-7 < ready):
        raise ValueError("Rail departure or vehicle mass differs from the archived freight load")
    return cargo


def candidate_train(train, candidate):
    record(candidate, ("delaySeconds", "powerFraction"))
    delay = integer(candidate["delaySeconds"], 0, 7200)
    fraction = scalar(candidate["powerFraction"], .01, 1)
    rating = scalar(train["vehicle"]["maxPowerKW"], 1, 40000) * fraction
    departure = scalar(train["departSeconds"], 0, 7200) + delay
    if rating < 1:
        raise ValueError("Rail replay candidate traction rating is below the native range")
    return {**train, "departSeconds": departure, "vehicle": {**train["vehicle"], "maxPowerKW": rating}}


def replay_candidate(original, candidate, fleet):
    if not fleet:
        modeled = candidate_train(original, candidate)
        return modeled, {"departureSeconds": modeled["departSeconds"],
                         "maximumTractionPowerKW": modeled["vehicle"]["maxPowerKW"]}
    record(candidate, ("trains",))
    overrides = candidate["trains"]
    if not isinstance(overrides, dict) or not overrides.keys() <= original["trains"].keys():
        raise ValueError("Fleet candidate overrides must name original trains")
    defaults = {"delaySeconds": 0, "powerFraction": 1}
    trains, evidence = {}, {}
    for name, plan in original["trains"].items():
        modeled = candidate_train({**plan, "vehicle": plan.get("vehicle", original.get("vehicle"))},
                                  overrides.get(name, defaults))
        trains[name] = modeled
        evidence[name] = {"departureSeconds": modeled["departSeconds"],
                          "maximumTractionPowerKW": modeled["vehicle"]["maxPowerKW"]}
    return {**original, "trains": trains}, {"trains": evidence}


def replay_under_supply(job, request, fleet=False):
    original = dict(job)
    caps = original.pop("tractionGridW")
    policy = record(original.pop("tractionReplayPolicy"), ("candidates",))
    candidates = policy["candidates"]
    if not isinstance(candidates, list) or not 1 <= len(candidates) <= 12:
        raise ValueError("Rail supply replay supports 1 to 12 native train candidates")
    clock = original.get("tractionSupply")
    if not isinstance(clock, dict) or not isinstance(caps, list):
        raise ValueError("Rail supply replay needs an archived traction clock and allocated power")
    duration_ms = milliseconds(original["stepSeconds"], 2) * original["steps"]
    period = integer(clock["stepSeconds"], 1, 3600)
    if duration_ms % (period * 1000) or len(caps) * period * 1000 != duration_ms:
        raise ValueError("Rail supply replay clock differs from the feeder allocation")
    caps = [scalar(value, 0, 1e9) for value in caps]
    original["tractionSupply"] = {key: value for key, value in clock.items() if key != "reservationFloorW"}
    identity_field = "feederId" if fleet else "trainId"
    identity = original.pop("feederId") if fleet else original["trainId"]
    if fleet and identity != clock.get("feederId"):
        raise ValueError("Fleet replay must use the original traction feeder")
    attempts, seen = [], set()
    output = Path.cwd()
    best = None
    with tempfile.TemporaryDirectory(dir=output) as directory:
        for index, candidate in enumerate(candidates):
            modeled, ratings = replay_candidate(original, candidate, fleet)
            key = json.dumps(ratings, sort_keys=True)
            if key in seen:
                raise ValueError("Rail replay candidates must be distinct")
            seen.add(key)
            evidence = {"index": index, **ratings}
            attempts.append(evidence)
            departures = [item["departureSeconds"] for item in ratings["trains"].values()] if fleet else [ratings["departureSeconds"]]
            if max(departures) * 1000 >= duration_ms:
                evidence.update(status="outside-horizon")
                continue
            if not any(caps):
                evidence.update(status="no-feeder-supply")
                continue
            candidate_dir = Path(directory) / str(index)
            candidate_dir.mkdir()
            candidate_path = candidate_dir / "rail-candidate-request.json"
            candidate_path.write_text(json.dumps(modeled, allow_nan=False), encoding="utf-8")
            with chdir(candidate_dir):
                result = run_job("rail-fleet" if fleet else "rail", "cpu", candidate_path)
                with Path("rail-traction-profile.csv").open(newline="", encoding="utf-8") as stream:
                    peaks = [float(row["gridPeakW"]) for row in csv.DictReader(stream)]
                if fleet:
                    arrivals = json.loads(Path("rail-arrivals.json").read_bytes())["trains"]
            excess = max((peak - cap for peak, cap in zip(peaks, caps, strict=True)), default=0.)
            if fleet:
                complete = result["completedTrains"] == result["trainCount"]
                arrival = max(item["routeArrivalMs"] for item in arrivals) / 1000 if complete else None
                safe = result["collisionCount"] == result["blockOccupancyOverlapCount"] == 0
                evidence.update(completedTrains=result["completedTrains"], collisionCount=result["collisionCount"],
                                blockOccupancyOverlapCount=result["blockOccupancyOverlapCount"])
            else:
                complete, arrival, safe = result["routeComplete"], result["routeArrivalSeconds"], True
            if not safe:
                status = "unsafe-traffic"
            elif excess > 1e-6:
                status = "feeder-exceeded"
            else:
                status = "feasible" if complete else "incomplete"
            evidence.update(arrivalSeconds=arrival, maximumExcessW=max(0., excess), status=status)
            if evidence["status"] == "feasible":
                rank = (arrival, result["tractionSupply"]["gridImportWh"], index)
                if best is None or rank < best[0]:
                    best = rank, candidate_dir, result
        files = [request.name, "rail-power-replay.json"]
        selected = None
        metrics = {identity_field: identity, "routeComplete": False, "routeArrivalSeconds": None}
        if best is not None:
            rank, candidate_dir, result = best
            selected = rank[2]
            for filename in result["files"]:
                shutil.copy2(candidate_dir / filename, output / filename)
                files.append(filename)
            metrics = {key: value for key, value in result.items() if key != "files"}
    summary = {"schema": "panai.rail-power-replay.v1", identity_field: identity,
               "status": "feasible" if selected is not None else "no-feasible-service",
               "selectedCandidate": selected, "candidates": attempts}
    Path("rail-power-replay.json").write_text(json.dumps(summary, allow_nan=False), encoding="utf-8")
    return {**metrics, "powerReplay": summary, "files": files}


def run_job(backend, _device, request):
    import sumo

    if backend in {"rail-power-replay", "rail-fleet-power-replay"}:
        return replay_under_supply(json.loads(request.read_bytes(), object_pairs_hook=unique_object), request,
                                   fleet=backend == "rail-fleet-power-replay")
    fleet = backend == "rail-fleet"
    common = ("schemaVersion", "stepSeconds", "steps", "nodes", "tracks", "route", "stations")
    job = record(json.loads(request.read_bytes(), object_pairs_hook=unique_object), common +
                 (("trains", "railSignals") if fleet else ("trainId", "departSeconds", "vehicle")),
                 ("vehicle", "tractionSupply", "tractionReplayPolicy") if fleet else
                 ("startAt", "cargoLoad", "tractionSupply", "tractionReplayPolicy"))
    integer(job["schemaVersion"], 1, 1)
    freight = freight_load(job) if "cargoLoad" in job else None
    trains = read_trains(job, fleet)
    dt = scalar(job["stepSeconds"], .05, 2)
    step_ms = milliseconds(dt, 2)
    steps = integer(job["steps"], 1, 14400)
    horizon = step_ms * steps / 1000
    if horizon > 7200 or steps * len(trains) > 100000:
        raise ValueError("Railway scenarios are limited to two hours or 100000 train time steps")
    binaries = Path(sumo.SUMO_HOME) / "bin"
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
        temp = Path(tmp)
        route = corridor(job, temp)
        subprocess.run([binaries / "netconvert", "--node-files", temp / "nodes.xml", "--edge-files", temp / "tracks.xml",
                        "--offset.disable-normalization", "true", "--no-turnarounds", "true",
                        "--output-file", "rail.net.xml"], timeout=40, check=True)
        net = xml.parse("rail.net.xml").getroot()
        lanes = {item.attrib["id"]: (float(item.attrib["length"]), float(item.attrib["speed"])) for item in net.iter("lane")}
        if fleet and not set(job["railSignals"]) <= {item.get("tl") for item in net.iter("connection")}:
            raise RuntimeError("The compiled railway lacks a declared signal connection")
        stations = train_config(job, trains, route, lanes, horizon)
        blocks = ["rail-blocks.xml", "rail-block-occupancy.xml", "rail-collisions.xml"]
        fleet_options = ["--railsignal-block-output", blocks[0], "--railsignal-vehicle-output", blocks[1],
                         "--collision-output", blocks[2], "--tripinfo-output.write-undeparted", "true"] if fleet else []
        subprocess.run([binaries / "sumo", "--net-file", "rail.net.xml", "--route-files", "rail-route.xml",
                        "--additional-files", "rail-stations.xml", "--end", str(horizon), "--step-length", str(dt),
                        "--seed", "42", "--time-to-teleport", "-1", "--collision.action", "remove", "--precision", "3",
                        "--emission-output", "rail-emissions.xml", "--emission-output.step-scaled", "true",
                        "--emission-output.precision", "6", "--stop-output", "rail-stop-events.xml",
                        "--stop-output.write-unfinished", "true", "--tripinfo-output", "rail-trip.xml",
                        "--tripinfo-output.write-unfinished", "true", "--no-step-log", "true",
                        *fleet_options], timeout=120, check=True)
    stats, concurrent = trace(lanes, trains, horizon, fleet)
    events = collect_events(stations, trains, stats, horizon)
    files = [request.name, "rail.net.xml", "rail-route.xml", "rail-stations.xml", "rail-emissions.xml",
             "rail-stop-events.xml", "rail-trip.xml", "rail-state.csv", "rail-arrivals.json"]
    if fleet:
        files.extend(blocks)
        interval_count, overlaps = block_occupancy(blocks[1], trains, horizon)
        files.append("rail-block-intervals.json")
        headway = headways(events, stations)
        event_file = {"schema": "panai.rail-fleet-events.v1", "trains": events, "headways": headway}
        metrics = {"horizonSeconds": horizon, "trains": stats, "trainCount": len(trains),
                   "completedTrains": sum(train["routeComplete"] for train in events), "concurrentSamples": concurrent,
                   "minimumStationArrivalHeadwayMs": min((item["headwayMs"] for item in headway
                                                          if item["event"]=="arrivalMs"), default=None),
                   "signalledBlockIntervals": interval_count, "blockOccupancyOverlapCount": overlaps,
                   "collisionCount": sum(1 for _ in xml.parse(blocks[2]).getroot().iter("collision"))}
    else:
        event, = events
        arrival_ms = event["routeArrivalMs"]
        event_file = {"schema": "panai.rail-station-events.v1", **event}
        metrics = {"trainId": event["trainId"], "horizonSeconds": horizon, "routeComplete": event["routeComplete"],
                   "routeArrivalSeconds": arrival_ms / 1000 if arrival_ms is not None else None,
                   "stationDepartures": sum(item["departureMs"] is not None for item in event["stations"]),
                   **stats[event["trainId"]]}
        if freight:
            destination = freight["destinationFacilityId"]
            trip = xml.parse("rail-trip.xml").getroot().find("tripinfo")
            actual = float(trip.attrib["depart"]) if trip is not None else -1.
            if actual >= 0 and actual * 1000 + 1e-7 < freight["readyRailOffsetMs"]:
                raise RuntimeError("Native train departed before all cargo finished loading")
            delivery = {"schema": "panai.rail-freight-delivery.v1", "trainId": job["trainId"],
                        "startAt": job["startAt"], "horizonMs": steps * step_ms, "destinationFacilityId": destination,
                        "cargo": [{"jobId": row["jobId"], "facilityId": destination,
                                   "massGrams": row["massGrams"], "arrivalMs": arrival_ms} for row in freight["batches"]]}
            filename = "rail-freight-delivery.json"
            Path(filename).write_text(json.dumps(delivery, allow_nan=False, separators=(",", ":")), encoding="utf-8")
            files.append(filename)
            metrics["freight"] = {"tareMassKg": freight["tareMassKg"], "grossMassKg": job["vehicle"]["massKg"],
                                  "loadedMassGrams": freight["payloadMassGrams"],
                                  "deliveredMassGrams": freight["payloadMassGrams"] if event["routeComplete"] else 0,
                                  "plannedDepartureSeconds": job["departSeconds"],
                                  "actualDepartureSeconds": actual if actual >= 0 else None}
    with Path("rail-arrivals.json").open("x", encoding="utf-8") as stream:
        json.dump(event_file, stream, separators=(",", ":"), allow_nan=False)
    if "tractionSupply" in job:
        metrics["tractionSupply"], power_files = rail_supply(job, stats, step_ms, step_ms * steps, fleet)
        files.extend(power_files)
    return {**metrics, "files": files}
