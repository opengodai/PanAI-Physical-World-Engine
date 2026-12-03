"""Bind an archived reconstruction as a static collider in a Gazebo scene."""

import json
import math
import os
from pathlib import Path
import re
import runpy
import subprocess


def prepare_scene(request):
    root = Path(__file__).parent
    world = runpy.run_path(str(root / "physical_ai_world.py"))
    snapshot = runpy.run_path(str(root / "physical_ai_lidar_map.py"))["snapshot"]
    case = json.loads(request.read_bytes(), object_pairs_hook=world["unique_object"])
    world["record"](case, ("schemaVersion", "assetId", "modelId", "frameId", "meshFrameId",
                           "meshToWorld", "scene"), ("sourceFile", "sourceSha256", "archivedMesh", "refreshVelocitySteps"))
    if type(case["schemaVersion"]) is not int or case["schemaVersion"] != 1:
        raise ValueError("Expected Gazebo mesh collision schemaVersion 1")
    for key in ("assetId", "modelId"):
        if not isinstance(case[key], str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", case[key]):
            raise ValueError(f"Invalid collision mesh {key}")
    for key in ("frameId", "meshFrameId"):
        if not isinstance(case[key], str) or not 1 <= len(case[key].strip()) <= 128:
            raise ValueError(f"Invalid collision mesh {key}")
    project = Path(os.environ["PANAI_PHYSICAL_AI_PROJECT_ROOT"]).resolve(strict=True)
    if "archivedMesh" in case:
        if {"sourceFile", "sourceSha256"} & case.keys():
            raise ValueError("Choose one collision mesh source")
        archive = world["record"](case["archivedMesh"], ("path", "sha256"))
        path, digest = archive["path"], archive["sha256"]
        if (not isinstance(path, str)
                or not re.fullmatch(r"artifacts/physical-ai/[0-9a-f]{32}/(?:immesh-mesh|collision-source)\.ply", path)):
            raise ValueError("Expected an archived ImMesh or Gazebo collision artifact path")
        location = project / path
        if location.resolve(strict=True) != location:
            raise ValueError("Archived collision meshes must not use symbolic links")
        directory, filename = location.parent, location.name
    else:
        directory, filename, digest = project / "lidar-inputs", case.get("sourceFile"), case.get("sourceSha256")
        if not isinstance(filename, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}\.ply", filename):
            raise ValueError("Choose a PLY basename in lidar-inputs")
    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("Specify the collision mesh source SHA-256")
    transform = world["record"](case["meshToWorld"], ("positionM", "orientationXyzw"))
    position = world["vector"](transform["positionM"], -10000, 10000)
    orientation = transform["orientationXyzw"]
    if not isinstance(orientation, list) or len(orientation) != 4:
        raise ValueError("Expected an XYZW mesh-to-world quaternion")
    q = tuple(world["scalar"](value, -1.0001, 1.0001) for value in orientation)
    norm = math.hypot(*q)
    if not math.isclose(norm, 1., abs_tol=1e-4):
        raise ValueError("Expected a unit mesh-to-world quaternion")
    rotation = tuple(value / norm for value in q)
    scene = world["parse_scene"](case["scene"])
    refresh = case.get("refreshVelocitySteps", [])
    if (not isinstance(refresh, list) or any(type(step) is not int or step not in scene[5]
             or not any(not any(speed) for speed in scene[5][step].values()) for step in refresh)):
        raise ValueError("Velocity refresh steps must match zero-velocity commands")
    if case["assetId"] in scene[4]:
        raise ValueError("The static mesh asset ID must differ from the dynamic body IDs")

    source = Path("collision-source.ply")
    length = snapshot(directory, filename, source, digest)
    output = Path("collision.obj")
    executable = os.environ.get("PANAI_LIDAR_MAP_EXECUTABLE") or str(root / "bim-open3d")
    converted = subprocess.run([executable, "--collision-obj", source.name, output.name],
                               capture_output=True, text=True, timeout=90, check=False)
    if converted.returncode or output.is_symlink() or not output.is_file() or not converted.stdout.splitlines():
        raise RuntimeError(f"Open3D did not export the collision mesh ({converted.returncode})")
    counts = json.loads(converted.stdout.splitlines()[-1])
    vertices, triangles = counts.get("vertices"), counts.get("triangles")
    if (counts.get("engine") != "Open3D" or type(vertices) is not int or not 3 <= vertices <= 2_000_000
            or type(triangles) is not int or not 1 <= triangles <= 2_000_000):
        raise RuntimeError("Open3D returned an invalid collision mesh receipt")

    mesh = {"schema": "panai.gazebo-static-mesh.v1", "assetId": case["assetId"], "modelId": case["modelId"],
            "frameId": case["frameId"], "meshFrameId": case["meshFrameId"],
            "meshToWorld": {"positionM": position, "orientationXyzw": rotation},
            "sourceSha256": digest, "sourceBytes": length, "sourceMeshFile": source.name,
            "collisionFile": output.name, "vertices": vertices, "triangles": triangles}
    receipt = Path("gazebo-collision-mesh.json")
    receipt.write_text(json.dumps(mesh, allow_nan=False) + "\n", encoding="utf-8")
    return scene, mesh, (output, position, rotation), frozenset(refresh), [
        request.name, source.name, output.name, receipt.name, "gazebo-scene.sdf"]


def run_job(_backend, _device, request):
    root = Path(__file__).parent
    world = runpy.run_path(str(root / "physical_ai_world.py"))
    scene, mesh, collider, refresh, files = prepare_scene(request)
    gazebo = runpy.run_path(str(root / "physical_ai_gazebo_world.py"))
    frames = gazebo["frames"](*scene, world["body_state"], collision_mesh=collider,
                              refresh_velocity_steps=refresh)
    result = world["archive_world"](scene, frames, files)
    return {**result, "collisionMesh": mesh}
