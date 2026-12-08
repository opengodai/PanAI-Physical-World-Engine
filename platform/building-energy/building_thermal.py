"""Translate explicit IFC space boundaries to an EnergyPlus ideal-loads model."""

from collections import defaultdict, deque
import csv
from datetime import date, datetime, timedelta
import hashlib
import io
from itertools import groupby
import json
import math
import os
from pathlib import Path
import re
import runpy
import sqlite3
import subprocess
from tempfile import TemporaryDirectory

import numpy as np


def record(value, required, optional=()):
    if not isinstance(value, dict) or not set(required) <= value.keys() <= set(required) | set(optional):
        raise ValueError(f"Expected fields {', '.join(required)} with optional fields {', '.join(optional)}")
    return value


def scalar(value, low, high):
    if type(value) not in (int, float) or not low <= value <= high:
        raise ValueError(f"Expected a number in [{low}, {high}]")
    return float(value)


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate field: {key}")
        result[key] = value
    return result


def heat_pump_replay():
    source = Path(__file__).resolve()
    if source.name == "physical_ai_building_thermal.py":
        # The existing engine and standalone installed worker share the same
        # adjacent module name.
        module = source.with_name("physical_ai_building_heat_pump.py")
    else:
        # The independent source archive preserves the HVAC source boundary.
        module = source.parent.parent / "building-hvac" / "building_heat_pump.py"
    return runpy.run_path(str(module))


MAX_IFC_BYTES = 32 * 1024 * 1024
MAX_EPW_BYTES = 8 * 1024 * 1024
GEOMETRY_TOLERANCE_M = 1e-5
IFC_GUID = r"[0-3][A-Za-z0-9_$]{21}"
OUTPUTS = {
    "zoneAirC": ("Zone Mean Air Temperature", "C"),
    "outsideAirC": ("Site Outdoor Air Drybulb Temperature", "C"),
    "heatingJ": ("Zone Ideal Loads Supply Air Total Heating Energy", "J"),
    "coolingJ": ("Zone Ideal Loads Supply Air Total Cooling Energy", "J"),
}
WINDOW_OUTPUTS = {
    "transmittedSolarJ": "Surface Window Transmitted Solar Radiation Energy",
    "windowHeatGainJ": "Surface Window Heat Gain Energy",
    "windowHeatLossJ": "Surface Window Heat Loss Energy",
}
OPERATING_OUTPUTS = {
    "people": (("occupants", "Zone People Occupant Count", "", "personHours", 1),
               ("peopleHeatJ", "Zone People Total Heating Energy", "J", "peopleHeatKWh", 3600000)),
    "lighting": (("lightingJ", "Zone Lights Electricity Energy", "J", "lightingKWh", 3600000),),
    "equipment": (("equipmentJ", "Zone Electric Equipment Electricity Energy", "J", "equipmentKWh", 3600000),),
    "infiltration": (("infiltrationStdM3", "Zone Infiltration Standard Density Volume", "m3", "infiltrationStdM3", 1),),
    "outdoorAir": (("outdoorAirStdM3s", "Zone Ideal Loads Outdoor Air Standard Density Volume Flow Rate", "m3/s",
                    "outdoorAirStdM3", 1 / 3600),),
}


def identifier(value, pattern=r"[A-Za-z0-9_-]{1,64}"):
    if not isinstance(value, str) or not re.fullmatch(pattern, value):
        raise ValueError("Expected a stable model, building or IFC identifier")
    return value


def registered_file(input_id, suffix, kind, maximum_bytes):
    registry = Path(os.environ["PANAI_BUILDING_THERMAL_REGISTRY"]).resolve(strict=True)
    with registry.open("rb") as stream:
        raw = stream.read(131073)
    if len(raw) > 131072:
        raise ValueError("Building model registry is too large")
    entries = json.loads(raw, object_pairs_hook=unique_object)
    if not isinstance(entries, dict) or input_id not in entries:
        raise ValueError(f"Unknown registered {kind}")
    entry = record(entries[input_id], ("file", "sha256"))
    if (not isinstance(entry["file"], str) or not isinstance(entry["sha256"], str) or
            not re.fullmatch(r"[0-9a-f]{64}", entry["sha256"])):
        raise ValueError(f"A {kind} registry entry requires a file and lowercase SHA-256")
    relative = Path(entry["file"])
    if relative.is_absolute() or ".." in relative.parts or relative.suffix.lower() != suffix:
        raise ValueError(f"Use a registry-relative {kind} file with suffix {suffix}")
    path = (registry.parent / relative).resolve(strict=True)
    if registry.parent not in path.parents or not path.is_file():
        raise ValueError(f"Registered {kind} escaped its registry directory")
    with path.open("rb") as stream:
        raw = stream.read(maximum_bytes + 1)
    digest = hashlib.sha256(raw).hexdigest()
    if len(raw) > maximum_bytes or digest != entry["sha256"]:
        raise ValueError(f"Registered {kind} exceeds its size limit or its checksum changed")
    return raw, digest


def registered_weather(config):
    record(config, ("weatherId", "calendarYear"))
    weather_id = identifier(config["weatherId"])
    year = config["calendarYear"]
    if type(year) is not int or not 1901 <= year <= 2099:
        raise ValueError("EPW calendarYear must be an integer from 1901 through 2099")
    contents, digest = registered_file(weather_id, ".epw", "EPW weather", MAX_EPW_BYTES)
    rows = csv.reader(io.StringIO(contents.decode("latin-1"), newline=""))
    headers = [next(rows, []) for _ in range(8)]
    location, period = headers[0], headers[-1]
    if (len(location) < 10 or location[0].strip().upper() != "LOCATION" or len(period) != 7 or
            [value.strip().upper() for value in period[:3]] != ["DATA PERIODS", "1", "1"] or
            [value.replace(" ", "") for value in period[5:7]] != ["1/1", "12/31"]):
        raise ValueError("EPW must declare a station and one full hourly January–December data period")
    start = date(year, 1, 1)
    days = (date(year + 1, 1, 1) - start).days
    if days == 366 and [value.strip().upper() for value in headers[4][:2]] != ["HOLIDAYS/DAYLIGHT SAVINGS", "YES"]:
        raise ValueError("EPW does not declare leap-day support for the requested year")
    for offset in range(days):
        day = start + timedelta(days=offset)
        for hour in range(1, 25):
            row = next(rows, [])
            try:
                month, day_of_month, end_hour, minute = map(int, row[1:5])
            except ValueError as error:
                raise ValueError(f"EPW has an invalid or missing record on {day} at hour {hour}") from error
            if (len(row) < 35 or (month, day_of_month, end_hour) != (day.month, day.day, hour) or
                    minute not in (0, 60)):
                raise ValueError(f"EPW has an invalid or out-of-order record on {day} at hour {hour}")
    if any(row for row in rows):
        raise ValueError("EPW contains records outside the requested full-year calendar")
    bounds = ((-90, 90), (-180, 180), (-12, 14), (-500, 9000))
    latitude, longitude, timezone, elevation = (scalar(float(raw), *limit) for raw, limit in zip(location[6:10], bounds))
    minutes = round(timezone * 60)
    if not math.isclose(timezone * 60, minutes, abs_tol=1e-6):
        raise ValueError("EPW time zone must be expressible in whole minutes")
    return contents, {"weatherId": weather_id, "sha256": digest, "calendarYear": year,
                      "hours": days * 24, "station": location[1].strip(), "stationCode": location[5].strip(),
                      "latitudeDeg": latitude, "longitudeDeg": longitude, "timeZoneHours": timezone,
                      "utcOffsetMinutes": minutes, "elevationM": elevation}


def point_key(vertex):
    return tuple(round(float(coord) / GEOMETRY_TOLERANCE_M) for coord in vertex)


def boundary_loop(curve, mapping, origin, metre_scale, uid):
    if curve.is_a("IfcPolyline"):
        uv = [point.Coordinates for point in curve.Points]
    elif curve.is_a("IfcIndexedPolyCurve") and not curve.Segments:
        uv = curve.Points.CoordList
    else:
        raise ValueError(f"Boundary {uid} needs a linear polygon")
    points = np.asarray(uv, dtype=float)
    if points.ndim != 2 or points.shape[1] != 2 or not 3 <= len(points) <= 65 or not np.isfinite(points).all():
        raise ValueError(f"Boundary {uid} has invalid plane vertices")
    planar = np.column_stack((points, np.zeros(len(points)), np.ones(len(points))))
    xyz = (planar @ mapping.T)[:, :3] * metre_scale - origin
    if not np.isfinite(xyz).all() or np.max(np.abs(xyz)) > 100000:
        raise ValueError(f"Boundary {uid} has invalid model coordinates")
    keys = [point_key(vertex) for vertex in xyz]
    if keys[0] == keys[-1]:
        xyz, keys = xyz[:-1], keys[:-1]
    if len(keys) < 3 or len(keys) != len(set(keys)):
        raise ValueError(f"Boundary {uid} has repeated or insufficient vertices")
    return xyz, keys


def boundary_polygon(rel, placement, origin, metre_scale):
    from ifcopenshell.util.placement import get_axis2placement

    connection = rel.ConnectionGeometry
    surface = connection.SurfaceOnRelatingElement if connection and connection.is_a("IfcConnectionSurfaceGeometry") else None
    if not surface or not surface.is_a("IfcCurveBoundedPlane"):
        raise ValueError(f"Boundary {rel.GlobalId} needs an IfcCurveBoundedPlane")
    mapping = placement @ get_axis2placement(surface.BasisSurface.Position)
    vertices, keys = boundary_loop(surface.OuterBoundary, mapping, origin, metre_scale, rel.GlobalId)
    inner = surface.InnerBoundaries or ()
    if len(inner) > 64:
        raise ValueError(f"Boundary {rel.GlobalId} has too many openings")
    holes = [boundary_loop(loop, mapping, origin, metre_scale, rel.GlobalId)[0] for loop in inner]
    return vertices, keys, holes


def normal(vertices):
    local = vertices - vertices[0]
    return np.cross(local, np.roll(local, -1, axis=0)).sum(axis=0) / 2


def orient_shell(space_id, surfaces):
    uses = defaultdict(list)
    for index, surface in enumerate(surfaces):
        keys = surface["keys"]
        for a, b in zip(keys, keys[1:] + keys[:1]):
            uses[tuple(sorted((a, b)))].append((index, a < b))
    adjacency = defaultdict(list)
    for edge in uses.values():
        if len(edge) != 2 or edge[0][0] == edge[1][0]:
            raise ValueError(f"Space {space_id} has an open or nonmanifold boundary shell")
        (a, direction_a), (b, direction_b) = edge
        same_direction = direction_a == direction_b
        adjacency[a].append((b, same_direction))
        adjacency[b].append((a, same_direction))
    flips = {0: False}
    pending = deque([0])
    while pending:
        index = pending.popleft()
        for other, invert in adjacency[index]:
            flip = flips[index] ^ invert
            if other not in flips:
                flips[other] = flip
                pending.append(other)
            elif flips[other] != flip:
                raise ValueError(f"Space {space_id} has inconsistent boundary orientation")
    if len(flips) != len(surfaces):
        raise ValueError(f"Space {space_id} needs a single connected shell")
    reference = surfaces[0]["vertices"][0]
    volume = 0.
    for i, surface in enumerate(surfaces):
        if flips[i]:
            surface["vertices"] = surface["vertices"][::-1]
        xyz = surface["vertices"]
        vector = normal(xyz)
        if np.linalg.norm(vector) <= GEOMETRY_TOLERANCE_M ** 2:
            raise ValueError(f"Boundary {surface['id']} has zero area")
        volume += float(np.dot(vector, xyz[0] - reference)) / 3
    if abs(volume) < .001:
        raise ValueError(f"Space {space_id} has insufficient enclosed volume")
    if volume < 0:
        for surface in surfaces:
            surface["vertices"] = surface["vertices"][::-1]
    return abs(volume)


def match_windows(boundaries, windows):
    from shapely.geometry import Polygon

    grouped = defaultdict(list)
    for window in windows.values():
        parent = boundaries.get(window["parent"])
        if parent is None or parent["space"] != window["space"] or parent["boundary"] != "EXTERNAL":
            raise ValueError(f"Window {window['id']} needs an exterior host boundary in the same space")
        grouped[window["parent"]].append(window)
    epsilon = GEOMETRY_TOLERANCE_M
    for uid, parent in boundaries.items():
        children = grouped[uid]
        if not children and not parent["holes"]:
            continue
        vertices = parent["vertices"]
        axis = vertices[1] - vertices[0]
        u = axis / np.linalg.norm(axis)
        outward = normal(vertices)
        perpendicular = outward / np.linalg.norm(outward)
        v = np.cross(perpendicular, u)

        def polygon(points):
            relative = points - vertices[0]
            if np.max(np.abs(relative @ perpendicular)) > epsilon:
                raise ValueError(f"Opening on {uid} is not coplanar with its host boundary")
            shape = Polygon(np.column_stack((relative @ u, relative @ v)))
            if not shape.is_valid or shape.area <= epsilon ** 2:
                raise ValueError(f"Invalid opening or host polygon on {uid}")
            return shape

        gross = polygon(vertices)
        holes = [polygon(points) for points in parent["holes"]]
        seen = []
        for window in children:
            xyz = window["vertices"]
            shape = polygon(xyz)
            if len(xyz) not in (3, 4) or shape.convex_hull.area - shape.area > epsilon ** 2:
                raise ValueError(f"Window {window['id']} needs a convex triangle or quadrilateral")
            if not gross.buffer(epsilon).covers(shape):
                raise ValueError(f"Window {window['id']} extends outside its host boundary")
            if any(old.intersection(shape).area > epsilon ** 2 for old in seen):
                raise ValueError(f"Overlapping windows on boundary {uid}")
            seen.append(shape)
            if np.dot(normal(xyz), perpendicular) < 0:
                window["vertices"] = xyz[::-1]
        if holes:
            for shape in seen:
                index = next((i for i, hole in enumerate(holes)
                              if hole.boundary.hausdorff_distance(shape.boundary) <= epsilon), None)
                if index is None:
                    raise ValueError(f"Host holes and window boundaries do not match on {uid}")
                holes.pop(index)
            if holes:
                raise ValueError(f"Host holes without corresponding window boundaries on {uid}")
        parent["windowArea"] = math.fsum(shape.area for shape in seen)


def extract_zones(model, seeds, assignments, adiabatic, glazing):
    from ifcopenshell.util.placement import get_local_placement
    from ifcopenshell.util.unit import calculate_unit_scale, get_project_unit

    if not isinstance(seeds, list) or not 1 <= len(seeds) <= 32:
        raise ValueError("Choose 1 to 32 IFC spaces")
    if not isinstance(assignments, dict) or not 1 <= len(assignments) <= 1024:
        raise ValueError("Map IFC element GlobalIds to named constructions")
    if not isinstance(adiabatic, list) or len(adiabatic) > 1024:
        raise ValueError("Specify adiabatic boundary GlobalIds as a list")
    adiabatic_ids = {identifier(value, IFC_GUID) for value in adiabatic}
    assignments = {identifier(key, IFC_GUID): identifier(value) for key, value in assignments.items()}
    if get_project_unit(model, "LENGTHUNIT") is None:
        raise ValueError("The IFC project must declare a length unit")
    scale = calculate_unit_scale(model)
    if not math.isfinite(scale) or scale <= 0:
        raise ValueError("IFC length unit does not have a positive metre scale")
    spaces = {space.GlobalId: space for space in model.by_type("IfcSpace")}
    zones, boundaries, windows, origin = {}, {}, {}, None
    for seed in seeds:
        record(seed, ("spaceGlobalId", "heatingC", "coolingC"))
        uid = identifier(seed["spaceGlobalId"], IFC_GUID)
        space = spaces.get(uid)
        if uid in zones or space is None or not space.ObjectPlacement or not space.ObjectPlacement.is_a("IfcLocalPlacement"):
            raise ValueError(f"Expected a distinct IFC space with local placement, got {uid}")
        heat = scalar(seed["heatingC"], 5, 32)
        cool = scalar(seed["coolingC"], heat + .5, 45)
        placement = get_local_placement(space.ObjectPlacement)
        if origin is None:
            origin = placement[:3, 3] * scale
        declared = list(space.BoundedBy)
        if not 4 <= len(declared) <= 256:
            raise ValueError(f"Space {uid} needs 4 to 256 declared geometric boundaries")
        surfaces = []
        for rel in declared:
            if rel.GlobalId in boundaries or rel.GlobalId in windows:
                raise ValueError("Duplicate IFC boundary GlobalId")
            if rel.PhysicalOrVirtualBoundary != "PHYSICAL":
                raise ValueError(f"Boundary {rel.GlobalId} must be a physical boundary")
            element = rel.RelatedBuildingElement
            parent = getattr(rel, "ParentBoundary", None)
            if parent or (element and element.is_a("IfcWindow")):
                if (not parent or not element or not element.is_a("IfcWindow") or
                        rel.InternalOrExternalBoundary != "EXTERNAL" or getattr(rel, "CorrespondingBoundary", None)):
                    raise ValueError(f"Boundary {rel.GlobalId} needs an exterior IfcWindow with a parent boundary")
                if element.GlobalId not in glazing:
                    raise ValueError(f"Window {element.GlobalId} needs glazing performance")
                vertices, _, holes = boundary_polygon(rel, placement, origin, scale)
                if holes or len(windows) >= 64:
                    raise ValueError("A job supports up to 64 window boundaries without inner loops")
                windows[rel.GlobalId] = {"id": rel.GlobalId, "name": f"W{rel.id()}", "space": uid,
                    "element": element.GlobalId, "parent": parent.GlobalId, "vertices": vertices}
                continue
            construction = assignments.get(element.GlobalId) if element else None
            if not construction:
                raise ValueError(f"Boundary {rel.GlobalId} lacks an assigned element construction")
            vertices, keys, holes = boundary_polygon(rel, placement, origin, scale)
            counterpart = getattr(rel, "CorrespondingBoundary", None)
            surface = {"id": rel.GlobalId, "name": f"S{rel.id()}", "space": uid, "element": element.GlobalId,
                       "construction": construction, "vertices": vertices, "keys": keys, "holes": holes, "reverseLayers": False,
                       "boundary": "Adiabatic" if rel.GlobalId in adiabatic_ids else rel.InternalOrExternalBoundary,
                       "counterpart": counterpart.GlobalId if counterpart else None}
            surfaces.append(surface)
            boundaries[rel.GlobalId] = surface
        if len(surfaces) < 4:
            raise ValueError(f"Space {uid} needs at least four host boundaries")
        volume = orient_shell(uid, surfaces)
        zones[uid] = {"name": f"Z{space.id()}", "heating": heat, "cooling": cool, "volume": volume, "surfaces": surfaces}
    if not adiabatic_ids <= boundaries.keys():
        raise ValueError("An adiabatic boundary is not in the selected spaces")
    for surface in boundaries.values():
        if surface["boundary"] != "INTERNAL":
            if surface["boundary"] not in {"Adiabatic", "EXTERNAL", "EXTERNAL_EARTH"}:
                raise ValueError(f"Boundary {surface['id']} has unsupported outside condition {surface['boundary']}")
            continue
        other = boundaries.get(surface["counterpart"])
        if (other is None or other["boundary"] != "INTERNAL" or other["counterpart"] != surface["id"] or
                other["space"] == surface["space"] or set(other["keys"]) != set(surface["keys"]) or
                other["construction"] != surface["construction"] or
                not np.allclose(normal(other["vertices"]), -normal(surface["vertices"]), rtol=1e-5, atol=1e-6)):
            raise ValueError(f"Internal boundary {surface['id']} needs a matching reciprocal thermal surface")
        surface["reverseLayers"] = surface["id"] > other["id"]
    match_windows(boundaries, windows)
    if set(glazing) != {window["element"] for window in windows.values()}:
        raise ValueError("Window glazing assignments must match the windows in the selected spaces")
    return zones, boundaries, windows, scale, origin


def material_model(constructions):
    if not isinstance(constructions, dict) or not 1 <= len(constructions) <= 128:
        raise ValueError("Provide 1 to 128 named thermal constructions")
    materials, resistances, native, names = {}, {}, {}, {}
    for index, (key, layers) in enumerate(constructions.items(), 1):
        identifier(key)
        if not isinstance(layers, list) or not 1 <= len(layers) <= 10:
            raise ValueError("Each construction requires 1 to 10 layers")
        names[key] = f"Construction-{index}"
        values = []
        for layer_index, layer in enumerate(layers, 1):
            name = f"Material-{index}-{layer_index}"
            surface = {"roughness": "MediumRough", "thermal_absorptance": .9,
                       "solar_absorptance": .6, "visible_absorptance": .6}
            if isinstance(layer, dict) and layer.keys() == {"resistanceM2KPerW"}:
                resistances[name] = {**surface, "thermal_resistance": scalar(layer["resistanceM2KPerW"], .001, 20)}
            else:
                record(layer, ("thicknessM", "conductivityWPerMK", "densityKgPerM3", "specificHeatJPerKgK"))
                materials[name] = {**surface, "thickness": scalar(layer["thicknessM"], .001, 5),
                    "conductivity": scalar(layer["conductivityWPerMK"], .005, 400),
                    "density": scalar(layer["densityKgPerM3"], 1, 25000),
                    "specific_heat": scalar(layer["specificHeatJPerKgK"], 100, 5000)}
            values.append(name)
        fields = ["outside_layer", *(f"layer_{number}" for number in range(2, len(values) + 1))]
        native[names[key]] = dict(zip(fields, values))
        native[names[key] + "-Reverse"] = dict(zip(fields, reversed(values)))
    return {"Material": materials, "Material:NoMass": resistances, "Construction": native}, names


def design_days(rows):
    if not isinstance(rows, list) or not 1 <= len(rows) <= 12:
        raise ValueError("Provide 1 to 12 design days")
    result = {}
    fields = ("id", "month", "day", "kind", "maximumDryBulbC", "dailyRangeC", "wetBulbC",
              "windSpeedMps", "windDirectionDeg", "skyClearness")
    for row in rows:
        record(row, fields)
        name = identifier(row["id"]).upper()
        if name in result or row["kind"] not in ("WinterDesignDay", "SummerDesignDay"):
            raise ValueError("Provide unique winter or summer design day IDs")
        month, day = row["month"], row["day"]
        if type(month) is not int or type(day) is not int:
            raise ValueError("Design day dates use an integer month and day")
        date(2025, month, day)
        dry = scalar(row["maximumDryBulbC"], -65, 65)
        result[name] = {"month": month, "day_of_month": day, "day_type": row["kind"],
                        "maximum_dry_bulb_temperature": dry,
                        "daily_dry_bulb_temperature_range": scalar(row["dailyRangeC"], 0, 40),
                        "wetbulb_or_dewpoint_at_maximum_dry_bulb": scalar(row["wetBulbC"], -75, dry),
                        "wind_speed": scalar(row["windSpeedMps"], 0, 35),
                        "wind_direction": scalar(row["windDirectionDeg"], 0, 360),
                        "sky_clearness": scalar(row["skyClearness"], 0, 1.2)}
    return result


def add_zone(model, zone):
    name = zone["name"]
    schedule = model["Schedule:Constant"]
    for purpose in ("heating", "cooling"):
        schedule[f"{name}-{purpose}"] = {"schedule_type_limits_name": "Temperature", "hourly_value": zone[purpose]}
    model["Zone"][name] = {"volume": zone["volume"]}
    model["ThermostatSetpoint:DualSetpoint"][name] = {
        "heating_setpoint_temperature_schedule_name": f"{name}-heating",
        "cooling_setpoint_temperature_schedule_name": f"{name}-cooling"}
    model["ZoneControl:Thermostat"][name] = {"zone_or_zonelist_name": name,
        "control_type_schedule_name": "DualSetpoint", "control_1_object_type": "ThermostatSetpoint:DualSetpoint",
        "control_1_name": name}
    ideal = f"{name}-Ideal"
    model["ZoneHVAC:IdealLoadsAirSystem"][ideal] = {"zone_supply_air_node_name": f"{name}-Supply",
        "dehumidification_control_type": "None"}
    model["ZoneHVAC:EquipmentList"][name] = {"equipment": [{"zone_equipment_object_type": "ZoneHVAC:IdealLoadsAirSystem",
        "zone_equipment_name": ideal, "zone_equipment_cooling_sequence": 1, "zone_equipment_heating_or_no_load_sequence": 1}]}
    model["ZoneHVAC:EquipmentConnections"][name] = {"zone_name": name, "zone_conditioning_equipment_list_name": name,
        "zone_air_inlet_node_or_nodelist_name": f"{name}-Supply", "zone_air_node_name": f"{name}-Air",
        "zone_return_air_node_or_nodelist_name": f"{name}-Return"}


def window_glazing(spec):
    if not isinstance(spec, dict) or len(spec) > 64:
        raise ValueError("Provide at most 64 IFC window glazing assignments")
    result = {}
    for uid, glazing in spec.items():
        identifier(uid, IFC_GUID)
        record(glazing, ("uFactorWPerM2K", "solarHeatGainCoefficient"), ("visibleTransmittance",))
        native = {"u_factor": scalar(glazing["uFactorWPerM2K"], .1, 7),
                  "solar_heat_gain_coefficient": scalar(glazing["solarHeatGainCoefficient"], 0, 1)}
        if "visibleTransmittance" in glazing:
            native["visible_transmittance"] = scalar(glazing["visibleTransmittance"], 0, 1)
        result[uid] = native
    return result


def add_windows(model, windows, boundaries, glazing):
    model["WindowMaterial:SimpleGlazingSystem"] = {f"Glazing-{i}": data for i, data in enumerate(glazing.values(), 1)}
    names = dict(zip(glazing, model["WindowMaterial:SimpleGlazingSystem"]))
    model["Construction"].update({name: {"outside_layer": name} for name in names.values()})
    model["FenestrationSurface:Detailed"] = {}
    for window in windows.values():
        native = {"surface_type": "Window", "building_surface_name": boundaries[window["parent"]]["name"],
                  "construction_name": names[window["element"]], "number_of_vertices": len(window["vertices"])}
        for i, xyz in enumerate(window["vertices"], 1):
            native.update({f"vertex_{i}_{axis}_coordinate": float(value) for axis, value in zip("xyz", xyz)})
        model["FenestrationSurface:Detailed"][window["name"]] = native
    model["Output:Variable"].update({key: {"key_value": "*", "variable_name": variable,
                                         "reporting_frequency": "Hourly"} for key, variable in WINDOW_OUTPUTS.items()})


def operating_schedules(model, schedules):
    if not isinstance(schedules, dict) or not 1 <= len(schedules) <= 64:
        raise ValueError("Building operations need 1 to 64 named schedules")
    native = {}
    names = {}
    selectors = (("weekday", "Weekdays"), ("weekend", "Weekends Holiday CustomDay1 CustomDay2"),
                 ("winterDesignDay", "WinterDesignDay"), ("summerDesignDay", "SummerDesignDay"))
    for index, (name, spec) in enumerate(schedules.items(), 1):
        identifier(name)
        record(spec, ("weekday", "weekend"), ("winterDesignDay", "summerDesignDay"))
        fields = ["Through: 12/31"]
        for key, selector in selectors:
            fields.append("For: " + selector)
            rows = spec.get(key, spec["weekday"])
            if not isinstance(rows, list) or not 1 <= len(rows) <= 24:
                raise ValueError(f"Schedule {name} needs 1 to 24 hourly intervals for {key}")
            end = 0
            for row in rows:
                record(row, ("untilHour", "fraction"))
                hour = row["untilHour"]
                if type(hour) is not int or not end < hour <= 24:
                    raise ValueError(f"Schedule {name} hour boundaries must increase for {key}")
                end = hour
                fields.extend((f"Until: {hour:02d}:00", scalar(row["fraction"], 0, 1)))
            if end != 24:
                raise ValueError(f"Schedule {name} must cover all 24 hours for {key}")
        names[name] = f"Operating-Profile-{index}"
        native[names[name]] = {"schedule_type_limits_name": "OperatingFraction", "data": [{"field": field} for field in fields]}
    model["ScheduleTypeLimits"]["OperatingFraction"] = {"lower_limit_value": 0, "upper_limit_value": 1,
        "numeric_type": "Continuous", "unit_type": "Dimensionless"}
    model["Schedule:Compact"] = native
    return names


def add_operating_component(model, zone, component, native_schedule, spec):
    common = {"zone_or_zonelist_or_space_or_spacelist_name": zone}
    name = f"{zone}-Operating-{component}"
    if component == "people":
        activity = name + "-Activity"
        model["ScheduleTypeLimits"]["OperatingActivity"] = {"lower_limit_value": 70, "upper_limit_value": 1000,
            "numeric_type": "Continuous", "unit_type": "ActivityLevel"}
        model["Schedule:Constant"][activity] = {"schedule_type_limits_name": "OperatingActivity",
            "hourly_value": scalar(spec["activityWPerPerson"], 70, 1000)}
        kind = "People"
        fields = {**common, "number_of_people_schedule_name": native_schedule, "number_of_people_calculation_method": "People",
                  "number_of_people": scalar(spec["designCount"], .01, 10000), "activity_level_schedule_name": activity}
    elif component == "lighting":
        kind = "Lights"
        fields = {**common, "schedule_name": native_schedule, "design_level_calculation_method": "LightingLevel",
                  "lighting_level": scalar(spec["designW"], .01, 1e6), "fraction_radiant": .42, "fraction_visible": .18}
    elif component == "equipment":
        kind = "ElectricEquipment"
        fields = {**common, "schedule_name": native_schedule, "design_level_calculation_method": "EquipmentLevel",
                  "design_level": scalar(spec["designW"], .01, 1e6), "fraction_radiant": .3}
    elif component == "infiltration":
        kind = "ZoneInfiltration:DesignFlowRate"
        fields = {**common, "schedule_name": native_schedule, "design_flow_rate_calculation_method": "AirChanges/Hour",
                  "air_changes_per_hour": scalar(spec["airChangesPerHour"], .001, 30), "density_basis": "Standard"}
    else:
        kind = "DesignSpecification:OutdoorAir"
        fields = {"outdoor_air_method": "Flow/Zone", "outdoor_air_flow_per_zone": scalar(spec["standardFlowM3s"], .00001, 50),
                  "outdoor_air_schedule_name": native_schedule}
        model["ZoneHVAC:IdealLoadsAirSystem"][f"{zone}-Ideal"]["design_specification_outdoor_air_object_name"] = name
    model.setdefault(kind, {})[name] = fields


def add_operations(model, zones, config):
    record(config, ("schedules", "zones"))
    zone_profiles = config["zones"]
    if not isinstance(zone_profiles, dict) or not zone_profiles or not zone_profiles.keys() <= zones.keys():
        raise ValueError("Building operations must reference selected IFC spaces")
    schedule_names = operating_schedules(model, config["schedules"])
    fields = {"people": ("designCount", "activityWPerPerson"), "lighting": ("designW",), "equipment": ("designW",),
              "infiltration": ("airChangesPerHour",), "outdoorAir": ("standardFlowM3s",)}
    for uid, profile in zone_profiles.items():
        record(profile, (), tuple(fields))
        if not profile:
            raise ValueError(f"Building operations for {uid} need at least one component")
        for component, spec in profile.items():
            record(spec, ("schedule", *fields[component]))
            schedule = identifier(spec["schedule"])
            if schedule not in schedule_names:
                raise ValueError(f"Unknown operating schedule {schedule} for {uid}")
            add_operating_component(model, zones[uid]["name"], component, schedule_names[schedule], spec)
            for key, variable, *_ in OPERATING_OUTPUTS[component]:
                model["Output:Variable"][key] = {"key_value": "*", "variable_name": variable, "reporting_frequency": "Hourly"}


def translate(job, zones, boundaries, weather=None):
    site = job.get("site", {})
    location_keys = ("latitudeDeg", "longitudeDeg", "timeZoneHours", "elevationM")
    record(site, () if weather else location_keys, ("northAxisDeg",))
    model = {
        "Version": {"Version": {"version_identifier": "26.2"}},
        "Building": {"PanAI Building": {"north_axis": scalar(site.get("northAxisDeg", 0), -360, 360)}},
        "GlobalGeometryRules": {"Geometry": {"starting_vertex_position": "UpperLeftCorner",
            "vertex_entry_direction": "Counterclockwise", "coordinate_system": "Relative"}},
        "SimulationControl": {"Control": {"run_simulation_for_sizing_periods": "No" if weather else "Yes",
            "run_simulation_for_weather_file_run_periods": "Yes" if weather else "No"}},
        "Timestep": {"Timestep": {"number_of_timesteps_per_hour": 4}},
        "ScheduleTypeLimits": {"Temperature": {"lower_limit_value": -100, "upper_limit_value": 100,
            "numeric_type": "Continuous", "unit_type": "Temperature"},
            "ControlModes": {"lower_limit_value": 0, "upper_limit_value": 4, "numeric_type": "Discrete"}},
        "Schedule:Constant": {"DualSetpoint": {"schedule_type_limits_name": "ControlModes", "hourly_value": 4}},
        "Output:SQLite": {"SQLite": {"option_type": "Simple"}},
        "Output:Variable": {key: {"key_value": "*", "variable_name": value[0], "reporting_frequency": "Hourly"}
                            for key, value in OUTPUTS.items()},
    }
    if weather:
        year = weather["calendarYear"]
        model["RunPeriod"] = {"ANNUAL": {"begin_month": 1, "begin_day_of_month": 1, "begin_year": year,
            "end_month": 12, "end_day_of_month": 31, "end_year": year,
            "use_weather_file_holidays_and_special_days": "No", "use_weather_file_daylight_saving_period": "No",
            "treat_weather_as_actual": "No"}}
    else:
        model["Site:Location"] = {"PanAI Site": {"latitude": scalar(site["latitudeDeg"], -90, 90),
            "longitude": scalar(site["longitudeDeg"], -180, 180),
            "time_zone": scalar(site["timeZoneHours"], -12, 14), "elevation": scalar(site["elevationM"], -500, 9000)}}
        model["SizingPeriod:DesignDay"] = design_days(job["designDays"])
    if any(surface["boundary"] == "EXTERNAL_EARTH" for surface in boundaries.values()):
        ground = scalar(job.get("groundTemperatureC"), -20, 45)
        months = ("january", "february", "march", "april", "may", "june", "july", "august",
                  "september", "october", "november", "december")
        model["Site:GroundTemperature:BuildingSurface"] = {
            "Ground": {month + "_ground_temperature": ground for month in months}}
    materials, constructions = material_model(job["constructions"])
    model.update({key: value for key, value in materials.items() if value})
    for key in ("Zone", "ThermostatSetpoint:DualSetpoint", "ZoneControl:Thermostat", "ZoneHVAC:IdealLoadsAirSystem",
                "ZoneHVAC:EquipmentList", "ZoneHVAC:EquipmentConnections", "BuildingSurface:Detailed"):
        model[key] = {}
    for zone in zones.values():
        add_zone(model, zone)
    conditions = {"EXTERNAL": "Outdoors", "EXTERNAL_EARTH": "Ground", "INTERNAL": "Surface", "Adiabatic": "Adiabatic"}
    for surface in boundaries.values():
        construction = constructions.get(surface["construction"])
        if construction is None:
            raise ValueError(f"Boundary {surface['id']} uses an undefined construction")
        if surface["reverseLayers"]:
            construction += "-Reverse"
        vertices = surface["vertices"]
        vector = normal(vertices)
        upward = vector[2] / np.linalg.norm(vector)
        boundary = conditions[surface["boundary"]]
        surface_type = "Floor" if upward < -.5 else (
            ("Ceiling" if boundary in {"Surface", "Adiabatic"} else "Roof") if upward > .5 else "Wall")
        data = {"surface_type": surface_type, "construction_name": construction, "zone_name": zones[surface["space"]]["name"],
                "outside_boundary_condition": boundary, "sun_exposure": "SunExposed" if boundary == "Outdoors" else "NoSun",
                "wind_exposure": "WindExposed" if boundary == "Outdoors" else "NoWind",
                "vertices": [dict(zip(("vertex_x_coordinate", "vertex_y_coordinate", "vertex_z_coordinate"), map(float, vertex)))
                             for vertex in vertices]}
        if boundary == "Surface":
            data["outside_boundary_condition_object"] = boundaries[surface["counterpart"]]["name"]
        model["BuildingSurface:Detailed"][surface["name"]] = data
    used = {surface["construction_name"] for surface in model["BuildingSurface:Detailed"].values()}
    model["Construction"] = {name: layers for name, layers in model["Construction"].items() if name in used}
    return model


def execute_energyplus(weather_contents=None):
    executable = Path(os.environ["PANAI_ENERGYPLUS_EXECUTABLE"]).resolve(strict=True)
    version = subprocess.run([executable, "--version"], capture_output=True, text=True, check=True, timeout=10).stdout
    match = re.search(r"\b26\.2(?:\.\d+)?\b", version)
    if not match:
        raise ValueError("This model writer requires EnergyPlus 26.2")
    with TemporaryDirectory(prefix="epw-", dir=".") as work:
        if weather_contents is not None:
            weather_path = Path(work) / "input.epw"
            weather_path.write_bytes(weather_contents)
            mode = ["--weather", weather_path]
        else:
            mode = ["--design-day"]
        run = subprocess.run([executable, *mode, "--output-directory", ".", "building.epJSON"],
                             capture_output=True, text=True, timeout=180)
    error = Path("eplusout.err")
    log = error.read_text(errors="replace") if error.is_file() else ""
    if (run.returncode or not Path("eplusout.sql").is_file() or
            not re.search(r"EnergyPlus Completed Successfully--[^\r\n]*;\s*0 Severe Errors", log)):
        diagnostic = "\n".join(log.splitlines()[-22:]) if log else run.stderr[-2000:]
        raise ValueError(f"EnergyPlus failed ({run.returncode})\n{diagnostic}")
    return match.group()


def hourly_readings():
    query = """SELECT e.EnvironmentName, t.Year, t.Month, t.Day, t.Hour, d.Name, d.KeyValue, d.Units, r.Value
               FROM ReportData r JOIN ReportDataDictionary d USING (ReportDataDictionaryIndex)
               JOIN Time t USING (TimeIndex) JOIN EnvironmentPeriods e USING (EnvironmentPeriodIndex)
               WHERE d.ReportingFrequency = 'Hourly' AND COALESCE(t.WarmupFlag, 0) = 0
               ORDER BY e.EnvironmentPeriodIndex, t.TimeIndex"""
    database = sqlite3.connect("file:eplusout.sql?mode=ro", uri=True)
    try:
        for clock, rows in groupby(database.execute(query), key=lambda row: row[:5]):
            readings = {}
            for _, _, _, _, _, variable, key, unit, value in rows:
                address = (variable, key.upper(), unit)
                if address in readings:
                    raise ValueError("EnergyPlus produced duplicate hourly output")
                if not math.isfinite(value):
                    raise ValueError("EnergyPlus produced a nonfinite hourly output")
                readings[address] = value
            yield clock, readings
    finally:
        database.close()


def zone_hour(readings, zone_name):
    name = zone_name.upper()
    keys = (name, "ENVIRONMENT", name + "-IDEAL", name + "-IDEAL")
    values = [readings.get((variable, key, unit)) for (variable, unit), key in zip(OUTPUTS.values(), keys)]
    if any(value is None for value in values):
        raise ValueError(f"EnergyPlus hourly zone loads are incomplete for {name}")
    if min(values[-2:]) < 0:
        raise ValueError("EnergyPlus reported negative ideal-load energy")
    return values


def load_totals(heating, cooling):
    return {"heatingKWhThermal": math.fsum(heating) / 3600000, "coolingKWhThermal": math.fsum(cooling) / 3600000,
            "peakHourlyHeatingW": max(heating) / 3600, "peakHourlyCoolingW": max(cooling) / 3600}


def read_loads(zones, day_names):
    by_day = {}
    for (environment, _, _, _, hour), readings in hourly_readings():
        key = (environment.upper(), hour)
        if key in by_day:
            raise ValueError(f"EnergyPlus repeated design day hour {key}")
        by_day[key] = readings
    if by_day.keys() != {(day, hour) for day in day_names for hour in range(1, 25)}:
        raise ValueError("EnergyPlus did not return the requested 24 hours for each design day")
    summary = []
    with Path("building-hourly-loads.csv").open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("designDay", "endingHourLocal", "spaceGlobalId", *OUTPUTS))
        for day_name in day_names:
            for uid, zone in zones.items():
                totals = [[], []]
                for hour in range(1, 25):
                    values = zone_hour(by_day[(day_name, hour)], zone["name"])
                    writer.writerow((day_name, hour, uid, *values))
                    totals[0].append(values[-2])
                    totals[1].append(values[-1])
                summary.append({"designDay": day_name, "spaceGlobalId": uid, **load_totals(*totals)})
    return summary


def annual_totals(monthly):
    months = [{"month": month, "hours": len(heat), **load_totals(heat, cool)}
              for month, (heat, cool) in sorted(monthly.items())]
    return {"heatingKWhThermal": math.fsum(row["heatingKWhThermal"] for row in months),
            "coolingKWhThermal": math.fsum(row["coolingKWhThermal"] for row in months),
            "peakHourlyHeatingW": max(row["peakHourlyHeatingW"] for row in months),
            "peakHourlyCoolingW": max(row["peakHourlyCoolingW"] for row in months),
            "months": months}


def read_annual_loads(zones, weather):
    year, hours = weather["calendarYear"], weather["hours"]
    local = datetime(year, 1, 1)
    monthly = {uid: defaultdict(lambda: ([], [])) for uid in zones}
    building_months = defaultdict(lambda: ([], []))
    count = 0
    with Path("building-hourly-loads.csv").open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("intervalEndLocalStandardTime", "utcOffsetMinutes", "spaceGlobalId", *OUTPUTS))
        for (environment, label_year, month, day, hour), readings in hourly_readings():
            if (environment.upper() != "ANNUAL" or label_year != year or count >= hours or
                    (month, day, hour) != (local.month, local.day, local.hour + 1)):
                raise ValueError(f"EnergyPlus annual clock did not match expected hour starting {local.isoformat()}")
            end = (local + timedelta(hours=1)).isoformat(timespec="seconds")
            heating, cooling = [], []
            for uid, zone in zones.items():
                values = zone_hour(readings, zone["name"])
                writer.writerow((end, weather["utcOffsetMinutes"], uid, *values))
                heat, cool = monthly[uid][month]
                heat.append(values[-2])
                cool.append(values[-1])
                heating.append(values[-2])
                cooling.append(values[-1])
            total_heat, total_cool = building_months[month]
            total_heat.append(math.fsum(heating))
            total_cool.append(math.fsum(cooling))
            local += timedelta(hours=1)
            count += 1
    if count != hours:
        raise ValueError(f"EnergyPlus returned {count} hours; expected {hours}")
    loads = [{"calendarYear": year, "spaceGlobalId": uid, **annual_totals(monthly[uid])} for uid in zones]
    return loads, annual_totals(building_months)


def report_clock(weather):
    return ("intervalEndLocalStandardTime", "utcOffsetMinutes") if weather else ("designDay", "endingHourLocal")


def output_hour(clock, weather):
    environment, year, month, day, hour = clock
    if weather:
        end = datetime(year, month, day) + timedelta(hours=hour)
        return end.isoformat(timespec="seconds"), weather["utcOffsetMinutes"]
    return environment.upper(), hour


def read_window_loads(windows, weather, expected_hours):
    identity = ("spaceGlobalId", "windowGlobalId", "boundaryGlobalId")
    totals = defaultdict(lambda: [0., 0., 0.])
    count = 0
    with Path("building-hourly-windows.csv").open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow((*report_clock(weather), *identity, *WINDOW_OUTPUTS))
        for clock, readings in hourly_readings():
            time_fields = output_hour(clock, weather)
            for window in windows.values():
                values = [readings.get((variable, window["name"], "J")) for variable in WINDOW_OUTPUTS.values()]
                if any(value is None for value in values):
                    raise ValueError(f"EnergyPlus hourly window loads are incomplete for {window['id']}")
                writer.writerow((*time_fields, window["space"], window["element"], window["id"], *values))
                total = totals[(clock[0].upper(), window["id"])]
                for i, value in enumerate(values):
                    total[i] += value
            count += 1
    if count != expected_hours:
        raise ValueError("Window hourly data do not match the building load clock")
    result = []
    for (environment, boundary), (solar, gain, loss) in totals.items():
        window = windows[boundary]
        period = {"calendarYear": weather["calendarYear"]} if weather else {"designDay": environment}
        result.append({**period, **dict(zip(identity, (window["space"], window["element"], boundary))),
                       "transmittedSolarKWh": solar / 3600000, "windowHeatGainKWh": gain / 3600000,
                       "windowHeatLossKWh": loss / 3600000})
    return result


def read_operations(zones, profiles, weather, expected_hours):
    columns = [(component, *details) for component, outputs in OPERATING_OUTPUTS.items() for details in outputs]
    totals = defaultdict(lambda: [0.] * len(columns))
    hours = 0
    with Path("building-hourly-operations.csv").open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow((*report_clock(weather), "spaceGlobalId", *(column[1] for column in columns)))
        for clock, readings in hourly_readings():
            time_fields = output_hour(clock, weather)
            for uid, profile in profiles.items():
                zone = zones[uid]["name"]
                total = totals[(clock[0].upper(), uid)]
                values = []
                for index, (component, _, variable, unit, _, divisor) in enumerate(columns):
                    if component not in profile:
                        value = 0.
                    else:
                        key = f"{zone}-IDEAL" if component == "outdoorAir" else zone
                        value = readings.get((variable, key, unit))
                        if value is None or value < 0:
                            raise ValueError(f"EnergyPlus hourly operation output is missing or invalid for {zone}: {variable}")
                    values.append(value)
                    total[index] += value / divisor
                writer.writerow((*time_fields, uid, *values))
            hours += 1
    if hours != expected_hours:
        raise ValueError("Building operation outputs do not match the building load clock")
    result = []
    for (environment, uid), values in totals.items():
        period = {"calendarYear": weather["calendarYear"]} if weather else {"designDay": environment}
        result.append({**period, "spaceGlobalId": uid, **{column[4]: value for column, value in zip(columns, values)}})
    return result


def heat_pump_input_hours(zones, profiles, weather):
    for clock, readings in hourly_readings():
        values = []
        for uid, zone in zones.items():
            _, temperature, heating_j, cooling_j = zone_hour(readings, zone["name"])
            electricity = []
            for component in ("lighting", "equipment"):
                if component in profiles.get(uid, {}):
                    _, variable, unit, _, _ = OPERATING_OUTPUTS[component][0]
                    value = readings.get((variable, zone["name"], unit))
                    if value is None or value < 0:
                        raise ValueError(f"EnergyPlus did not report {component} electricity for {uid}")
                    electricity.append(value)
            values.append((uid, temperature, heating_j / 3600, cooling_j / 3600, math.fsum(electricity) / 3600))
        yield clock[0].upper(), output_hour(clock, weather), values


def write_json(path, value):
    with Path(path).open("x", encoding="utf-8") as stream:
        json.dump(value, stream, indent=2, allow_nan=False)


def run_job(backend, device, request):
    import ifcopenshell

    job = json.loads(request.read_bytes(), object_pairs_hook=unique_object)
    record(job, ("schemaVersion", "buildingId", "modelId", "zones", "constructions", "elementConstructions"),
           ("site", "designDays", "weatherRun", "groundTemperatureC", "adiabaticBoundaryIds", "windowGlazing", "operations", "heatPumps",
            "modelSha256"))
    if type(job["schemaVersion"]) is not int or job["schemaVersion"] != 1:
        raise ValueError("Expected building thermal schema version 1")
    building_id, model_id = identifier(job["buildingId"]), identifier(job["modelId"])
    if ("designDays" in job) == ("weatherRun" in job):
        raise ValueError("Choose exactly one of designDays and weatherRun")
    weather_contents, weather = registered_weather(job["weatherRun"]) if "weatherRun" in job else (None, None)
    contents, digest = registered_file(model_id, ".ifc", "IFC model", MAX_IFC_BYTES)
    if job.get("modelSha256", digest) != digest:
        raise ValueError("Registered IFC model checksum does not match the world binding")
    source = ifcopenshell.file.from_string(contents.decode("utf-8-sig"))
    glazing = window_glazing(job.get("windowGlazing", {}))
    zones, surfaces, windows, scale, origin = extract_zones(source, job["zones"], job["elementConstructions"],
                                                           job.get("adiabaticBoundaryIds", []), glazing)
    native = translate(job, zones, surfaces, weather)
    if windows:
        add_windows(native, windows, surfaces, glazing)
    if "operations" in job:
        add_operations(native, zones, job["operations"])
    pumps = None
    if "heatPumps" in job:
        replay = heat_pump_replay()
        pumps = replay["heat_pump_config"](job["heatPumps"], zones, weather, native.get("SizingPeriod:DesignDay", {}))
    write_json("building.epJSON", native)
    mapping = {"sourceSha256": digest, "ifcSchema": source.schema,
        "metresPerIfcUnit": scale, "modelOriginM": origin.tolist(),
        "zones": [{"spaceGlobalId": uid, "zoneName": zone["name"], "volumeM3": zone["volume"]} for uid, zone in zones.items()],
        "surfaces": [{"boundaryGlobalId": rel, "spaceGlobalId": data["space"], "elementGlobalId": data["element"],
                      "surfaceName": data["name"], "areaM2": float(np.linalg.norm(normal(data["vertices"]))),
                      "counterpartGlobalId": data["counterpart"],
                      **({"windowAreaM2": data["windowArea"], "opaqueAreaM2":
                          float(np.linalg.norm(normal(data["vertices"]))) - data["windowArea"]} if "windowArea" in data else {})}
                     for rel, data in surfaces.items()]}
    if windows:
        mapping["windows"] = [{"boundaryGlobalId": uid, "spaceGlobalId": item["space"], "windowGlobalId": item["element"],
            "parentBoundaryGlobalId": item["parent"], "surfaceName": item["name"],
            "areaM2": float(np.linalg.norm(normal(item["vertices"])))} for uid, item in windows.items()]
    write_json("building-ifc-mapping.json", mapping)
    energyplus = execute_energyplus(weather_contents)
    if weather:
        loads, building_totals = read_annual_loads(zones, weather)
        period = {"loadType": "annual-epw-ideal-thermal", "weather": weather,
                  "hourlyRowCount": weather["hours"] * len(zones), "buildingTotals": building_totals}
    else:
        day_names = native["SizingPeriod:DesignDay"]
        loads = read_loads(zones, day_names)
        period = {"loadType": "design-day-ideal-thermal", "hourlyRowCount": len(day_names) * len(zones) * 24}
    summary = {"buildingId": building_id, "modelId": model_id, "ifcSha256": digest, "energyPlusVersion": energyplus,
               "surfaceCount": len(surfaces), "zoneCount": len(zones), **period}
    files = [request.name, "building.epJSON", "building-ifc-mapping.json", "building-loads.json",
             "building-hourly-loads.csv", "eplusout.err", "eplusout.sql"]
    hours = period["hourlyRowCount"] // len(zones)
    if windows:
        summary.update(windowCount=len(windows), windowHourRowCount=hours * len(windows),
                       windowLoads=read_window_loads(windows, weather, hours))
        files.append("building-hourly-windows.csv")
    if "operations" in job:
        profiles = job["operations"]["zones"]
        summary.update(operationHourRowCount=hours * len(profiles), zoneOperations=read_operations(zones, profiles, weather, hours))
        files.append("building-hourly-operations.csv")
    if pumps is not None:
        profiles = job.get("operations", {}).get("zones", {})
        summary["heatPumpPerformance"], artifacts = replay["write_heat_pump_results"](
            *pumps, building_id, weather, heat_pump_input_hours(zones, profiles, weather), hours, report_clock(weather))
        files.extend(artifacts)
    write_json("building-loads.json", {"schema": "panai.building-loads.v1", **summary, "loads": loads})
    return {**summary, "loads": loads, "files": files}
