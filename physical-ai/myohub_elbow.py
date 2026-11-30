"""Native MyoHub elbow dynamics on a version-pinned MuJoCo model."""

from concurrent.futures import ThreadPoolExecutor
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import re
import runpy
import tempfile
from urllib.request import urlopen


MANIFEST = Path(__file__).with_name("myohub-elbow-assets.json")
MUSCLES = ("TRIlong", "TRIlat", "TRImed", "BIClong", "BICshort", "BRA")
JOINT = "r_elbow_flex"
ASSET_ENV = "PANAI_MYOHUB_ELBOW_MODEL_ROOT"
ASSET_LIMIT = 5_000_000
KINEMATICS = ("timeSeconds", "angleRad", "velocityRadS", "accelerationRadS2")


def checked_bytes(stream, digest):
    data = stream.read(ASSET_LIMIT + 1)
    if not data or len(data) > ASSET_LIMIT or hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("Pinned MyoHub elbow model files failed SHA-256 verification")
    return data


def load_model(root, manifest, mujoco):
    if not root.is_absolute() or not root.is_dir():
        raise ValueError(f"Set {ASSET_ENV} to the provisioned model directory")
    root = root.resolve(strict=True)
    assets = {}
    for relative, digest in manifest["sha256"].items():
        candidate = (root / relative).resolve(strict=True)
        if not candidate.is_relative_to(root) or not candidate.is_file():
            raise ValueError("MyoHub model assets must resolve inside the configured model directory")
        with candidate.open("rb") as stream:
            assets[Path(relative).name] = checked_bytes(stream, digest)
    model_xml = assets.pop(Path(manifest["model"]).name)
    assets.pop("LICENSE")
    # Give MuJoCo the verified bytes directly, including all static includes and mesh assets.
    return mujoco.MjModel.from_xml_string(model_xml.decode("utf-8"), assets=assets)


def fetch_model(destination, manifest):
    root_url = "https://raw.githubusercontent.com/MyoHub/myo_sim/" + manifest["commit"] + "/"
    destination = destination.absolute()
    with tempfile.TemporaryDirectory(prefix=".myohub-elbow-", dir=destination.parent) as work:
        stage = Path(work) / "assets"
        stage.mkdir()

        def fetch(item):
            name, digest = item
            path = stage / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with urlopen(root_url + name, timeout=12) as stream:
                contents = checked_bytes(stream, digest)
            path.write_bytes(contents)

        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(fetch, manifest["sha256"].items()))
        destination.mkdir()  # Exclusively reserve the path once all checks succeed.
        try:
            stage.replace(destination)
        except OSError:
            destination.rmdir()
            raise


def controls(values, scalar):
    if not isinstance(values, dict) or not values.keys() <= set(MUSCLES):
        raise ValueError("Controls and activations must name only the six MyoHub elbow muscles")
    return [scalar(values.get(name, 0.), 0., 1.) for name in MUSCLES]


def program(job, model, record, scalar):
    if type(job["sampleEverySteps"]) is not int or not 1 <= job["sampleEverySteps"] <= 1000:
        raise ValueError("sampleEverySteps must be an integer in [1, 1000]")
    raw = job["segments"]
    if not isinstance(raw, list) or not 1 <= len(raw) <= 64:
        raise ValueError("Provide 1 to 64 constant-control time segments")
    segments = []
    for segment in raw:
        record(segment, ("steps", "controls"), ("externalTorqueNm",))
        count = segment["steps"]
        if type(count) is not int or not 1 <= count <= 6000:
            raise ValueError("A segment needs an integer step count in [1, 6000]")
        segments.append((count, controls(segment["controls"], scalar),
                         scalar(segment.get("externalTorqueNm", 0.), -50., 50.)))
    steps = sum(count for count, _, _ in segments)
    if steps > 6000 or job["sampleEverySteps"] > steps:
        raise ValueError("Limit runs to 6000 native steps with a valid sampling stride")
    angle = scalar(job["initialAngleRad"], *map(float, model.jnt_range[0]))
    velocity = scalar(job.get("initialVelocityRadS", 0.), -10., 10.)
    return angle, velocity, segments


def frame_at(model, data, elapsed, segment, ids, inertia, np, mujoco):
    torque = float(data.qfrc_actuator[0])
    # Newer MuJoCo backends expose sparse actuator moments in DOF order.
    moments = np.zeros(model.nu)
    for idx in ids:
        start, count = int(data.moment_rowadr[idx]), int(data.moment_rownnz[idx])
        if count == 0:
            continue
        if count != 1 or int(data.moment_colind[start]) != 0:
            raise RuntimeError("The upstream elbow actuator must map to its single joint DOF")
        moments[idx] = data.actuator_moment[start]
    components = data.actuator_force * moments
    if not math.isclose(math.fsum(components), torque, abs_tol=1e-9, rel_tol=1e-9):
        raise RuntimeError("Native per-muscle moments do not close the joint torque sum")
    mujoco.mj_mulM(model, data, inertia, data.qacc)
    forcing = torque + data.qfrc_applied[0] + data.qfrc_passive[0] - data.qfrc_bias[0] + data.qfrc_constraint[0]
    residual = float(inertia[0] - forcing)
    if not math.isclose(float(inertia[0]), float(forcing), rel_tol=1e-8, abs_tol=1e-8):
        raise RuntimeError("Native elbow forces do not close the joint dynamics")
    return {"timeSeconds": elapsed, "segmentIndex": segment, "angleRad": float(data.qpos[0]),
            "velocityRadS": float(data.qvel[0]), "accelerationRadS2": float(data.qacc[0]),
            "muscleTorqueNm": torque, "externalTorqueNm": float(data.qfrc_applied[0]),
            "constraintTorqueNm": float(data.qfrc_constraint[0]), "balanceResidualNm": residual,
            "muscles": {name: {"control": float(data.ctrl[idx]), "activation": float(data.act[model.actuator_actadr[idx]]),
                               "tensionN": -float(data.actuator_force[idx]), "lengthM": float(data.actuator_length[idx]),
                               "torqueNm": float(components[idx])}
                        for name, idx in zip(MUSCLES, ids, strict=True)}}


def simulate(job, model, data, segments, ids, np, mujoco):
    frames, start = [], 0
    inertia = np.empty(model.nv)
    for index, (steps, command, applied) in enumerate(segments):
        data.ctrl[ids] = command
        data.qfrc_applied[0] = applied
        for step in range(steps):
            k = start + step
            if step == 0 or k % job["sampleEverySteps"] == 0:
                mujoco.mj_forward(model, data)
                frames.append(frame_at(model, data, k * model.opt.timestep, index, ids, inertia, np, mujoco))
            mujoco.mj_step(model, data)
            if (not np.isfinite(data.qpos).all() or not np.isfinite(data.qvel).all() or
                    not math.isclose(data.time, (k + 1) * model.opt.timestep, rel_tol=1e-9, abs_tol=1e-12)):
                raise RuntimeError("Native elbow dynamics reset or produced a nonfinite state")
        start += steps
    mujoco.mj_forward(model, data)
    frames.append(frame_at(model, data, start * model.opt.timestep, len(segments) - 1, ids, inertia, np, mujoco))
    return frames


def read_kinematics(raw, model, record, scalar):
    if not isinstance(raw, list) or not 2 <= len(raw) <= 128:
        raise ValueError("Provide 2 to 128 ordered elbow motion states")
    low, high = map(float, model.jnt_range[0])
    points = []
    for row in raw:
        record(row, ("timeSeconds", "angleRad", "velocityRadS", "accelerationRadS2"))
        points.append((scalar(row["timeSeconds"], 0., 30.), scalar(row["angleRad"], low, high),
                       scalar(row["velocityRadS"], -10., 10.), scalar(row["accelerationRadS2"], -200., 200.)))
    if points[0][0] != 0 or any(b[0] - a[0] < model.opt.timestep - 1e-12 for a, b in zip(points, points[1:])):
        raise ValueError("Motion must begin at zero with strictly increasing times at least one model step apart")
    if any(not low + 1e-9 < point[1] < high - 1e-9 for point in points):
        raise ValueError("Prescribed elbow angles must stay inside the hinge limits")
    return points


def sampled_waypoints(points, period, model, np):
    low, high = map(float, model.jnt_range[0])
    trajectory = []
    for left, right in zip(points, points[1:]):
        time_a, qa, va, aa = left
        time_b, qb, vb, ab = right
        duration = time_b - time_a
        q_delta = qb - qa - va * duration - aa * duration ** 2 / 2
        v_delta = (vb - va) * duration - aa * duration ** 2
        a_delta = (ab - aa) * duration ** 2
        # Use a normalized time variable to retain conditioning on short segments.
        angle = np.polynomial.Polynomial([qa, va * duration, aa * duration ** 2 / 2,
                                          10 * q_delta - 4 * v_delta + a_delta / 2,
                                          -15 * q_delta + 7 * v_delta - a_delta,
                                          6 * q_delta - 3 * v_delta + a_delta / 2])
        velocity, acceleration = angle.deriv() / duration, angle.deriv(2) / duration ** 2
        for curve, lower, upper in ((angle, low + 1e-9, high - 1e-9),
                                    (velocity, -10., 10.), (acceleration, -200., 200.)):
            # Check internal extrema as well as supplied points and output samples.
            extrema = [float(root.real) for root in curve.deriv().roots()
                       if abs(root.imag) < 1e-8 and 0 < root.real < 1]
            if any(not lower - 1e-10 <= curve(point) <= upper + 1e-10 for point in [0., *extrema, 1.]):
                raise ValueError("Interpolated elbow motion exceeds an angle, velocity or acceleration limit")
        count = max(1, math.ceil(duration / period - 1e-10))
        if len(trajectory) + count + 1 > 3001:
            raise ValueError("Limit inverse computations to 3001 output states")
        trajectory.append(left)
        for index in range(1, count):
            elapsed = index * period
            u = elapsed / duration
            trajectory.append((time_a + elapsed, float(angle(u)), float(velocity(u)), float(acceleration(u))))
    return [*trajectory, points[-1]]


def inverse_frames(model, points, muscle_setting, ids, np, mujoco, recorded=None):
    data = mujoco.MjData(model)
    frames = []
    inertia = np.empty(model.nv)
    for index, (elapsed, angle, velocity, acceleration) in enumerate(points):
        mujoco.mj_resetData(model, data)
        data.time, data.qpos[0], data.qvel[0], data.qacc[0] = elapsed, angle, velocity, acceleration
        excitation, activation = recorded[index] if recorded is not None else (muscle_setting, muscle_setting)
        data.ctrl[ids] = excitation
        data.act[model.actuator_actadr[ids]] = activation
        mujoco.mj_inverse(model, data)
        required = float(data.qfrc_inverse[0])
        mujoco.mj_forward(model, data)
        external = required - float(data.qfrc_actuator[0])
        data.qfrc_applied[0] = external
        mujoco.mj_forward(model, data)
        replay_error = float(data.qacc[0] - acceleration)
        if not math.isfinite(required) or abs(replay_error) > 1e-7 or not math.isfinite(replay_error):
            raise RuntimeError("Prescribed elbow acceleration failed native forward replay")
        row = frame_at(model, data, elapsed, 0, ids, inertia, np, mujoco)
        del row["segmentIndex"]
        row.update(requiredJointTorqueNm=required, prescribedAccelerationRadS2=acceleration,
                   accelerationReplayErrorRadS2=replay_error,
                   externalMechanicalPowerW=external * velocity)
        frames.append(row)
    return frames


def run_job(backend, _device, request):
    import mujoco
    import numpy as np

    world = runpy.run_path(str(Path(__file__).with_name("physical_ai_world.py")))
    record, scalar, unique = (world[key] for key in ("record", "scalar", "unique_object"))
    job = json.loads(request.read_bytes(), object_pairs_hook=unique)
    inverse = backend == "myohub-elbow-inverse"
    if inverse:
        record(job, ("schemaVersion", "elbowId"),
               ("samples", "waypoints", "samplePeriodSeconds", "activations", "forwardEvidence"))
    else:
        record(job, ("schemaVersion", "elbowId", "initialAngleRad", "sampleEverySteps", "segments"),
               ("initialVelocityRadS", "initialActivations"))
    if type(job["schemaVersion"]) is not int or job["schemaVersion"] != 1:
        raise ValueError("Expected an elbow protocol with schema version 1")
    if not isinstance(job["elbowId"], str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", job["elbowId"]):
        raise ValueError("Expected a stable elbow asset ID")
    manifest = json.loads(MANIFEST.read_bytes())
    model = load_model(Path(os.environ.get(ASSET_ENV, "")), manifest, mujoco)
    ids = [model.actuator(name).id for name in MUSCLES]
    if model.nq != 1 or model.nv != 1 or model.nu != 6 or model.na != 6 or model.joint(0).name != JOINT:
        raise ValueError("The pinned MyoHub model must have one elbow hinge and six activating actuators")
    if inverse:
        return run_inverse(job, model, ids, request, manifest, record, scalar, np, mujoco)
    angle, velocity, segments = program(job, model, record, scalar)
    data = mujoco.MjData(model)
    data.qpos[0], data.qvel[0] = angle, velocity
    data.act[model.actuator_actadr[ids]] = controls(job.get("initialActivations", {}), scalar)
    frames = simulate(job, model, data, segments, ids, np, mujoco)
    state, table, summary, source = ("elbow-state.jsonl", "elbow-joint.csv", "elbow-summary.json", "elbow-model-source.json")
    report = {"schema": "panai.myohub-elbow-result.v1", "elbowId": job["elbowId"], "joint": JOINT,
              "modelCommit": manifest["commit"], "mujocoVersion": mujoco.__version__,
              "timestepSeconds": model.opt.timestep, "sampleCount": len(frames), "stopSeconds": frames[-1]["timeSeconds"],
              "initialAngleRad": angle, "finalAngleRad": frames[-1]["angleRad"],
              "minimumSampledAngleRad": min(row["angleRad"] for row in frames),
              "maximumSampledAngleRad": max(row["angleRad"] for row in frames),
              "peakSampledMuscleTorqueNm": max(abs(row["muscleTorqueNm"]) for row in frames),
              "maximumSampledBalanceResidualNm": max(abs(row["balanceResidualNm"]) for row in frames),
              "muscleNames": list(MUSCLES)}
    kinematics_file = "elbow-kinematics.json"
    snapshot = {"schema": "panai.myohub-elbow-kinematics.v1", "elbowId": job["elbowId"],
                "model": model_identity(manifest, mujoco),
                "columns": [*KINEMATICS, "externalTorqueNm", "controls", "activations"],
                "muscleNames": list(MUSCLES), "frames": [
                    [*(row[key] for key in KINEMATICS), row["externalTorqueNm"],
                     [row["muscles"][name]["control"] for name in MUSCLES],
                     [row["muscles"][name]["activation"] for name in MUSCLES]] for row in frames]}
    Path(kinematics_file).write_text(json.dumps(snapshot, allow_nan=False, separators=(",", ":")), encoding="utf-8")
    result = write_outputs(request, state, table, summary, source, frames, report, manifest)
    result["files"].append(kinematics_file)
    return result


def model_identity(manifest, mujoco):
    return {"commit": manifest["commit"], "mujocoVersion": mujoco.__version__,
            "manifestSha256": hashlib.sha256(MANIFEST.read_bytes()).hexdigest()}


def replay_forward(job, model, ids, manifest, record, scalar, np, mujoco):
    evidence = record(job["forwardEvidence"], ("model", "muscleNames", "firstFrame", "sourceFrameCount",
                                              "sourceArtifactSha256", "frames"))
    if evidence["model"] != model_identity(manifest, mujoco) or evidence["muscleNames"] != list(MUSCLES):
        raise ValueError("Forward replay requires the exact same pinned model and MuJoCo version")
    rows = evidence["frames"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= 128:
        raise ValueError("A forward replay window must have 1 to 128 archived frames")
    first, count, digest = (evidence[key] for key in ("firstFrame", "sourceFrameCount", "sourceArtifactSha256"))
    if (type(first) is not int or type(count) is not int or not 0 <= first <= count - len(rows) or count > 6001 or
            not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest)):
        raise ValueError("Replay requires a valid source window and SHA-256 receipt")
    points, applied_torques, signals = [], [], []
    for row in rows:
        if not isinstance(row, list) or len(row) != 7:
            raise ValueError("Invalid archived elbow kinematics row")
        points.append((scalar(row[0], 0., 12.), *(scalar(value, -1e12, 1e12) for value in row[1:4])))
        applied_torques.append(scalar(row[4], -50., 50.))
        arrays = row[5:]
        if any(not isinstance(sequence, list) or len(sequence) != len(MUSCLES) for sequence in arrays):
            raise ValueError("Archived kinematics must contain six controls and six activations")
        signals.append([[scalar(value, 0., 1.) for value in sequence] for sequence in arrays])
    if any(right[0] <= left[0] for left, right in zip(points, points[1:])):
        raise ValueError("Archived elbow time must increase")
    frames = inverse_frames(model, points, None, ids, np, mujoco, recorded=signals)
    for frame, applied in zip(frames, applied_torques, strict=True):
        frame["archivedExternalTorqueNm"] = applied
        frame["externalTorqueDifferenceNm"] = frame["externalTorqueNm"] - applied
    return frames, {"firstSourceFrame": first, "sourceFrameCount": count, "sourceArtifactSha256": digest,
                    "maximumExternalTorqueDifferenceNm": max(abs(row["externalTorqueDifferenceNm"]) for row in frames)}


def run_inverse(job, model, ids, request, manifest, record, scalar, np, mujoco):
    replay = {}
    if "forwardEvidence" in job:
        if {"samples", "waypoints", "samplePeriodSeconds", "activations"} & job.keys():
            raise ValueError("Replay cannot override archived motion or muscle activation")
        frames, replay = replay_forward(job, model, ids, manifest, record, scalar, np, mujoco)
        mode = "forward-replay"
    else:
        sampled = "samples" in job
        if sampled == ("waypoints" in job) or sampled == ("samplePeriodSeconds" in job):
            raise ValueError("Provide explicit samples, or waypoints with a sample period")
        motion = read_kinematics(job["samples" if sampled else "waypoints"], model, record, scalar)
        if not sampled:
            motion = sampled_waypoints(motion, scalar(job["samplePeriodSeconds"], .002, .25), model, np)
        muscle_setting = controls(job.get("activations", {}), scalar)
        frames = inverse_frames(model, motion, muscle_setting, ids, np, mujoco)
        mode = "samples" if sampled else "quintic-waypoints"
    report = {"schema": "panai.myohub-elbow-inverse-result.v1", "elbowId": job["elbowId"], "joint": JOINT,
              "modelCommit": manifest["commit"], "mujocoVersion": mujoco.__version__,
              "motionMode": mode, "sampleCount": len(frames), "startSeconds": frames[0]["timeSeconds"],
              "stopSeconds": frames[-1]["timeSeconds"],
              "peakAbsoluteRequiredJointTorqueNm": max(abs(row["requiredJointTorqueNm"]) for row in frames),
              "peakAbsoluteExternalTorqueNm": max(abs(row["externalTorqueNm"]) for row in frames),
              "maximumAccelerationReplayErrorRadS2": max(abs(row["accelerationReplayErrorRadS2"]) for row in frames),
              **replay}
    return write_outputs(request, "elbow-inverse-state.jsonl", "elbow-inverse-joint.csv", "elbow-inverse-summary.json",
                         "elbow-model-source.json", frames, report, manifest)


def write_outputs(request, state, table, summary, source, frames, report, manifest):
    with Path(state).open("x", encoding="utf-8") as stream:
        for frame in frames:
            stream.write(json.dumps(frame, allow_nan=False, separators=(",", ":")) + "\n")
    fields = [field for field in frames[0] if field != "muscles"]
    with Path(table).open("x", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(frames)
    provenance = {"repository": "https://github.com/MyoHub/myo_sim", **manifest}
    Path(source).write_text(json.dumps(provenance, indent=2) + "\n", encoding="utf-8")
    Path(summary).write_text(json.dumps(report, allow_nan=False, indent=2) + "\n", encoding="utf-8")
    return {**report, "files": [request.name, state, table, summary, source]}


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Fetch the pinned MyoHub elbow data and verify its SHA-256 manifest")
    parser.add_argument("--fetch", metavar="NEW_DIRECTORY", required=True, type=Path)
    args = parser.parse_args()
    fetch_model(args.fetch, json.loads(MANIFEST.read_bytes()))
