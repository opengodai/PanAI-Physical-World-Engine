"""Step a vehicle in an operator-provisioned CARLA simulation."""

import csv
import json
import math
import os
from pathlib import Path
import re
import runpy
import socket


def parse_request(request):
    common = runpy.run_path(str(Path(__file__).with_name("physical_ai_world.py")))
    payload = json.loads(request.read_bytes(), object_pairs_hook=common["unique_object"])
    common["record"](payload, ("schemaVersion", "assetId", "frameId", "mapName", "blueprint",
                                "spawnIndex", "dtSeconds", "controls"))
    if type(payload["schemaVersion"]) is not int or payload["schemaVersion"] != 1:
        raise ValueError("Expected CARLA vehicle schemaVersion 1")
    for field in ("assetId", "frameId", "mapName", "blueprint"):
        value = payload[field]
        if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", value):
            raise ValueError(f"Invalid CARLA {field}")
    index = payload["spawnIndex"]
    if not payload["blueprint"].startswith("vehicle.") or type(index) is not int or index < 0:
        raise ValueError("Expected a vehicle blueprint and a nonnegative spawn index")
    dt = common["scalar"](payload["dtSeconds"], 0.01, 0.05)
    controls = payload["controls"]
    if not isinstance(controls, list) or not 1 <= len(controls) <= 120:
        raise ValueError("Expected 1 to 120 CARLA control steps")
    for control in controls:
        common["record"](control, ("throttle", "steer", "brake"))
        common["scalar"](control["throttle"], 0, 1)
        common["scalar"](control["steer"], -1, 1)
        common["scalar"](control["brake"], 0, 1)
    return payload, dt


def simulate(carla, port, payload, dt):
    client = carla.Client("127.0.0.1", port)
    client.set_timeout(5.0)
    client_version = client.get_client_version()
    server_version = client.get_server_version()
    if client_version != server_version:
        raise RuntimeError("CARLA client and server versions must match")
    world = client.get_world()
    settings = world.get_settings()
    if (not settings.synchronous_mode or settings.fixed_delta_seconds is None
            or not math.isclose(settings.fixed_delta_seconds, dt, rel_tol=1e-6)):
        raise RuntimeError("Prepare the dedicated CARLA world in synchronous mode at the requested fixed step")
    native_map = world.get_map()
    if native_map.name.rsplit("/", 1)[-1] != payload["mapName"]:
        raise RuntimeError("The dedicated CARLA server has a different map loaded")
    spawn_points = native_map.get_spawn_points()
    if payload["spawnIndex"] >= len(spawn_points):
        raise ValueError("CARLA spawn index exceeds the map's recommended spawn points")
    blueprint = world.get_blueprint_library().find(payload["blueprint"])
    actor = world.try_spawn_actor(blueprint, spawn_points[payload["spawnIndex"]])
    if actor is None:
        raise RuntimeError("CARLA could not spawn the vehicle at the requested point")
    samples = []
    try:
        previous = world.get_snapshot()
        start = previous.timestamp.elapsed_seconds
        for index, control in enumerate(payload["controls"], start=1):
            actor.apply_control(carla.VehicleControl(**control))
            frame = world.tick(5.0)
            snapshot = world.get_snapshot()
            state = snapshot.find(actor.id)
            elapsed = snapshot.timestamp.elapsed_seconds - start
            if (frame != previous.frame + 1 or snapshot.frame != frame or state is None
                    or not math.isclose(elapsed, dt * index, rel_tol=1e-6, abs_tol=1e-5)):
                raise RuntimeError("CARLA returned a discontinuous frame, invalid clock or missing actor")
            transform = state.get_transform()
            location = transform.location
            forward = transform.get_forward_vector()
            velocity = state.get_velocity()
            # Reflect CARLA's left-handed Y axis into the right-handed PanAI frame.
            values = (location.x, -location.y, location.z, forward.x, -forward.y, forward.z,
                      velocity.x, -velocity.y, velocity.z, math.hypot(velocity.x, velocity.y, velocity.z))
            if not all(math.isfinite(value) for value in values):
                raise RuntimeError("CARLA returned non-finite vehicle state")
            samples.append((elapsed, frame, *values))
            previous = snapshot
    finally:
        if not actor.destroy():
            raise RuntimeError("CARLA could not destroy the job vehicle")
    return server_version, samples


def run_job(_backend, _device, request):
    payload, dt = parse_request(request)
    configured_port = os.environ.get("PANAI_CARLA_RPC_PORT", "")
    if not re.fullmatch(r"[0-9]{1,5}", configured_port) or not 1024 <= int(configured_port) <= 65535:
        raise ValueError("Set PANAI_CARLA_RPC_PORT to the dedicated local CARLA simulation port")
    port = int(configured_port)
    import carla

    # A Linux abstract socket releases the per-port claim when the worker exits.
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as lock:
        try:
            lock.bind(f"\0panai-carla-rpc-{port}")
        except OSError as error:
            raise RuntimeError("Could not reserve the dedicated CARLA simulation port for this job") from error
        version, samples = simulate(carla, port, payload, dt)

    trajectory = "carla-vehicle.csv"
    with Path(trajectory).open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("timeSeconds", "nativeFrame", "xM", "yM", "zM", "forwardX", "forwardY", "forwardZ",
                         "vxMps", "vyMps", "vzMps", "speedMps"))
        writer.writerows(samples)
    info = {"schema": "panai.carla-vehicle-trajectory.v1", "assetId": payload["assetId"],
            "frameId": payload["frameId"], "mapName": payload["mapName"], "blueprint": payload["blueprint"],
            "nativeVersion": version, "dtSeconds": dt, "sampleCount": len(samples),
            "firstNativeFrame": samples[0][1], "lastNativeFrame": samples[-1][1], "trajectory": trajectory}
    result = "carla-vehicle.json"
    Path(result).write_text(json.dumps(info, allow_nan=False) + "\n", encoding="utf-8")
    return {**info, "files": [request.name, trajectory, result]}
