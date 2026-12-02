"""Snapshot a checked project map and render it using native Open3D."""

import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import stat
import subprocess
import tempfile


MAX_MAP_BYTES = 128 * 1024 * 1024


def snapshot(directory, filename, destination, expected, maximum=MAX_MAP_BYTES):
    root = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        file = os.open(filename, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=root)
    finally:
        os.close(root)
    with os.fdopen(file, "rb") as source:
        status = os.fstat(source.fileno())
        if not stat.S_ISREG(status.st_mode) or not 1 <= status.st_size <= maximum:
            raise ValueError("Input must be a bounded regular file")
        digest = hashlib.sha256()
        length = 0
        with destination.open("xb") as output:
            while block := source.read(1024 * 1024):
                length += len(block)
                if length > maximum:
                    raise ValueError("Input exceeds its archived byte limit")
                digest.update(block)
                output.write(block)
    if length != status.st_size or digest.hexdigest() != expected:
        raise ValueError("Input bytes do not match the selected world model SHA-256")
    return length


def run_job(_backend, _device, request):
    validation = runpy.run_path(str(Path(__file__).with_name("physical_ai_world.py")))
    case = json.loads(request.read_bytes(), object_pairs_hook=validation["unique_object"])
    validation["record"](case, ("schemaVersion", "assetId", "frameId", "modelId",
                                "sourceFile", "sourceSha256", "geometryKind", "provenance"))
    if type(case["schemaVersion"]) is not int or case["schemaVersion"] != 1:
        raise ValueError("Expected LiDAR map schema version 1")
    for key in ("assetId", "modelId"):
        if not isinstance(case[key], str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", case[key]):
            raise ValueError(f"Invalid LiDAR map {key}")
    frame = case["frameId"]
    if not isinstance(frame, str) or not 1 <= len(frame.strip()) <= 128:
        raise ValueError("Expected the map's original local frame")
    filename, expected = case["sourceFile"], case["sourceSha256"]
    if not isinstance(filename, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}\.(pcd|ply)", filename):
        raise ValueError("Choose a .pcd or .ply basename in the project's lidar-inputs directory")
    if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{64}", expected):
        raise ValueError("A lowercase SHA-256 is required for the source map")
    kind = case["geometryKind"]
    if kind not in ("point-cloud", "triangle-mesh") or (kind == "triangle-mesh" and not filename.endswith(".ply")):
        raise ValueError("Use PCD or PLY for point clouds, and PLY for triangle meshes")
    provenance = validation["record"](case["provenance"], ("kind", "source"))
    if (provenance["kind"] not in ("measured", "synthetic")
            or not isinstance(provenance["source"], str)
            or not 1 <= len(provenance["source"].strip()) <= 240):
        raise ValueError("Map provenance must specify its source and measured or synthetic status")

    project = Path(os.environ["PANAI_PHYSICAL_AI_PROJECT_ROOT"])
    archived = Path("map-source" + Path(filename).suffix)
    executable = os.environ.get("PANAI_LIDAR_MAP_EXECUTABLE") or str(Path(__file__).with_name("bim-open3d"))
    preview = Path("map-preview.glb")
    with tempfile.TemporaryDirectory(prefix=".lidar-map-", dir=".") as directory:
        source, glb = Path(directory) / archived, Path(directory) / preview
        length = snapshot(project / "lidar-inputs", filename, source, expected)
        args = [executable, *(["--mesh"] if kind == "triangle-mesh" else []), source, glb]
        conversion = subprocess.run(args, capture_output=True, text=True, timeout=90, check=False)
        if conversion.returncode != 0:
            raise ValueError(f"Native Open3D map conversion failed ({conversion.returncode})")
        report = json.loads(conversion.stdout.splitlines()[-1])
        triangles = report["triangles"]
        if (report["engine"] != "Open3D" or report["implementation"] != "cpp" or report["vertices"] <= 0
                or (triangles > 0) != (kind == "triangle-mesh") or report["bytes"] != glb.stat().st_size):
            raise ValueError("Native map preview receipt does not match its declaration")
        source.rename(archived)
        glb.rename(preview)
    metrics = {"schema": "panai.lidar-world-map.v1", "assetId": case["assetId"], "frameId": frame,
               "modelId": case["modelId"], "geometryKind": kind, "provenance": provenance,
               "sourceFile": filename, "sourceSha256": expected, "sourceBytes": length,
               "archivedSource": archived.name, "preview": preview.name,
               "vertices": report["vertices"], "triangles": triangles}
    name = "lidar-world-map.json"
    Path(name).write_text(json.dumps(metrics, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    return {**metrics, "files": [request.name, archived.name, preview.name, name]}
