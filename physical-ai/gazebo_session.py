"""Line protocol for one live, project-scoped native Gazebo scene."""

import json
import os
from pathlib import Path
import runpy
import sys


PREFIX = "PANAI_SESSION "
MAX_LINE = 65536
MAX_STEP_BATCH = 120
MAX_STEPS = 12000


def emit(value):
    print(PREFIX + json.dumps(value, separators=(",", ":"), allow_nan=False), flush=True)


def main(request):
    root = Path(__file__).parent
    world = runpy.run_path(str(root / "physical_ai_world.py"))
    prepare = runpy.run_path(str(root / "physical_ai_gazebo_mesh.py"))["prepare_scene"]
    native = runpy.run_path(str(root / "physical_ai_gazebo_world.py"))
    config = json.loads(request.read_bytes(), object_pairs_hook=world["unique_object"])
    world["record"](config, ("collision",), ("imuBodyId", "imuEverySteps", "cameraEverySteps", "joints"))
    case = dict(config["collision"])
    case["scene"] = {**case["scene"], "steps": 1}
    if "actions" in case["scene"] or "refreshVelocitySteps" in case:
        raise ValueError("Submit session actions through step requests")
    collision_request = Path("gazebo-live-collision.json")
    collision_request.write_text(json.dumps(case, allow_nan=False), encoding="utf-8")
    scene, geometry, collider, _, _ = prepare(collision_request)
    dt, _, gravity, ground, bodies, _ = scene
    imu_body = config.get("imuBodyId")
    imu_stride, camera_stride = (config.get(name, default) for name, default in
                                  (("imuEverySteps", 1), ("cameraEverySteps", 0)))
    if imu_body is not None and (not isinstance(imu_body, str) or imu_body not in bodies):
        raise ValueError("The session IMU must bind to one dynamic body")
    if type(imu_stride) is not int or not 1 <= imu_stride <= 120 or type(camera_stride) is not int or not 0 <= camera_stride <= 12000:
        raise ValueError("Invalid session sensor sampling period")
    imu_samples = []
    joints = world["parse_joint_layout"](config.get("joints", []), bodies)
    revolute = {item["path"] for item in joints if item["type"] == "revolute"}
    velocity_joints = {item["path"] for item in joints if item["type"] == "revolute" and "drive" not in item}
    joint_samples = [] if joints else None
    initial, advance, close = native["open_scene"](
        dt, gravity, ground, bodies, world["body_state"], imu_body=imu_body,
        imu_samples=imu_samples, collision_mesh=collider, joints=joints, joint_samples=joint_samples)
    project = Path(os.environ["PANAI_PHYSICAL_AI_PROJECT_ROOT"]).resolve(strict=True)
    artifact = Path.cwd().relative_to(project).as_posix()
    step, last_imu_ns = 0, -1

    def state_at(step, bodies, readings=None):
        state = {"step": step, "timeSeconds": step * dt, "bodies": bodies}
        if readings is not None:
            state["joints"] = readings
        return state

    try:
        joint_initial = {name: {"positionRad": 0., "velocityRadS": 0.} for name in sorted(revolute)} if joints else None
        emit({"state": state_at(0, initial, joint_initial), "stepSeconds": dt, "geometry": geometry,
              "artifactDir": artifact, "imuBodyId": imu_body, "maxSteps": MAX_STEPS,
              "runtimeVersion": os.environ["PANAI_SESSION_RUNTIME_VERSION"]})
        while line := sys.stdin.buffer.readline(MAX_LINE + 1):
            if len(line) > MAX_LINE or not line.endswith(b"\n"):
                raise ValueError("Invalid session command framing")
            message = json.loads(line, object_pairs_hook=world["unique_object"])
            if message == {"close": True}:
                emit({"closed": True})
                return
            world["record"](message, ("steps", "actions"), ("jointActions",))
            count = message["steps"]
            if type(count) is not int or not 1 <= count <= min(MAX_STEP_BATCH, MAX_STEPS - step):
                raise ValueError("Session step interval exceeds its budget")
            first_step = step
            camera_steps = [i for i in range(step + 1, step + count + 1) if camera_stride and i % camera_stride == 0]
            if len(camera_steps) > 8:
                raise ValueError("A session interval can contain at most eight camera frames")
            _, _, _, _, _, actions = world["parse_scene"]({**case["scene"], "steps": count, "actions": message["actions"]})
            if joints and actions:
                raise ValueError("Control an articulated session through its joints")
            drives = world["parse_joint_actions"](message.get("jointActions", []), velocity_joints, count)
            zero_steps = {index for index, commands in actions.items() if any(not any(v) for v in commands.values())}
            frames = advance(count, actions, zero_steps, drives)
            step += count
            imu = []
            stop_ns = round(step * dt * 1_000_000_000)
            for stamp, orientation, angular, linear in sorted(imu_samples):
                if last_imu_ns < stamp <= stop_ns:
                    if round(stamp / (dt * 1_000_000_000)) % imu_stride == 0:
                        imu.append({"stampNs": stamp, "assetId": imu_body, "orientationXyzw": orientation,
                                    "specificForceMps2": linear, "angularVelocityRadS": angular})
                    last_imu_ns = stamp
            cameras = [state_at(i, frames[i - first_step - 1]) for i in camera_steps]
            emit({"state": state_at(step, frames[-1], joint_samples[-1] if joint_samples is not None else None),
                  "imu": imu, "cameraStates": cameras})
    finally:
        close()


if __name__ == "__main__":
    try:
        main(Path(sys.argv[1]))
    except (OSError, ValueError, RuntimeError, KeyError, TypeError) as error:
        emit({"error": str(error)})
        sys.exit(65)
