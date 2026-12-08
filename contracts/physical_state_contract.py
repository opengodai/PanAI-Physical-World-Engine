"""Shared content-addressed SI physical state contract for native solver adapters."""
import re
from datetime import datetime

def checked(value, required, optional=()):
    if not isinstance(value, dict) or not set(required) <= value.keys() <= set(required) | set(optional):
        raise ValueError(f"Invalid world fields; expected {', '.join(required)}")
    return value


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
        raise ValueError("Invalid world identifier")
    return value


def text(value, length):
    if not isinstance(value, str) or not value.strip() or len(value) > length or "\x00" in value:
        raise ValueError("Invalid world text value")
    return value


def number(value, low, high):
    if type(value) not in (int, float) or not low <= value <= high:
        raise ValueError("World value must be finite and within its coordinate or quantity bounds")


def indexed(values, limit):
    if not isinstance(values, list) or len(values) > limit:
        raise ValueError(f"Expected a list of at most {limit} world records")
    result = {}
    for item in values:
        key = identifier(item.get("id") if isinstance(item, dict) else None)
        if key in result:
            raise ValueError(f"Duplicate world ID: {key}")
        result[key] = item
    return result


# The first native world-state contract is intentionally restricted to
# explicitly declared SI scalar quantities, not arbitrary solver internals.
STATE_QUANTITIES = {
    "temperature": ("K", 0., 1e6),
    "energy": ("J", -1e30, 1e30),
    "thermal-energy": ("J", 0., 1e30),
    "power": ("W", -1e30, 1e30),
    "mass": ("kg", 0., 1e30),
    "volume": ("m3", 0., 1e30),
    "pressure": ("Pa", 0., 1e30),
}


def validate_physical_state(snapshot, assets):
    checked(snapshot, ("schemaVersion", "clock", "materials", "geometry", "objects"))
    if type(snapshot["schemaVersion"]) is not int or snapshot["schemaVersion"] != 1:
        raise ValueError("Expected physical state schemaVersion 1")
    clock = checked(snapshot["clock"], ("originUtc", "elapsedSeconds"))
    origin = clock["originUtc"]
    if not isinstance(origin, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?Z", origin):
        raise ValueError("Physical state clock requires a UTC origin")
    datetime.fromisoformat(origin)
    number(clock["elapsedSeconds"], 0., 1e12)
    materials = indexed(snapshot["materials"], 1024)
    for material in materials.values():
        checked(material, ("id", "label"), ("densityKgM3", "specificHeatJkgK", "thermalConductivityWmK"))
        text(material["label"], 200)
        for key in ("densityKgM3", "specificHeatJkgK", "thermalConductivityWmK"):
            if key in material:
                number(material[key], 1e-12, 1e12)
    geometries = indexed(snapshot["geometry"], 4096)
    for geometry in geometries.values():
        checked(geometry, ("id", "kind"), ("dimensionsM", "contentSha256"))
        if geometry["kind"] == "box":
            dimensions = geometry.get("dimensionsM")
            if "contentSha256" in geometry or not isinstance(dimensions, list) or len(dimensions) != 3:
                raise ValueError("Box geometry requires three SI dimensions")
            for dimension in dimensions:
                number(dimension, 1e-12, 1e7)
        elif geometry["kind"] == "mesh-reference":
            if "dimensionsM" in geometry or not isinstance(geometry.get("contentSha256"), str) or not re.fullmatch(r"[0-9a-f]{64}", geometry["contentSha256"]):
                raise ValueError("Mesh reference requires a content SHA256")
        else:
            raise ValueError("Unsupported physical-state geometry kind")
    for obj in indexed(snapshot["objects"], 1024).values():
        checked(obj, ("id", "state"), ("materialId", "geometryId"))
        if obj["id"] not in assets:
            raise ValueError("Physical state references an unknown world asset")
        for key, records in (("materialId", materials), ("geometryId", geometries)):
            if key in obj and identifier(obj[key]) not in records:
                raise ValueError(f"Physical state references an unknown {key}")
        state = obj["state"]
        if not isinstance(state, list) or len(state) > len(STATE_QUANTITIES):
            raise ValueError("Invalid physical state quantity list")
        seen = set()
        for field in state:
            checked(field, ("quantity", "unit", "value"))
            quantity = identifier(field["quantity"])
            if quantity not in STATE_QUANTITIES or quantity in seen:
                raise ValueError("Unknown or duplicate physical state quantity")
            unit, minimum, maximum = STATE_QUANTITIES[quantity]
            if field["unit"] != unit:
                raise ValueError(f"Physical state requires {unit} for {quantity}")
            number(field["value"], minimum, maximum)
            seen.add(quantity)
