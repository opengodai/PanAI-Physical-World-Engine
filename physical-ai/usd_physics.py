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
