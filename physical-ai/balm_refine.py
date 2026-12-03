"""Refine scan poses with native BALM and archive them on the original clock."""

import csv
import json
import math
import os
from pathlib import Path
import re
import runpy
import subprocess


def run_job(_backend, _device, request):
    root = Path(__file__).parent
    common = runpy.run_path(str(root / "physical_ai_world.py"))
    odometry = runpy.run_path(str(root / "physical_ai_lidar_odometry.py"))
    snapshot = runpy.run_path(str(root / "physical_ai_lidar_map.py"))["snapshot"]
    case = json.loads(request.read_bytes(), object_pairs_hook=common["unique_object"])
    common["record"](case, ("schemaVersion", "assetId", "frameId", "childFrameId", "voxelSizeM", "scans"))
    if (type(case["schemaVersion"]) is not int or case["schemaVersion"] != 1
            or not isinstance(case["assetId"], str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", case["assetId"])):
        raise ValueError("Invalid BALM request schema or asset")
    frame, child = (odometry["frame_id"](case[key]) for key in ("frameId", "childFrameId"))
    scans = case["scans"]
    if frame == child or not isinstance(scans, list) or not 3 <= len(scans) <= 20:
        raise ValueError("BALM needs 3 to 20 scans and distinct parent and sensor frames")
    voxel = common["scalar"](case["voxelSizeM"], 0.1, 10)
    source = Path(os.environ["PANAI_PHYSICAL_AI_PROJECT_ROOT"]) / "lidar-inputs"
    control = Path("balm-native-input.txt")
    clock, poses, sources = [], [], []
    for index, scan in enumerate(scans):
        common["record"](scan, ("stamp", "sourceFile", "sourceSha256", "positionM", "orientationXyzw"))
        stamp = odometry["stamp_ns"](scan["stamp"])
        if clock and stamp <= clock[-1]:
            raise ValueError("Scan times must be strictly increasing")
        clock.append(stamp)
        filename, digest = scan["sourceFile"], scan["sourceSha256"]
        if not isinstance(filename, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}\.pcd", filename):
            raise ValueError("Scan file must be a PCD basename")
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError("Each scan requires a source SHA-256")
        position = common["vector"](scan["positionM"], -10000, 10000)
        q = scan["orientationXyzw"]
        if not isinstance(q, list) or len(q) != 4:
            raise ValueError("Expected an XYZW quaternion")
        q = tuple(common["scalar"](value, -1.0001, 1.0001) for value in q)
        if not math.isclose(math.hypot(*q), 1, rel_tol=0, abs_tol=1e-4):
            raise ValueError("Expected a unit quaternion")
        archive = Path(f"balm-scan-{index}.pcd")
        snapshot(source, filename, archive, digest, 8 * 1024 * 1024)
        sources.append(archive.name)
        poses.append((*position, *q))
    control.write_text(f"{len(scans)} {voxel}\n" + "".join(" ".join(map(str, pose)) + "\n" for pose in poses))
    log = Path("balm-native.log")
    with log.open("xb") as stream:
        run = subprocess.run([os.environ["PANAI_BALM_EXECUTABLE"]], stdout=stream,
                             stderr=subprocess.STDOUT, timeout=120, check=False)
    native = Path("balm-native-poses.txt")
    if run.returncode or native.is_symlink() or not native.is_file() or native.stat().st_size > 16384:
        raise RuntimeError(f"Native BALM did not return poses ({run.returncode})")
    header, *rows = native.read_text().splitlines()
    planes, before, after = map(float, header.split())
    if (not math.isfinite(planes) or not planes.is_integer() or planes < 20 or len(rows) != len(scans)
            or not math.isfinite(before) or not math.isfinite(after) or after > before + 1e-8):
        raise ValueError("BALM did not return a valid refinement")

    samples = [tuple(map(float, row.split())) for row in rows]
    if any(len(row) != 7 or not all(map(math.isfinite, row))
           or not math.isclose(math.hypot(*row[3:]), 1, abs_tol=1e-5) for row in samples):
        raise ValueError("BALM returned invalid refined poses")
    details = {"schema": "panai.balm-refinement.v1", "assetId": case["assetId"], "frameId": frame,
               "childFrameId": child, "timeBasis": "recording-relative", "originStamp": scans[0]["stamp"],
               "planeCount": int(planes), "initialPlaneResidual": before, "refinedPlaneResidual": after,
               "sampleCount": len(samples)}
    trajectory = Path("balm-trajectory.csv")
    with trajectory.open("x", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(("timeSeconds", "xM", "yM", "zM", "qx", "qy", "qz", "qw"))
        writer.writerows(((stamp - clock[0]) / 1_000_000_000, *row) for stamp, row in zip(clock, samples))
    receipt = Path("balm-refinement.json")
    receipt.write_text(json.dumps({**details, "trajectory": trajectory.name}, allow_nan=False) + "\n")
    return {**details, "files": [request.name, control.name, *sources, native.name, log.name, trajectory.name, receipt.name]}
