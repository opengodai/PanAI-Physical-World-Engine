"""Compile a bounded road scenario and run native Eclipse SUMO."""
import json
import math
from datetime import datetime
from decimal import Decimal
from pathlib import Path
import re
import runpy
import subprocess
import tempfile
import xml.etree.ElementTree as xml

_validation = runpy.run_path(str(Path(__file__).with_name("physical_ai_world.py")))
record = _validation["record"]
scalar = _validation["scalar"]
unique_object = _validation["unique_object"]


def integer(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"Expected an integer in [{low}, {high}]")
    return value


def identified(items, limit):
    if not isinstance(items, list) or not 1 <= len(items) <= limit:
        raise ValueError(f"Expected 1 to {limit} records")
    result = {}
    for item in items:
        name = item.get("id") if isinstance(item, dict) else None
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,47}", name) or name in result:
            raise ValueError("Expected records with distinct alphanumeric IDs")
        result[name] = item
    return result


def seconds_to_milliseconds(value, maximum):
    scalar(value, 0, maximum)
    millis = Decimal(str(value)) * 1000
    if millis != millis.to_integral_value():
        raise ValueError("Time must fall on a whole millisecond")
    return int(millis)


def add_road_speed_windows(additional, road, windows, lanes, limit, dt, stop):
    if not isinstance(windows, list) or not 1 <= len(windows) <= 32:
        raise ValueError(f"Road {road} needs 1 to 32 speed windows")
    step_ms = seconds_to_milliseconds(dt, 2)
    intervals = []
    for window in windows:
        record(window, ("startSeconds", "endSeconds", "speedMps"))
        start, end = (seconds_to_milliseconds(window[key], stop) for key in ("startSeconds", "endSeconds"))
        if start >= end or start % step_ms or end % step_ms:
            raise ValueError(f"Road {road} speed windows need increasing step-aligned times")
        intervals.append((start, end, scalar(window["speedMps"], 0.5, limit)))
    changes = {}
    previous_end = 0
    for start, end, speed in sorted(intervals):
        if start < previous_end:
            raise ValueError(f"Road {road} has overlapping speed windows")
        changes[start] = speed
        changes[end] = -1
        previous_end = end
    sign = xml.SubElement(additional, "variableSpeedSign", id=f"speed-{road}",
                          lanes=" ".join(f"{road}_{index}" for index in range(lanes)))
    for time_ms, speed in changes.items():
        xml.SubElement(sign, "step", time=str(Decimal(time_ms) / 1000), speed=str(speed))


def compile_scenario(job, temp, stop):
    nodes = identified(job["nodes"], 256)
    roads = identified(job["roads"], 512)
    vehicles = {} if job["vehicles"] == [] else identified(job["vehicles"], 1024)
    if len(vehicles) * job["steps"] > 500000:
        raise ValueError("Traffic jobs are limited to 500000 vehicle time steps")
    node_xml = xml.Element("nodes")
    positions = {}
    facilities = {}
    for name, node in nodes.items():
        record(node, ("id", "xM", "yM"), ("junction", "facilityId", "zM"))
        if "facilityId" in node:
            facility = node["facilityId"]
            if not isinstance(facility, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", facility):
                raise ValueError("Expected a stable facility ID on the terminal node")
            facilities[name] = facility
        position = tuple(scalar(node[key], -1e6, 1e6) for key in ("xM", "yM"))
        junction = node.get("junction", "priority")
        if junction not in ("priority", "traffic_light"):
            raise ValueError("Expected a priority or traffic_light junction")
        positions[name] = position
        attributes = {"z": str(scalar(node["zM"], -12000, 9000))} if "zM" in node else {}
        xml.SubElement(node_xml, "node", id=name, x=str(position[0]), y=str(position[1]), type=junction, **attributes)
    edge_xml = xml.Element("edges")
    additional = xml.Element("additional")
    endpoints = {}
    for name, road in roads.items():
        record(road, ("id", "from", "to", "speedMps"), ("lanes", "speedWindows"))
        start, end = road["from"], road["to"]
        if not all(isinstance(node, str) and node in positions for node in (start, end)):
            raise ValueError(f"Road {name} references an unknown node")
        if positions[start] == positions[end]:
            raise ValueError(f"Road {name} has zero length")
        endpoints[name] = (start, end)
        speed = scalar(road["speedMps"], 0.5, 80)
        lanes = integer(road.get("lanes", 1), 1, 8)
        xml.SubElement(edge_xml, "edge", {"id": name, "from": start, "to": end,
                                        "speed": str(speed), "numLanes": str(lanes)})
        if "speedWindows" in road:
            add_road_speed_windows(additional, name, road["speedWindows"], lanes, speed, job["stepSeconds"], stop)
    trips = []
    cargo = {}
    rescue = {}
    destinations = {}
    for name, vehicle in vehicles.items():
        record(vehicle, ("id", "route", "departSeconds"),
               ("cargoMassGrams", "departSpeedMps", "rescue", "woodDryMassGrams"))
        route = vehicle["route"]
        if (not isinstance(route, list) or not 1 <= len(route) <= 64 or
                any(not isinstance(edge, str) or edge not in endpoints for edge in route)):
            raise ValueError(f"Vehicle {name} needs a route of 1 to 64 known roads")
        if any(endpoints[a][1] != endpoints[b][0] for a, b in zip(route, route[1:])):
            raise ValueError(f"Vehicle {name} route is disconnected")
        destinations[name] = (facilities.get(endpoints[route[-1]][1]), route[-1])
        departure = scalar(vehicle["departSeconds"], 0, stop)
        if departure >= stop:
            raise ValueError(f"Vehicle {name} departure falls outside the simulation")
        if "cargoMassGrams" in vehicle:
            facility = facilities.get(endpoints[route[-1]][1])
            if facility is None:
                raise ValueError(f"Cargo vehicle {name} must end at a facility terminal")
            mass = integer(vehicle["cargoMassGrams"], 1, 1000000000)
            dry = integer(vehicle["woodDryMassGrams"], 0, mass) if "woodDryMassGrams" in vehicle else None
            cargo[name] = (facility, route[-1], mass, dry)
        elif "woodDryMassGrams" in vehicle:
            raise ValueError("Dry wood mass requires a declared vehicle payload")
        if "rescue" in vehicle:
            mission = record(vehicle["rescue"], ("incidentId", "reportedSeconds"))
            incident = mission["incidentId"]
            facility, terminal = destinations[name]
            if (name in cargo or facility is None or not isinstance(incident, str) or
                    not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,47}", incident)):
                raise ValueError(f"Rescue vehicle {name} needs an incident ID, a facility terminal and no cargo")
            report_ms = seconds_to_milliseconds(mission["reportedSeconds"], departure)
            dispatch_ms = seconds_to_milliseconds(departure, stop)
            rescue[name] = (incident, facility, terminal, report_ms, dispatch_ms)
        start_speed = scalar(vehicle["departSpeedMps"], 0, roads[route[0]]["speedMps"]) if "departSpeedMps" in vehicle else None
        trips.append((departure, name, route, start_speed))
    if len(cargo) > 256:
        raise ValueError("A road job supports at most 256 cargo manifests")
    if len(rescue) > 256:
        raise ValueError("A road job supports at most 256 rescue missions")
    route_xml = xml.Element("routes")
    xml.SubElement(route_xml, "vType", id="panai_car", vClass="passenger", sigma="0")
    if cargo:
        xml.SubElement(route_xml, "vType", id="panai_truck", vClass="truck", sigma="0")
    if rescue:
        xml.SubElement(route_xml, "vType", id="panai_rescue", vClass="emergency", sigma="0")
    for departure, name, route, start_speed in sorted(trips):
        vehicle_type = "panai_rescue" if name in rescue else "panai_truck" if name in cargo else "panai_car"
        vehicle = xml.SubElement(route_xml, "vehicle", id=name, type=vehicle_type,
                                 depart=str(departure))
        if start_speed is not None:
            vehicle.set("departSpeed", str(start_speed))
        xml.SubElement(vehicle, "route", edges=" ".join(route))
    for root, path in ((node_xml, temp / "nodes.xml"), (edge_xml, temp / "edges.xml"),
                       (route_xml, Path("vehicles.rou.xml"))):
        xml.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)
    speed_signs = "road-speed-control.add.xml" if len(additional) else None
    if speed_signs:
        xml.ElementTree(additional).write(speed_signs, encoding="utf-8", xml_declaration=True)
    return cargo, rescue, destinations, speed_signs


def cargo_arrivals(cargo, tripinfo, stop):
    records = {}
    for trip in xml.parse(tripinfo).getroot().findall("tripinfo"):
        name = trip.attrib["id"]
        if name not in cargo:
            continue
        if name in records:
            raise RuntimeError("SUMO returned a duplicate cargo vehicle trip")
        records[name] = None
        arrival = float(trip.attrib["arrival"])
        if not math.isfinite(arrival):
            raise RuntimeError("SUMO returned a nonfinite arrival time")
        if arrival < 0 or trip.attrib["vaporized"] != "":
            continue
        lane_edge, _, lane_index = trip.attrib["arrivalLane"].rpartition("_")
        if lane_edge != cargo[name][1] or not lane_index.isdigit():
            raise RuntimeError(f"Cargo vehicle {name} arrived outside its terminal road")
        if not 0 <= float(trip.attrib["depart"]) <= arrival:
            raise RuntimeError(f"Cargo vehicle {name} has an invalid departure time")
        records[name] = seconds_to_milliseconds(arrival, stop)
    return [{"vehicleId": name, "facilityId": facility, "massGrams": mass, "arrivalMs": records.get(name),
             **({"woodDryMassGrams": dry} if dry is not None else {})}
            for name, (facility, _, mass, dry) in sorted(cargo.items())]


def rescue_responses(missions, tripinfo, stop):
    trips = {}
    for trip in xml.parse(tripinfo).getroot().findall("tripinfo"):
        name = trip.attrib["id"]
        if name in missions:
            if name in trips:
                raise RuntimeError("SUMO returned a duplicate rescue vehicle trip")
            trips[name] = trip.attrib
    responses = []
    for name, (incident, facility, terminal, report, dispatch) in sorted(missions.items()):
        trip = trips.get(name, {})
        depart = float(trip.get("depart", -1))
        arrival = float(trip.get("arrival", -1))
        if not math.isfinite(depart) or not math.isfinite(arrival):
            raise RuntimeError("SUMO returned a nonfinite rescue time")
        departed = seconds_to_milliseconds(depart, stop) if depart >= 0 else None
        status = "not-departed" if departed is None else "in-progress"
        arrived = None
        reason = trip.get("vaporized", "")
        if reason not in ("", "end"):
            status = "removed"
        elif not reason and arrival >= 0:
            edge, _, lane_index = trip["arrivalLane"].rpartition("_")
            if edge != terminal or not lane_index.isdigit() or departed is None or depart > arrival:
                raise RuntimeError(f"Rescue vehicle {name} has an invalid terminal arrival")
            status = "arrived"
            arrived = seconds_to_milliseconds(arrival, stop)
        if departed is not None and departed < dispatch:
            raise RuntimeError(f"Rescue vehicle {name} departed before dispatch")
        responses.append({"vehicleId": name, "incidentId": incident, "facilityId": facility, "status": status,
                          "reportedMs": report, "scheduledDispatchMs": dispatch, "departedMs": departed,
                          "arrivalMs": arrived, "responseMs": None if arrived is None else arrived - report})
    return responses


def vehicle_frames(source, destination, drive_cycles):
    last = -1.0
    count = 0
    with destination.open("x", encoding="utf-8") as stream:
        events = xml.iterparse(source, events=("start", "end"))
        _, root = next(events)
        for event, step in events:
            if event != "end" or step.tag != "timestep":
                continue
            time = float(step.attrib["time"])
            if not math.isfinite(time) or time <= last:
                raise RuntimeError("SUMO returned invalid trajectory times")
            last = time
            elements = step.findall("vehicle")
            vehicles = {vehicle.attrib["id"]: {
                "frontPositionM": [float(vehicle.attrib["x"]), float(vehicle.attrib["y"])],
                "headingDegClockwiseFromNorth": float(vehicle.attrib["angle"]),
                "speedMps": float(vehicle.attrib["speed"]),
                "laneId": vehicle.get("lane"),
            } for vehicle in elements}
            if drive_cycles:
                millis = seconds_to_milliseconds(time, 4800)
                for vehicle in elements:
                    name = vehicle.attrib["id"]
                    if name in drive_cycles:
                        slope = float(vehicle.attrib["slope"])
                        speed = vehicles[name]["speedMps"]
                        if not math.isfinite(slope) or not math.isfinite(speed):
                            raise RuntimeError("SUMO returned an invalid drive-cycle sample")
                        drive_cycles[name].append((millis, speed, slope, vehicle.attrib["lane"]))
            stream.write(json.dumps({"timeSeconds": time, "vehicles": vehicles}, allow_nan=False,
                                    separators=(",", ":")) + "\n")
            count += 1
            root.remove(step)
    return count


def run_job(_backend, _device, request):
    import sumo

    job = record(json.loads(request.read_bytes(), object_pairs_hook=unique_object),
                 ("schemaVersion", "stepSeconds", "steps", "nodes", "roads", "vehicles"),
                 ("seed", "driveCycleVehicles", "startAt"))
    integer(job["schemaVersion"], 1, 1)
    if "startAt" in job:
        start = job["startAt"]
        if not isinstance(start, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", start):
            raise ValueError("Road scenario startAt must be a whole-second UTC timestamp")
        datetime.fromisoformat(start)
    steps = integer(job["steps"], 1, 2400)
    dt = scalar(job["stepSeconds"], 0.05, 2)
    if not math.isclose(dt, round(dt, 3), abs_tol=1e-12):
        raise ValueError("SUMO stepSeconds must be a multiple of one millisecond")
    stop = round(steps * dt, 3)
    seed = integer(job.get("seed", 42), 0, 2147483647)
    requested = job.get("driveCycleVehicles", [])
    known_vehicles = identified(job["vehicles"], 1024) if requested else {}
    if (not isinstance(requested, list) or len(requested) > 8 or
            any(not isinstance(value, str) or value not in known_vehicles for value in requested) or
            len(requested) != len(set(requested))):
        raise ValueError("Choose up to eight distinct scenario vehicle IDs for drive cycles")
    drive_cycles = {name: [] for name in requested}
    binaries = Path(sumo.SUMO_HOME) / "bin"
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
        temp = Path(directory)
        cargo, rescue, destinations, speed_signs = compile_scenario(job, temp, stop)
        raw_trace = temp / "vehicles.fcd.xml"
        tripinfo = "traffic-tripinfo.xml"
        subprocess.run([binaries / "netconvert", "--node-files", temp / "nodes.xml", "--edge-files",
                        temp / "edges.xml", "--offset.disable-normalization", "true", "--output-file", "roads.net.xml"],
                       timeout=40, check=True)
        tracking_options = ["--time-to-teleport", "-1", "--collision.action", "remove",
                           "--tripinfo-output", tripinfo, "--tripinfo-output.write-unfinished", "true",
                           "--precision", "6" if drive_cycles else "3"] if cargo or rescue or drive_cycles else []
        fcd_attributes = "id,x,y,angle,speed,lane" + (",slope" if drive_cycles else "")
        additional_options = ["--additional-files", speed_signs] if speed_signs else []
        subprocess.run([binaries / "sumo", "--net-file", "roads.net.xml", "--route-files", "vehicles.rou.xml",
                        "--begin", "0", "--end", str(stop), "--step-length", str(dt), "--seed", str(seed),
                        "--fcd-output", raw_trace, "--fcd-output.attributes", fcd_attributes,
                        "--summary", "traffic-summary.xml", "--no-step-log", "true",
                        *tracking_options, *additional_options], timeout=120, check=True)
        frames = vehicle_frames(raw_trace, Path("traffic-state.jsonl"), drive_cycles)
    summary = xml.parse("traffic-summary.xml").getroot().findall("step")
    if not summary or not math.isclose(float(summary[-1].attrib["time"]), stop - dt, abs_tol=0.011):
        raise RuntimeError("SUMO did not run to the requested time horizon")
    totals = summary[-1].attrib
    movements = cargo_arrivals(cargo, tripinfo, stop) if cargo else []
    files = [request.name, "roads.net.xml", "vehicles.rou.xml", "traffic-summary.xml", "traffic-state.jsonl",
             "traffic-arrivals.json"]
    if speed_signs:
        files.append(speed_signs)
    if cargo or rescue or drive_cycles:
        files.append(tripinfo)
    if rescue:
        responses = rescue_responses(rescue, tripinfo, stop)
        Path("rescue-responses.json").write_text(json.dumps({
            "schema": "panai.rescue-arrivals.v1", "stopMs": seconds_to_milliseconds(stop, 4800),
            "responses": responses,
        }, separators=(",", ":"), allow_nan=False), encoding="utf-8")
        files.append("rescue-responses.json")
    if drive_cycles:
        records = {item.attrib["id"]: item.attrib for item in xml.parse(tripinfo).getroot().findall("tripinfo")}
        cycles = []
        for name, samples in drive_cycles.items():
            trip = records.get(name, {})
            status = "unobserved" if not samples else "in-progress"
            facility, terminal = destinations[name]
            arrival_ms = None
            reason = trip.get("vaporized", "")
            if reason not in ("", "end"):
                status = "removed"
            elif not reason and float(trip.get("arrival", -1)) >= 0:
                status = "arrived"
                edge, _, lane_index = trip["arrivalLane"].rpartition("_")
                if edge != terminal or not lane_index.isdigit():
                    raise ValueError(f"Vehicle {name} arrived outside its terminal road")
                arrival_ms = seconds_to_milliseconds(float(trip["arrival"]), stop)
            departure = float(trip.get("depart", -1))
            cycles.append({"vehicleId": name, "status": status, "samples": [row[:3] for row in samples],
                           "laneIds": [row[3] for row in samples], "facilityId": facility, "arrivalMs": arrival_ms,
                           "departureMs": seconds_to_milliseconds(departure, stop) if departure >= 0 else None})
        Path("traffic-drive-cycles.json").write_text(json.dumps({
            "schema": "panai.traffic-drive-cycle.v1", "stepMs": seconds_to_milliseconds(dt, 2), "cycles": cycles,
        }, separators=(",", ":"), allow_nan=False), encoding="utf-8")
        files.append("traffic-drive-cycles.json")
    with Path("traffic-arrivals.json").open("x", encoding="utf-8") as stream:
        json.dump({"schema": "panai.traffic-arrivals.v1", "stopMs": seconds_to_milliseconds(stop, 4800),
                   "cargo": movements, **({"startAt": job["startAt"]} if "startAt" in job else {})},
                  stream, separators=(",", ":"), allow_nan=False)
    return {"schemaVersion": 1, "stopSeconds": stop, "stepSeconds": dt, "seed": seed, "frameCount": frames,
            "plannedVehicles": len(job["vehicles"]), "insertedVehicles": int(totals["inserted"]),
            "arrivedVehicles": int(totals["arrived"]), "peakHaltedVehicles": max(int(s.attrib["halting"]) for s in summary),
            "plannedCargoMassGrams": sum(item["massGrams"] for item in movements),
            "arrivedCargoMassGrams": sum(item["massGrams"] for item in movements if item["arrivalMs"] is not None),
            "files": files}
