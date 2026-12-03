"""Render a Gaussian world observation with optional archived rigid geometry."""

import json
import math
import os
from pathlib import Path
import re
import runpy
import subprocess


def pose(world, value):
    world["record"](value, ("positionM", "orientationXyzw"))
    position = world["vector"](value["positionM"], -10000, 10000)
    orientation = value["orientationXyzw"]
    if not isinstance(orientation, list) or len(orientation) != 4:
        raise ValueError("Expected an XYZW rotation")
    q = tuple(world["scalar"](v, -1.0001, 1.0001) for v in orientation)
    norm = math.hypot(*q)
    if not math.isclose(norm, 1., abs_tol=1e-4):
        raise ValueError("Expected a unit quaternion")
    return (*position, *(v / norm for v in q))


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def rotate(vector, orientation):
    xyz, w = orientation[:3], orientation[3]
    t = tuple(2 * value for value in cross(xyz, vector))
    return tuple(v + w * d + c for v, d, c in zip(vector, t, cross(xyz, t)))


def run_job(_backend, _device, request):
    root = Path(__file__).parent
    world = runpy.run_path(str(root / "physical_ai_world.py"))
    snapshot = runpy.run_path(str(root / "physical_ai_lidar_map.py"))["snapshot"]
    case = json.loads(request.read_bytes(), object_pairs_hook=world["unique_object"])
    world["record"](case, ("schemaVersion", "assetId", "modelId", "frameId", "sourceFile", "sourceSha256",
                           "gaussianToWorld", "camera"), ("rigidObservation",))
    if type(case["schemaVersion"]) is not int or case["schemaVersion"] != 1:
        raise ValueError("Expected Gaussian observation schemaVersion 1")
    for key in ("assetId", "modelId"):
        if not isinstance(case[key], str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", case[key]):
            raise ValueError(f"Invalid Gaussian {key}")
    frame = case["frameId"]
    if not isinstance(frame, str) or not 1 <= len(frame.strip()) <= 128:
        raise ValueError("Specify the world frame for the Gaussian observation")
    filename, digest = case["sourceFile"], case["sourceSha256"]
    if not isinstance(filename, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}\.(ply|splat)", filename):
        raise ValueError("Choose a Gaussian PLY or SPLAT file in lidar-inputs")
    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("Specify the Gaussian source SHA-256")
    gaussian = pose(world, case["gaussianToWorld"])

    camera = world["record"](case["camera"], ("width", "height", "eyeM", "targetM", "up", "fovYDeg", "nearM", "farM"),
                             ("mountBodyId",))
    mount_id = camera.get("mountBodyId")
    if "mountBodyId" in camera and (not isinstance(mount_id, str)
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,48}", mount_id) or "rigidObservation" not in case):
        raise ValueError("A mounted camera needs one body from the archived physics state")
    width, height = camera["width"], camera["height"]
    if type(width) is not int or type(height) is not int or not 16 <= width <= 1920 or not 16 <= height <= 1080:
        raise ValueError("Expected observation dimensions between 16x16 and 1920x1080")
    eye, target = (world["vector"](camera[key], -10000, 10000) for key in ("eyeM", "targetM"))
    up = world["vector"](camera["up"], -1, 1)
    if math.hypot(*cross(tuple(t - e for e, t in zip(eye, target)), up)) < 1e-8:
        raise ValueError("The observation camera has a degenerate basis")
    fov = world["scalar"](camera["fovYDeg"], 10, 150)
    near = world["scalar"](camera["nearM"], .001, 100)
    far = world["scalar"](camera["farM"], .002, 10000)
    if not near < far:
        raise ValueError("The camera far plane must be beyond the near plane")

    resources = Path(os.environ.get("PANAI_OPEN3D_RESOURCE_DIR", ""))
    if not resources.is_absolute() or not (resources / "ui_blit.filamat").is_file():
        raise ValueError("Set PANAI_OPEN3D_RESOURCE_DIR to the Vulkan-enabled Open3D resource directory")
    project = Path(os.environ["PANAI_PHYSICAL_AI_PROJECT_ROOT"]).resolve(strict=True)
    source = Path("observation-source" + Path(filename).suffix)
    snapshot(project / "lidar-inputs", filename, source, digest)
    config = []
    files = [request.name, source.name]
    body_count, time = 0, None
    if "rigidObservation" in case:
        data = world["record"](case["rigidObservation"], ("path", "sha256", "meshToWorld", "worldState"))
        path, mesh_digest = data["path"], data["sha256"]
        if (not isinstance(path, str)
                or not re.fullmatch(r"artifacts/physical-ai/[0-9a-f]{32}/collision-source\.ply", path)
                or not isinstance(mesh_digest, str) or not re.fullmatch(r"[0-9a-f]{64}", mesh_digest)):
            raise ValueError("Expected an archived Gazebo collision mesh")
        location = project / path
        if location.resolve(strict=True) != location:
            raise ValueError("Archived mesh must not use symbolic links")
        mesh = Path("observation-collision.ply")
        snapshot(location.parent, location.name, mesh, mesh_digest)
        files.append(mesh.name)
        rigid = world["record"](data["worldState"], ("schema", "timeSeconds", "bodies"))
        bodies = rigid["bodies"]
        if (rigid["schema"] != "panai.rigid-world-final-state.v1" or not isinstance(bodies, list)
                or not 1 <= len(bodies) <= 16):
            raise ValueError("Expected the archived Gazebo box states")
        body_count = len(bodies)
        time = world["scalar"](rigid["timeSeconds"], 0, 300)
        config.extend([(1,), pose(world, data["meshToWorld"]), (body_count,)])
        mounts = []
        for body in bodies:
            world["record"](body, ("id", "sizeM", "positionM", "orientationXyzw"))
            state = {key: body[key] for key in ("positionM", "orientationXyzw")}
            body_pose = pose(world, state)
            config.append((*world["vector"](body["sizeM"], .01, 10), *body_pose))
            if body["id"] == mount_id:
                mounts.append(body_pose)
        if mount_id is not None:
            if len(mounts) != 1:
                raise ValueError("The mounted camera body is missing or ambiguous in the physics state")
            position, q = mounts[0][:3], mounts[0][3:]
            eye, target = (tuple(a + b for a, b in zip(position, rotate(point, q))) for point in (eye, target))
            up = rotate(up, q)
    else:
        config.extend([(0,), (0,)])
    config = [(width, height, fov, near, far), (*eye, *target, *up), gaussian, *config]
    camera_file = Path("observation-native.txt")
    camera_file.write_text("".join(" ".join(map(str, row)) + "\n" for row in config), encoding="ascii")

    executable = os.environ.get("PANAI_GAUSSIAN_EXECUTABLE") or str(root / "panai-open3d-gaussian")
    env = {**os.environ, "EGL_PLATFORM": os.environ.get("EGL_PLATFORM", "surfaceless")}
    run = subprocess.run([executable, source.name, resources], capture_output=True, text=True,
                         env=env, timeout=90, check=False)
    if run.returncode or not run.stdout.splitlines():
        raise RuntimeError(f"Open3D Gaussian observation failed ({run.returncode})")
    rendered = json.loads(run.stdout.splitlines()[-1])
    splats = rendered.get("splatCount")
    if (rendered.get("engine") != "Open3D" or rendered.get("width") != width or rendered.get("height") != height
            or type(splats) is not int or not 1 <= splats <= 2_000_000):
        raise RuntimeError("Open3D returned an invalid Gaussian rendering receipt")
    rgb, depth = Path("observation-rgb.png"), Path("observation-depth.pfm")
    if any(path.is_symlink() or not path.is_file() or path.stat().st_size <= 0 for path in (rgb, depth)):
        raise RuntimeError("Open3D did not publish both observation files")
    info = {"schema": "panai.gaussian-observation.v1", "assetId": case["assetId"], "frameId": frame,
            "modelId": case["modelId"], "sourceSha256": digest, "splatCount": splats, "camera": camera,
            "cameraWorld": {"eyeM": eye, "targetM": target, "up": up},
            "gaussianToWorld": case["gaussianToWorld"], "bodyCount": body_count, "simulationTimeSeconds": time,
            "rgbFile": rgb.name, "depthFile": depth.name, "depthUnit": "m", "depthConvention": "camera-view-z"}
    if "rigidObservation" in case:
        info["collisionMeshSha256"] = case["rigidObservation"]["sha256"]
    receipt = Path("observation.json")
    receipt.write_text(json.dumps(info, allow_nan=False) + "\n", encoding="utf-8")
    return {**info, "files": [*files, camera_file.name, rgb.name, depth.name, receipt.name]}
