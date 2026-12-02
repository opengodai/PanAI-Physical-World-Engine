"""Archive Gazebo's own IMU messages to the world asset's sensor clock."""

import csv
import json
import math
from pathlib import Path
import runpy


def run_job(_backend, _device, request):
    world = runpy.run_path(str(Path(__file__).with_name("physical_ai_world.py")))
    payload = json.loads(request.read_bytes(), object_pairs_hook=world["unique_object"])
    world["record"](payload, ("schemaVersion", "assetId", "scene"))
    if type(payload["schemaVersion"]) is not int or payload["schemaVersion"] != 1:
        raise ValueError("Expected Gazebo IMU schema version 1")
    scene = world["parse_scene"](payload["scene"])
    dt, steps, _, _, bodies, _ = scene
    asset = payload["assetId"]
    if not isinstance(asset, str) or asset not in bodies:
        raise ValueError("The IMU must attach to the matching world body")
    frames = runpy.run_path(str(Path(__file__).with_name("physical_ai_gazebo_world.py")))["frames"]
    captured = []
    frames(*scene, world["body_state"], imu_body=asset, imu_samples=captured)
    samples = sorted(captured)
    if not samples or len(samples) > steps + 1 or len({row[0] for row in samples}) != len(samples):
        raise ValueError("Gazebo native IMU did not publish an unambiguous sequence")
    maximum_time = round(dt * steps * 1_000_000_000)
    if any(not 0 <= stamp <= maximum_time + 1000 or not math.isclose(math.hypot(*q), 1., abs_tol=1e-5)
           or not all(math.isfinite(value) for value in (*w, *a)) for stamp, q, w, a in samples):
        raise ValueError("Gazebo native IMU returned invalid clock, orientation or measurements")
    trajectory = "gazebo-imu.csv"
    with Path(trajectory).open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("timeSeconds", "qx", "qy", "qz", "qw", "wx", "wy", "wz", "ax", "ay", "az"))
        writer.writerows((stamp / 1_000_000_000, *q, *w, *a) for stamp, q, w, a in samples)
    info = {"schema": "panai.gazebo-native-imu.v1", "assetId": asset, "timeBasis": "simulation-relative",
            "referenceFrame": "body-local", "provenance": "synthetic", "sampleCount": len(samples),
            "startSeconds": samples[0][0] / 1_000_000_000, "stopSeconds": samples[-1][0] / 1_000_000_000}
    port = "gazebo-imu.json"
    Path(port).write_text(json.dumps({**info, "samples": [{"stampNs": stamp, "orientationXyzw": q,
        "angularVelocityRadS": w, "linearAccelerationMps2": a} for stamp, q, w, a in samples]},
        allow_nan=False, separators=(",", ":")), encoding="utf-8")
    return {**info, "files": [request.name, "gazebo-scene.sdf", trajectory, port]}
