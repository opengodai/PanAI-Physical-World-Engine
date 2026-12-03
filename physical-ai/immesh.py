"""Reconstruct a triangle mesh in the coordinate frame of an archived point cloud."""

import json
import os
from pathlib import Path
import re
import runpy
import stat
import subprocess


def mesh(source, asset, frame):
    output = Path("immesh-mesh.ply")
    log = Path("immesh-native.log")
    with log.open("xb") as stream:
        result = subprocess.run([os.environ["PANAI_IMMESH_EXECUTABLE"], source.name, output.name],
                                stdout=stream, stderr=subprocess.STDOUT, timeout=48, check=False)
    if result.returncode or output.is_symlink() or not output.is_file():
        raise RuntimeError(f"Native ImMesh reconstruction failed ({result.returncode})")
    elements = {}
    with output.open("rb") as stream:
        if stream.readline(256) != b"ply\n":
            raise ValueError("Expected a native PLY mesh")
        for _ in range(128):
            line = stream.readline(256)
            if line == b"end_header\n":
                break
            if match := re.fullmatch(rb"element (vertex|face) ([0-9]{1,8})\n", line):
                kind = match[1].decode()
                if kind in elements:
                    raise ValueError("Duplicate mesh count")
                elements[kind] = int(match[2])
        if line != b"end_header\n" or stream.tell() >= output.stat().st_size:
            raise ValueError("Native ImMesh returned an empty or incomplete PLY")
    if not 3 <= elements.get("vertex", 0) <= 500_000 or not 1 <= elements.get("face", 0) <= 2_000_000:
        raise ValueError("Native ImMesh returned invalid mesh counts")
    info = {"schema": "panai.immesh-mesh.v1", "assetId": asset, "frameId": frame, "engine": "ImMesh",
            "vertices": elements["vertex"], "triangles": elements["face"], "meshFile": output.name}
    receipt = Path("immesh-mesh.json")
    receipt.write_text(json.dumps(info, allow_nan=False) + "\n")
    files = [output.name, log.name, receipt.name]
    cloud = Path(output.name + ".pcd")
    if cloud.is_file() and not cloud.is_symlink() and stat.S_ISREG(cloud.stat().st_mode):
        files.append(cloud.name)
    return info, files


def run_job(_backend, _device, request):
    root = Path(__file__).parent
    common = runpy.run_path(str(root / "physical_ai_world.py"))
    maps = runpy.run_path(str(root / "physical_ai_lidar_map.py"))
    case = json.loads(request.read_bytes(), object_pairs_hook=common["unique_object"])
    common["record"](case, ("schemaVersion", "assetId", "frameId", "modelId", "sourceFile", "sourceSha256"))
    if type(case["schemaVersion"]) is not int or case["schemaVersion"] != 1:
        raise ValueError("Expected ImMesh schema version 1")
    for key in ("assetId", "modelId"):
        if not isinstance(case[key], str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", case[key]):
            raise ValueError(f"Invalid ImMesh {key}")
    if not isinstance(case["frameId"], str) or not 1 <= len(case["frameId"].strip()) <= 128:
        raise ValueError("Specify the original map frame")
    filename, digest = case["sourceFile"], case["sourceSha256"]
    if not isinstance(filename, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}\.pcd", filename):
        raise ValueError("Choose a PCD basename in lidar-inputs")
    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("Specify the PCD source SHA-256")
    project = Path(os.environ["PANAI_PHYSICAL_AI_PROJECT_ROOT"])
    source = Path("immesh-source.pcd")
    maps["snapshot"](project / "lidar-inputs", filename, source, digest, 32 * 1024 * 1024)
    info, files = mesh(source, case["assetId"], case["frameId"])
    return {**info, "sourceSha256": digest, "files": [request.name, source.name, *files]}
