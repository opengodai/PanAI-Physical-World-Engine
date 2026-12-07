"""Content-addressed project worlds with object IDs and typed observations."""
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import tempfile
from physical_ai_species_catalog import resolve_species


ORBITAL_ASSET_KINDS = {"satellite", "spacecraft"}


class WorldConflict(ValueError):
    pass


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


def validate_world(body):
    checked(body, ("schemaVersion", "referenceFrame", "assets", "observations"),
            ("relationships", "modelBindings", "physicalState"))
    if type(body["schemaVersion"]) is not int or body["schemaVersion"] != 1:
        raise ValueError("Expected world schemaVersion 1")
    frame = checked(body["referenceFrame"], ("type",), ("origin",))
    frame_type = frame["type"]
    if frame_type == "local-cartesian":
        text(frame.get("origin"), 128)
        bounds = [(-1e7, 1e7)] * 3
    elif frame_type == "wgs84" and "origin" not in frame:
        bounds = [(-180, 180), (-90, 90), (-12000, 100000)]
    else:
        raise ValueError("Expected local-cartesian with an origin, or wgs84")
    assets = indexed(body["assets"], 1024)
    for asset in assets.values():
        checked(asset, ("id", "kind", "label"), ("position", "speciesId"))
        identifier(asset["kind"])
        text(asset["label"], 200)
        if "speciesId" in asset and resolve_species(asset["speciesId"])["id"] != asset["speciesId"]:
            raise ValueError("World assets use canonical species IDs")
        if "position" in asset:
            position = asset["position"]
            if not isinstance(position, list) or len(position) != 3:
                raise ValueError("Asset position must have three coordinates")
            asset_bounds = bounds
            if frame_type == "wgs84" and asset["kind"] in ORBITAL_ASSET_KINDS:
                asset_bounds = (*bounds[:2], (-12000, 1e9))
            for value, (low, high) in zip(position, asset_bounds):
                number(value, low, high)
    validate_model_graph(body, assets)
    if "physicalState" in body:
        validate_physical_state(body["physicalState"], assets)
    for observation in indexed(body["observations"], 4096).values():
        checked(observation, ("id", "assetId", "quantity", "unit", "value", "observedAt", "provenance"))
        if identifier(observation["assetId"]) not in assets:
            raise ValueError("Observation references an unknown asset")
        identifier(observation["quantity"])
        text(observation["unit"], 40)
        number(observation["value"], -1e30, 1e30)
        time = observation["observedAt"]
        if not isinstance(time, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?Z", time):
            raise ValueError("Observation time must be ISO 8601 UTC")
        datetime.fromisoformat(time)
        provenance = checked(observation["provenance"], ("kind", "source"))
        if provenance["kind"] not in ("measured", "synthetic"):
            raise ValueError("Observation provenance must be measured or synthetic")
        text(provenance["source"], 240)
    return body


# The first native world-state contract is intentionally restricted to
# explicitly declared SI scalar quantities, not arbitrary solver internals.
STATE_QUANTITIES = {
    "temperature": ("K", 0., 1e6),
    "energy": ("J", -1e30, 1e30),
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


def validate_model_graph(world, assets):
    relationships = set()
    for relation in indexed(world.get("relationships", []), 4096).values():
        checked(relation, ("id", "kind", "sourceAssetId", "targetAssetId"), ("sourcePort", "targetPort"))
        source, target = (identifier(relation[key]) for key in ("sourceAssetId", "targetAssetId"))
        kind = identifier(relation["kind"])
        if source not in assets or target not in assets:
            raise ValueError("World relationship endpoints must reference existing assets")
        ports = tuple(identifier(relation[key]) if key in relation else None for key in ("sourcePort", "targetPort"))
        if (ports[0] is None) != (ports[1] is None):
            raise ValueError("Assign both endpoint ports or omit both")
        signature = (kind, source, target, *ports)
        if signature in relationships:
            raise ValueError("Duplicate world relationship")
        relationships.add(signature)
    model_revisions, entities = {}, set()
    for binding in indexed(world.get("modelBindings", []), 4096).values():
        checked(binding, ("id", "kind", "assetId", "modelId", "entityId", "sourceSha256"))
        asset = identifier(binding["assetId"])
        kind, model = identifier(binding["kind"]), identifier(binding["modelId"])
        entity = text(binding["entityId"], 512)
        digest = revision_id(binding["sourceSha256"])
        if asset not in assets:
            raise ValueError("Model binding references an unknown world asset")
        if kind == "ifc-space" and not re.fullmatch(r"[0-3][A-Za-z0-9_$]{21}", entity):
            raise ValueError("IFC space binding requires an IFC GlobalId")
        if model_revisions.setdefault(model, digest) != digest:
            raise ValueError("A world revision must bind a model ID to one version")
        key = (asset, kind, model, entity)
        if key in entities:
            raise ValueError("Duplicate world model entity binding")
        entities.add(key)


def revision_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise ValueError("Invalid world revision")
    return value


class WorldStore:
    def __init__(self, project):
        self.project = project.resolve(strict=True)
        if not (self.project / "project.json").is_file():
            raise FileNotFoundError("Project not found")
        self.directory = self.project / "world"
        self.revisions = self.directory / "revisions"
        self.current = self.directory / "current"
        if any(path.is_symlink() for path in (self.directory, self.revisions, self.current)):
            raise ValueError("World storage must stay in the project directory")

    def read(self, revision=None):
        if revision is None:
            if not self.current.is_file():
                return {"revision": None, "world": None}
            revision = self.current.read_text(encoding="ascii").strip()
        path = self.revisions / (revision_id(revision) + ".json")
        if path.is_symlink():
            raise ValueError("Invalid world revision location")
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != revision:
            raise ValueError("World revision failed checksum verification")
        return {"revision": revision, "world": json.loads(raw)}

    def update(self, body):
        checked(body, ("baseRevision", "world"))
        base = body["baseRevision"]
        if base is not None:
            revision_id(base)
        world = validate_world(body["world"])
        raw = json.dumps(world, sort_keys=True, ensure_ascii=False, allow_nan=False,
                         separators=(",", ":")).encode("utf-8")
        revision = hashlib.sha256(raw).hexdigest()
        current = self.read()["revision"]
        if current == revision:
            return {"revision": revision, "world": world}
        if current != base:
            raise WorldConflict("World revision has changed; reload before saving")
        self.revisions.mkdir(parents=True, exist_ok=True)
        snapshot = self.revisions / f"{revision}.json"
        if snapshot.exists() or snapshot.is_symlink():
            self.read(revision)
        else:
            self.replace(snapshot, raw)
        self.replace(self.current, (revision + "\n").encode("ascii"))
        return {"revision": revision, "world": world}

    @staticmethod
    def replace(path, data):
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temp = Path(stream.name)
            try:
                stream.write(data)
                stream.close()
                temp.replace(path)
            finally:
                temp.unlink(missing_ok=True)


def bind_asset(node, definition, world, payload):
    asset_id = identifier(node["assetId"])
    asset = next((asset for asset in world["assets"] if asset["id"] == asset_id), None)
    if not asset or asset["kind"] not in definition["kinds"]:
        raise ValueError("Asset is absent from the world revision or incompatible with the backend")
    if not isinstance(payload, dict) or payload.get(definition["idField"]) != asset_id:
        raise ValueError(f"Job input {definition['idField']} must match assetId")
    field = definition.get("speciesField")
    if field and "speciesId" in asset and resolve_species(payload.get(field))["id"] != asset["speciesId"]:
        raise ValueError("Job species does not match the world asset")
    rules = definition.get("observations", {})
    bindings = node.get("observationsFrom", {})
    if not isinstance(bindings, dict) or not bindings.keys() <= rules.keys():
        raise ValueError("Unsupported observation binding")
    selected = []
    for parameter, value in bindings.items():
        key = identifier(value)
        observation = next((item for item in world["observations"] if item["id"] == key), None)
        if not observation or observation["assetId"] != asset_id or any(
                observation[name] != expected for name, expected in rules[parameter].items()):
            raise ValueError(f"Observation {key} does not match the asset, quantity and unit")
        clock = definition.get("initialTimeField")
        if clock:
            if clock in payload and payload[clock] != observation["observedAt"]:
                raise ValueError("Observation time must match the job's initial time")
            payload[clock] = observation["observedAt"]
        payload[parameter] = observation["value"]
        selected.append({"parameter": parameter, **observation})
    return {"id": asset_id, "kind": asset["kind"], "observations": selected}
