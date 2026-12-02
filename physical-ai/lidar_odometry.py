"""Archive ROS odometry poses as a world-asset time series."""

import csv
import json
import math
from pathlib import Path
import re
import runpy


FRAME = re.compile(r"[A-Za-z_][A-Za-z0-9_/-]{0,127}")
NS = 1_000_000_000


def stamp_ns(stamp):
    if not isinstance(stamp, dict):
        raise ValueError("Expected a ROS time object")
    if stamp.keys() == {"sec", "nanosec"}:
        sec, ns = stamp["sec"], stamp["nanosec"]
    elif stamp.keys() == {"secs", "nsecs"}:
        sec, ns = stamp["secs"], stamp["nsecs"]
    else:
        raise ValueError("Expected ROS 1 secs/nsecs or ROS 2 sec/nanosec")
    if type(sec) is not int or type(ns) is not int or not 0 <= sec < 2**32 or not 0 <= ns < NS:
        raise ValueError("Invalid ROS timestamp")
    return sec * NS + ns


def frame_id(name):
    if not isinstance(name, str) or not FRAME.fullmatch(name) or name.endswith("/") or "//" in name:
        raise ValueError("Expected a ROS frame identifier")
    return name


def run_job(_backend, _device, request):
    world = runpy.run_path(str(Path(__file__).with_name("physical_ai_world.py")))
    record, scalar = world["record"], world["scalar"]
    case = json.loads(request.read_bytes(), object_pairs_hook=world["unique_object"])
    record(case, ("schemaVersion", "assetId", "frameId", "childFrameId", "provenance", "messages"), ("originStamp",))
    asset = case["assetId"]
    if (type(case["schemaVersion"]) is not int or case["schemaVersion"] != 1
            or not isinstance(asset, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", asset)):
        raise ValueError("Expected LiDAR odometry schema version 1 and a world asset ID")
    parent, child = frame_id(case["frameId"]), frame_id(case["childFrameId"])
    if parent == child:
        raise ValueError("Parent and child frames must differ")
    provenance = record(case["provenance"], ("kind", "source"))
    if (provenance["kind"] not in ("measured", "synthetic") or not isinstance(provenance["source"], str)
            or not 1 <= len(provenance["source"].strip()) <= 240):
        raise ValueError("Expected a bounded source and explicit measured or synthetic provenance")
    messages = case["messages"]
    if not isinstance(messages, list) or not 1 <= len(messages) <= 120:
        raise ValueError("Provide 1 to 120 ROS odometry messages per job")

    rows = []
    origin = stamp_ns(case["originStamp"]) if "originStamp" in case else None
    last = None
    length = 0.
    for message in messages:
        record(message, ("header", "child_frame_id", "pose"), ("twist",))
        header = record(message["header"], ("stamp", "frame_id"), ("seq",))
        if header["frame_id"] != parent or message["child_frame_id"] != child:
            raise ValueError("All messages must use the declared parent and child frames")
        stamp = stamp_ns(header["stamp"])
        if last is not None and stamp <= last:
            raise ValueError("Odometry timestamps must be strictly increasing")
        last = stamp
        if origin is None:
            origin = stamp
        if stamp < origin:
            raise ValueError("A pose timestamp precedes the recording origin")
        pose = record(record(message["pose"], ("pose",), ("covariance",))["pose"], ("position", "orientation"))
        position = record(pose["position"], ("x", "y", "z"))
        orientation = record(pose["orientation"], ("x", "y", "z", "w"))
        xyz = tuple(scalar(position[key], -1e7, 1e7) for key in "xyz")
        q = tuple(scalar(orientation[key], -1.0001, 1.0001) for key in "xyzw")
        norm = math.hypot(*q)
        if not math.isclose(norm, 1., rel_tol=0, abs_tol=1e-4):
            raise ValueError("Odometry orientation must be a unit quaternion")
        elapsed = (stamp - origin) / NS
        if rows:
            if elapsed <= rows[-1]["timeSeconds"]:
                raise ValueError("Odometry samples exceed the query clock precision")
            length += math.dist(xyz, rows[-1]["positionM"])
        sec, ns = divmod(stamp, NS)
        rows.append({"timeSeconds": elapsed, "stamp": {"sec": sec, "nanosec": ns},
                     "positionM": xyz, "orientationXyzw": [value / norm for value in q]})

    series = "lidar-pose-series.json"
    trajectory = "lidar-pose-state.csv"
    sec, ns = divmod(origin, NS)
    info = {"schema": "panai.lidar-pose-series.v1", "assetId": asset, "frameId": parent,
            "childFrameId": child, "provenance": provenance, "timeBasis": "recording-relative",
            "originStamp": {"sec": sec, "nanosec": ns}, "sampleCount": len(rows),
            "durationSeconds": rows[-1]["timeSeconds"] - rows[0]["timeSeconds"], "pathLengthM": length}
    Path(series).write_text(json.dumps({**info, "samples": rows}, allow_nan=False, separators=(",", ":")),
                           encoding="utf-8")
    with Path(trajectory).open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("timeSeconds", "xM", "yM", "zM", "qx", "qy", "qz", "qw"))
        writer.writerows((row["timeSeconds"], *row["positionM"], *row["orientationXyzw"]) for row in rows)
    return {**info, "files": [request.name, series, trajectory]}
