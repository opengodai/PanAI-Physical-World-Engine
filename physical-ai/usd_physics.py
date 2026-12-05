"""Read a self-contained OpenUSD physics scene without flattening its semantics."""

import json
import math
import os
from pathlib import Path
import re
import runpy


def attribute_value(value):
    if isinstance(value, (str, bool, int)) or value is None:
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if hasattr(value, "GetImaginary") and hasattr(value, "GetReal"):
        return [*[float(v) for v in value.GetImaginary()], float(value.GetReal())]
    if hasattr(value, "__len__") and len(value) <= 64:
        return [attribute_value(item) for item in value]
    raise ValueError("Unsupported authored USD physics attribute")


def describe(source):
    from pxr import Sdf, Usd, UsdGeom, UsdPhysics

    layer = Sdf.Layer.FindOrOpen(str(source.resolve()))
    if not layer or layer.GetExternalReferences():
        raise ValueError("Choose a self-contained USD layer")
    stage = Usd.Stage.Open(layer, Usd.Stage.LoadNone)
    meters, kilograms = UsdGeom.GetStageMetersPerUnit(stage), UsdPhysics.GetStageKilogramsPerUnit(stage)
    if not all(math.isfinite(value) and value > 0 for value in (meters, kilograms)):
        raise ValueError("Invalid USD stage length or mass units")
    transforms = UsdGeom.XformCache()
    bodies, colliders, materials, joints, cameras, scenes, articulations = [], [], [], [], [], [], []
    for index, prim in enumerate(stage.Traverse()):
        if index >= 4096:
            raise ValueError("USD physics stage exceeds the prim budget")
        path = str(prim.GetPath())
        schemas = set(prim.GetAppliedSchemas())
        if not (prim.IsA(UsdPhysics.Joint) or prim.IsA(UsdPhysics.Scene) or prim.IsA(UsdGeom.Camera)
                or any(name.startswith("Physics") for name in schemas)):
            continue
        authored = {attr.GetName(): attribute_value(attr.Get()) for attr in prim.GetAuthoredAttributes()
                    if attr.GetName().startswith(("physics:", "physx", "drive:", "limit:"))}
        relations = {rel.GetName(): [str(target) for target in rel.GetTargets()] for rel in prim.GetRelationships()
                     if rel.HasAuthoredTargets() and rel.GetName().startswith(("physics:", "material:binding"))}
        entry = {"path": path, "usdType": prim.GetTypeName(), "schemas": sorted(schemas),
                 "authored": authored, "relationships": relations}
        if prim.IsA(UsdGeom.Xformable):
            matrix = transforms.GetLocalToWorldTransform(prim)
            entry["transform"] = [[float(matrix[row][col]) for col in range(4)] for row in range(4)]
        if prim.HasAPI(UsdPhysics.RigidBodyAPI):
            bodies.append(entry)
        if prim.HasAPI(UsdPhysics.CollisionAPI):
            owner = prim
            while owner and not owner.HasAPI(UsdPhysics.RigidBodyAPI):
                owner = owner.GetParent()
            shape = {**entry, "bodyPath": str(owner.GetPath()) if owner else None}
            if prim.IsA(UsdGeom.Cube):
                shape["cubeSize"] = UsdGeom.Cube(prim).GetSizeAttr().Get()
            colliders.append(shape)
        if prim.HasAPI(UsdPhysics.ArticulationRootAPI):
            articulations.append(path)
        if prim.HasAPI(UsdPhysics.MaterialAPI):
            materials.append(entry)
        if prim.IsA(UsdPhysics.Joint):
            joints.append(entry)
        if prim.IsA(UsdPhysics.Scene):
            scene = UsdPhysics.Scene(prim)
            scenes.append({**entry, "gravityDirection": attribute_value(scene.GetGravityDirectionAttr().Get()),
                           "gravityMagnitude": attribute_value(scene.GetGravityMagnitudeAttr().Get())})
        if prim.IsA(UsdGeom.Camera):
            camera = UsdGeom.Camera(prim)
            cameras.append({**entry, "focalLength": camera.GetFocalLengthAttr().Get(),
                            "horizontalAperture": camera.GetHorizontalApertureAttr().Get(),
                            "verticalAperture": camera.GetVerticalApertureAttr().Get(),
                            "clippingRange": attribute_value(camera.GetClippingRangeAttr().Get())})
    return {"openUsdVersion": ".".join(map(str, Usd.GetVersion())), "metersPerUnit": meters, "kilogramsPerUnit": kilograms,
            "upAxis": str(UsdGeom.GetStageUpAxis(stage)), "bodies": bodies, "colliders": colliders, "joints": joints,
            "materials": materials, "cameras": cameras, "physicsScenes": scenes, "articulationRoots": articulations}


def run_job(_backend, _device, request):
    root = Path(__file__).parent
    world = runpy.run_path(str(root / "physical_ai_world.py"))
    snapshot = runpy.run_path(str(root / "physical_ai_lidar_map.py"))["snapshot"]
    case = json.loads(request.read_bytes(), object_pairs_hook=world["unique_object"])
    world["record"](case, ("schemaVersion", "assetId", "modelId", "frameId", "sourceFile", "sourceSha256"))
    filename, sha = case["sourceFile"], case["sourceSha256"]
    if (type(case["schemaVersion"]) is not int or case["schemaVersion"] != 1
            or not isinstance(filename, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}\.(usda|usdc)", filename)
            or not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{64}", sha)):
        raise ValueError("Expected a versioned USD physics input and file digest")
    for key in ("assetId", "modelId", "frameId"):
        if not isinstance(case[key], str) or not 1 <= len(case[key].strip()) <= 128:
            raise ValueError(f"Invalid USD physics {key}")
    source = Path("usd-physics-source" + Path(filename).suffix)
    project = Path(os.environ["PANAI_PHYSICAL_AI_PROJECT_ROOT"])
    snapshot(project / "usd-inputs", filename, source, sha, 32 * 1024 * 1024)
    info = {"schema": "panai.usd-physics-scene.v1", "assetId": case["assetId"], "modelId": case["modelId"],
            "frameId": case["frameId"], "sourceSha256": sha, **describe(source)}
    output = Path("usd-physics-scene.json")
    output.write_text(json.dumps(info, allow_nan=False, separators=(",", ":")) + "\n", encoding="utf-8")
    return {"schema": info["schema"], "bodyCount": len(info["bodies"]), "jointCount": len(info["joints"]),
            "files": [request.name, source.name, output.name]}


def rigid_box_scene(source, bindings, dt_seconds, steps, *, ground=True):
    """Convert a bounded, self-contained USD box scene to a native rigid batch.

    A uniform Coulomb coefficient is required by the Chrono/Drake batch contract.
    Reject unrepresentable physics attributes rather than silently dropping them.
    """
    from hashlib import sha256

    model = describe(source)
    if model["upAxis"] not in ("Y", "Z") or len(model["physicsScenes"]) != 1:
        raise ValueError("Expected one Y-up or Z-up physics scene")
    meters, kilograms = model["metersPerUnit"], model["kilogramsPerUnit"]
    physics_scene = model["physicsScenes"][0]
    up = model["upAxis"]
    expected_gravity = [0, -1, 0] if up == "Y" else [0, 0, -1]
    gravity = physics_scene["gravityMagnitude"]
    if (gravity is None or gravity < 0 or physics_scene["gravityDirection"] != expected_gravity
            or set(physics_scene["authored"]) - {"physics:gravityDirection", "physics:gravityMagnitude"}):
        raise ValueError("Expected gravity along the negative stage up axis")

    bodies = model["bodies"]
    colliders = {entry["path"]: entry for entry in model["colliders"]}
    paths = {entry["path"] for entry in bodies}
    if (not paths or not isinstance(bindings, dict) or set(bindings) != paths or set(colliders) != paths
            or any(not isinstance(value, str) for value in bindings.values())
            or len(set(bindings.values())) != len(bindings)):
        raise ValueError("Every source body must have a unique asset binding and same-prim collider")
    materials = {entry["path"]: entry for entry in model["materials"]}
    coefficient = None
    result = []
    for body in bodies:
        path, authored = body["path"], body["authored"]
        shape = colliders[path]
        if (shape.get("cubeSize", 0) <= 0 or shape["bodyPath"] != path
                or authored.get("physics:kinematicEnabled", False)
                or not authored.get("physics:rigidBodyEnabled", True)
                or not authored.get("physics:collisionEnabled", True)
                or set(authored) - {"physics:mass", "physics:density", "physics:rigidBodyEnabled",
                                    "physics:kinematicEnabled", "physics:collisionEnabled"}):
            raise ValueError(f"Unsupported rigid body attributes at {path}")
        relationships = body["relationships"]
        if set(relationships) != {"material:binding:physics"} or len(relationships["material:binding:physics"]) != 1:
            raise ValueError(f"Explicit physics material binding required at {path}")
        material = materials.get(relationships["material:binding:physics"][0])
        if material is None:
            raise ValueError("Physics material binding has no material descriptor")
        properties = material["authored"]
        coeff = properties.get("physics:dynamicFriction")
        if (coeff is None or not 0 <= coeff <= 2 or properties.get("physics:staticFriction") != coeff
                or properties.get("physics:restitution", 0) != 0
                or set(properties) - {"physics:dynamicFriction", "physics:staticFriction", "physics:restitution"}):
            raise ValueError("Expected equal static and dynamic friction and zero restitution")
        if coefficient is not None and coeff != coefficient:
            raise ValueError("All batch bodies must share one friction coefficient")
        coefficient = coeff
        matrix = body["transform"]
        if any(abs(matrix[i][j]) > 1e-8 for i in range(3) for j in range(3) if i != j):
            raise ValueError("Only axis-aligned source boxes are supported")
        size = [matrix[i][i]*meters*shape["cubeSize"] for i in range(3)]
        position = [value*meters for value in matrix[3][:3]]
        if any(value <= 0 for value in size):
            raise ValueError("USD box dimensions must be positive")
        mass, density = authored.get("physics:mass"), authored.get("physics:density")
        if mass is not None and mass > 0 and density is None:
            density_si = mass*kilograms/math.prod(size)
        elif mass is None and density is not None and density > 0:
            density_si = density*kilograms/meters**3
        else:
            raise ValueError("Specify exactly one positive mass or density per body")
        if up == "Y":
            size = [size[0], size[2], size[1]]
            position = [position[0], -position[2], position[1]]
        result.append({"id": bindings[path], "shape": "box", "sizeM": size,
                       "positionM": position, "densityKgM3": density_si})
    scene = {"schemaVersion": 1, "dtSeconds": dt_seconds, "steps": steps,
             "ground": ground, "gravityMps2": -gravity*meters,
             "frictionCoefficient": coefficient, "bodies": result}
    parser = Path(__file__).with_name("physical_ai_world.py")
    if not parser.is_file():
        parser = Path(__file__).with_name("world.py")
    world = runpy.run_path(str(parser))
    joints = world["import_usd_joints"](model, bindings, {body["id"]:body["positionM"] for body in result})
    if joints:
        scene["joints"] = json.loads(json.dumps(joints))
    world["parse_scene"](scene, backend="chrono")
    provenance = {"schema": "panai.usd-rigid-box-import.v1",
                  "sourceSha256": sha256(source.read_bytes()).hexdigest(),
                  "metersPerUnit": meters, "kilogramsPerUnit": kilograms,
                  "upAxis": up, "assetBindings": bindings}
    return scene, provenance


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Export a bounded OpenUSD rigid-box batch")
    parser.add_argument("source", type=Path)
    parser.add_argument("bindings", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--dt", type=float, default=.002)
    parser.add_argument("--steps", type=int, default=600)
    args = parser.parse_args()
    scene, provenance = rigid_box_scene(args.source, json.loads(args.bindings.read_text()),
                                        args.dt, args.steps)
    provenance_path = args.output.with_suffix(".provenance.json")
    if args.output.exists() or provenance_path.exists():
        raise FileExistsError("Choose new scene and provenance paths")
    with args.output.open("x") as stream:
        json.dump(scene, stream, indent=2, allow_nan=False)
    with provenance_path.open("x") as stream:
        json.dump(provenance, stream, indent=2, allow_nan=False)
