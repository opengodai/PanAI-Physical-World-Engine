"""Run native MARSIM against a pinned world point-cloud map."""

import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import subprocess


def run_lio(root, case):
    source = Path("marsim-lio.bag")
    if source.is_symlink() or not source.is_file() or not 0 < source.stat().st_size <= 32 * 1024 * 1024:
        raise ValueError("MARSIM did not produce a bounded synthetic LIO recording")
    with source.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    identity = [1, 0, 0, 0, 1, 0, 0, 0, 1]
    request = Path("marsim-lio-request.json")
    request.write_text(json.dumps({
        "schemaVersion": 1, "assetId": case["assetId"], "mode": "lio",
        "frameId": "camera_init", "childFrameId": "aft_mapped", "sourceFile": source.name, "sourceSha256": digest,
        "extrinsics": {"extrinsic_T": [0, 0, 0], "extrinsic_R": identity, "Pcl": [0, 0, 0], "Rcl": identity},
        "camera": {"cam_model": "Pinhole", "cam_width": 640, "cam_height": 480, "cam_fx": 400, "cam_fy": 400,
                   "cam_cx": 320, "cam_cy": 240, "cam_d0": 0, "cam_d1": 0, "cam_d2": 0, "cam_d3": 0},
        "reconstructMesh": case.get("reconstructMesh", False),
    }, allow_nan=False))
    execute = runpy.run_path(str(root / "physical_ai_fast_livo2.py"))["run_job"]
    result = execute("fast-livo2", "cpu", request, source_directory=Path.cwd())
    files = [source.name, *result.pop("files")]
    return result, files


def run_job(_backend, _device, request):
    root = Path(__file__).parent
    common = runpy.run_path(str(root / "physical_ai_world.py"))
    maps = runpy.run_path(str(root / "physical_ai_lidar_map.py"))
    case = json.loads(request.read_bytes(), object_pairs_hook=common["unique_object"])
    common["record"](case, ("schemaVersion", "assetId", "modelId", "frameId", "sourceFile", "sourceSha256",
                            "positionM", "yawRad", "rangeM"), ("runLio", "reconstructMesh"))
    if type(case["schemaVersion"]) is not int or case["schemaVersion"] != 1:
        raise ValueError("Expected MARSIM request schemaVersion 1")
    for key in ("assetId", "modelId"):
        if not isinstance(case[key], str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", case[key]):
            raise ValueError(f"Invalid MARSIM {key}")
    if not isinstance(case["frameId"], str) or not 1 <= len(case["frameId"].strip()) <= 128:
        raise ValueError("Specify the original map frame")
    filename, digest = case["sourceFile"], case["sourceSha256"]
    if not isinstance(filename, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}\.pcd", filename):
        raise ValueError("Specify a PCD basename in lidar-inputs")
    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("Specify the PCD source SHA-256")
    common["vector"](case["positionM"], -1000, 1000)
    common["scalar"](case["yawRad"], -3.141593, 3.141593)
    common["scalar"](case["rangeM"], 1, 30)
    run_tracking, reconstruct = (case.get(key, False) for key in ("runLio", "reconstructMesh"))
    if type(run_tracking) is not bool or type(reconstruct) is not bool or (reconstruct and not run_tracking):
        raise ValueError("MARSIM reconstructMesh requires runLio")
    if run_tracking and not os.environ.get("PANAI_FAST_LIVO2_EXECUTABLE"):
        raise ValueError("MARSIM runLio requires PANAI_FAST_LIVO2_EXECUTABLE")
    if reconstruct and not os.environ.get("PANAI_IMMESH_EXECUTABLE"):
        raise ValueError("MARSIM reconstructMesh requires PANAI_IMMESH_EXECUTABLE")

    source = Path("marsim-source.pcd")
    output = Path("marsim-scan.pcd")
    project = Path(os.environ["PANAI_PHYSICAL_AI_PROJECT_ROOT"])
    maps["snapshot"](project / "lidar-inputs", filename, source, digest, 32 * 1024 * 1024)
    run = subprocess.run([os.environ["PANAI_MARSIM_EXECUTABLE"], source.name, request.name, output.name],
                         capture_output=True, text=True, timeout=45, check=False)
    if run.returncode or not run.stdout.splitlines() or output.is_symlink() or not output.is_file():
        raise RuntimeError(f"Native MARSIM scan failed ({run.returncode})")
    report = json.loads(run.stdout.splitlines()[-1])
    count = report.get("points")
    if report.get("engine") != "MARSIM" or report.get("nativeFrame") != "world" or type(count) is not int:
        raise ValueError("Native MARSIM scan format is invalid")
    with output.open("rb") as stream:
        for _ in range(9):
            line = stream.readline(256)
            if line == b"DATA binary\n":
                break
        if (line != b"DATA binary\n" or not 1 <= count <= 500_000
                or output.stat().st_size - stream.tell() != 12 * count):
            raise ValueError("Native MARSIM scan length does not match the receipt")
    info = {"schema": "panai.marsim-scan.v1", "assetId": case["assetId"], "frameId": case["frameId"],
            "modelId": case["modelId"], "sourceSha256": digest, "pointCount": count,
            "scanFile": output.name, "nativeFrame": "world", "provenance": "synthetic"}
    files = [request.name, source.name, output.name, "marsim-native.log"]
    if run_tracking:
        info["lio"], artifacts = run_lio(root, case)
        files.extend(artifacts)
    receipt = Path("marsim-scan.json")
    receipt.write_text(json.dumps(info, allow_nan=False) + "\n", encoding="utf-8")
    return {**info, "files": [*files, receipt.name]}
