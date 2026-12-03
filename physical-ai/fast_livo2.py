"""Bind native FAST-LIVO2 trajectory and registered geometry to a world asset."""

import json
import math
import os
from pathlib import Path
import re
import runpy
import subprocess


def run_job(_backend, _device, request, *, source_directory=None):
    root = Path(__file__).parent
    common = runpy.run_path(str(root / "physical_ai_world.py"))
    odometry = runpy.run_path(str(root / "physical_ai_lidar_odometry.py"))
    maps = runpy.run_path(str(root / "physical_ai_lidar_map.py"))
    case = json.loads(request.read_bytes(), object_pairs_hook=common["unique_object"])
    common["record"](case, ("schemaVersion", "assetId", "frameId", "childFrameId", "sourceFile", "sourceSha256",
                            "mode", "extrinsics", "camera"), ("reconstructMesh",))
    if type(case["schemaVersion"]) is not int or case["schemaVersion"] != 1 or case["mode"] not in ("lio", "livo"):
        raise ValueError("Expected FAST-LIVO2 schemaVersion 1 and mode lio or livo")
    reconstruct = case.get("reconstructMesh", False)
    if type(reconstruct) is not bool or (reconstruct and not os.environ.get("PANAI_IMMESH_EXECUTABLE")):
        raise ValueError("reconstructMesh requires PANAI_IMMESH_EXECUTABLE")
    if odometry["frame_id"](case["frameId"]) == odometry["frame_id"](case["childFrameId"]):
        raise ValueError("FAST-LIVO2 parent and child frames must differ")
    if not isinstance(case["assetId"], str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", case["assetId"]):
        raise ValueError("Expected a world asset ID")
    filename, digest = case["sourceFile"], case["sourceSha256"]
    if not isinstance(filename, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}\.bag", filename):
        raise ValueError("Choose a ROS bag basename in lidar-inputs")
    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("A source bag SHA-256 is required")
    calibration = case["extrinsics"]
    common["record"](calibration, ("extrinsic_T", "extrinsic_R", "Pcl", "Rcl"))
    for key in ("extrinsic_T", "Pcl"):
        common["vector"](calibration[key], -10, 10)
    for key in ("extrinsic_R", "Rcl"):
        rotation = calibration[key]
        if not isinstance(rotation, list) or len(rotation) != 9:
            raise ValueError("Expected a row-major 3x3 calibration rotation")
        a, b, c = (common["vector"](rotation[i:i + 3], -1.0001, 1.0001) for i in (0, 3, 6))
        cross = (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
        if any(abs(math.hypot(*row) - 1) > 1e-4 for row in (a, b, c)) or math.dist(cross, c) > 1e-4:
            raise ValueError(f"{key} must be a right-handed orthonormal rotation")
    camera = case["camera"]
    common["record"](camera, ("cam_model", "cam_width", "cam_height", "cam_fx", "cam_fy", "cam_cx", "cam_cy",
                              "cam_d0", "cam_d1", "cam_d2", "cam_d3"))
    if camera["cam_model"] != "Pinhole" or any(type(camera[k]) is not int or not 16 <= camera[k] <= 4096
                                              for k in ("cam_width", "cam_height")):
        raise ValueError("Expected bounded pinhole camera intrinsics")
    for key in ("cam_fx", "cam_fy", "cam_cx", "cam_cy"):
        common["scalar"](camera[key], 0.01, 8192)
    for key in ("cam_d0", "cam_d1", "cam_d2", "cam_d3"):
        common["scalar"](camera[key], -10, 10)

    source = Path("fast-livo2-input.bag")
    if source_directory is None:
        source_directory = Path(os.environ["PANAI_PHYSICAL_AI_PROJECT_ROOT"]) / "lidar-inputs"
    maps["snapshot"](source_directory, filename, source, digest)
    native = subprocess.run([os.environ["PANAI_FAST_LIVO2_EXECUTABLE"], source.name, request.name],
                            capture_output=True, text=True, timeout=48, check=False)
    if native.returncode or not native.stdout.splitlines():
        raise RuntimeError(f"Native FAST-LIVO2 failed ({native.returncode})")
    result = json.loads(native.stdout.splitlines()[-1])
    if result.get("engine") != "FAST-LIVO2" or result.get("nativeFrame") != "camera_init":
        raise ValueError("Unexpected FAST-LIVO2 native result")
    poses = Path("fast-livo2-messages.json")
    if poses.is_symlink() or not poses.is_file() or poses.stat().st_size > 65536:
        raise ValueError("Invalid FAST-LIVO2 trajectory artifact")
    messages = json.loads(poses.read_bytes())
    trajectory_request = Path("fast-livo2-trajectory-input.json")
    trajectory_request.write_text(json.dumps({"schemaVersion": 1, "assetId": case["assetId"],
        "frameId": case["frameId"], "childFrameId": case["childFrameId"], "messages": messages,
        "provenance": {"kind": "synthetic", "source": "FAST-LIVO2 synthetic ROS recording"}}))
    receipt = odometry["run_job"]("lidar-odometry", "cpu", trajectory_request)
    cloud = Path("fast-livo2-map.pcd")
    count = result.get("pointCount")
    if cloud.is_symlink() or not cloud.is_file():
        raise ValueError("Missing FAST-LIVO2 map artifact")
    with cloud.open("rb") as stream:
        for _ in range(9):
            line = stream.readline(256)
            if line == b"DATA binary\n":
                break
        if (line != b"DATA binary\n" or type(count) is not int or not 1 <= count <= 250_000
                or cloud.stat().st_size - stream.tell() != 12 * count):
            raise ValueError("Invalid FAST-LIVO2 registered cloud")
    info = {"schema": "panai.fast-livo2-map.v1", "assetId": case["assetId"], "frameId": case["frameId"],
            "pointCount": count, "mapFile": cloud.name, "mode": case["mode"], "sourceSha256": digest,
            "sampleCount": receipt["sampleCount"]}
    Path("fast-livo2-map.json").write_text(json.dumps(info, allow_nan=False) + "\n")
    files = [request.name, source.name, "fast-livo2-native.log", poses.name, cloud.name, "fast-livo2-map.json",
             *receipt["files"]]
    if reconstruct:
        mesh = runpy.run_path(str(root / "physical_ai_immesh.py"))["mesh"]
        info["mesh"], artifacts = mesh(cloud, case["assetId"], case["frameId"])
        files.extend(artifacts)
    return {**info, "files": files}
