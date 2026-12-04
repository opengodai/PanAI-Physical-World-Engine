"""Solve an offline six-axis machine-tending reference trajectory."""

import argparse
import json
from itertools import pairwise
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

SHOULDER_OFFSET = 0.12
SHOULDER_Z = 0.45
UPPER = 0.61
FOREARM = 0.6706
FLANGE = 0.08
TOOL = 0.12
TCP_TO_PART_CENTER = 0.032
MAX_SPEED_DPS = np.array([200, 167, 200, 300, 360, 720])
PICK = np.array([0.76, -0.48, 0.46])
PLACE = np.array([0.82, 0.48, 0.46])
STEPS = (
    (0.0, PICK + [0, 0, 0.25], -28),
    (0.8, PICK, -28),
    (1.2, PICK, -28),
    (2.1, PICK + [0, 0, 0.29], -28),
    (3.4, PLACE + [0, 0, 0.29], 38),
    (4.3, PLACE, 38),
    (4.7, PLACE, 38),
    (5.4, PLACE + [0, 0, 0.28], 38),
    (6.6, PICK + [0, 0, 0.25], -28),
)


def rotation(axis, angle):
    return Rotation.from_euler(axis, angle)


def inverse(tcp, yaw, tilt):
    # Local +X is the tool axis. It points vertically down in the cell.
    goal = rotation("z", yaw) * rotation("y", np.pi / 2) * rotation("z", tilt)
    return inverse_pose(tcp, goal)


def inverse_pose(tcp, goal):
    """Solve the elbow-up branch for a specified TCP position and orientation."""
    wrist = tcp - goal.apply([FLANGE + TOOL, 0, 0])
    j1 = np.arctan2(wrist[1], wrist[0])
    x = np.hypot(*wrist[:2]) - SHOULDER_OFFSET
    z = wrist[2] - SHOULDER_Z
    elbow = (x * x + z * z - UPPER**2 - FOREARM**2) / (2 * UPPER * FOREARM)
    if abs(elbow) >= 1:
        raise ValueError("Requested wrist point is outside the modeled reach")
    j3 = np.arccos(elbow)
    j2 = -np.arctan2(z, x) - np.arctan2(
        FOREARM * np.sin(j3), UPPER + FOREARM * np.cos(j3)
    )
    arm = rotation("z", j1) * rotation("y", j2 + j3)
    wrist_angles = (arm.inv() * goal).as_euler("XYX")
    return np.r_[j1, j2, j3, wrist_angles], goal


def forward(joints):
    j1, j2, j3, j4, j5, j6 = joints
    base = rotation("z", j1)
    upper = base * rotation("y", j2)
    forearm = upper * rotation("y", j3)
    roll = forearm * rotation("x", j4)
    bend = roll * rotation("y", j5)
    end = bend * rotation("x", j6)
    shoulder = base.apply([SHOULDER_OFFSET, 0, SHOULDER_Z])
    elbow = shoulder + upper.apply([UPPER, 0, 0])
    wrist = elbow + forearm.apply([FOREARM, 0, 0])
    flange = wrist + end.apply([FLANGE, 0, 0])
    return [shoulder, elbow, wrist, flange, flange + end.apply([TOOL, 0, 0])], [
        base,
        upper,
        forearm,
        roll,
        bend,
        end,
    ]


def simulate():
    frames = []
    joints = []
    for now in np.linspace(0, STEPS[-1][0], 67):
        left, right = next((a, b) for a, b in pairwise(STEPS) if now <= b[0])
        u = (now - left[0]) / (right[0] - left[0])
        smooth = 10 * u**3 - 15 * u**4 + 6 * u**5
        tcp = left[1] + (right[1] - left[1]) * smooth
        yaw = np.deg2rad(left[2] + (right[2] - left[2]) * smooth)
        tilt = np.deg2rad(12) * np.sin(np.pi * smooth) ** 2 if left[0] == 2.1 else 0.0
        angles, goal = inverse(tcp, yaw, tilt)
        points, transforms = forward(angles)
        if (
            np.linalg.norm(points[-1] - tcp) > 1e-8
            or (transforms[-1].inv() * goal).magnitude() > 1e-8
        ):
            raise RuntimeError("Forward kinematics failed pose readback")
        joints.append(angles)
        if 1.2 <= now < 4.7:
            part = tcp + goal.apply([TCP_TO_PART_CENTER, 0, 0])
            part_pose = goal * rotation("y", -np.pi / 2)
        else:
            part = (PICK if now < 1.2 else PLACE) - [0, 0, TCP_TO_PART_CENTER]
            part_pose = rotation("z", np.deg2rad(-28 if now < 1.2 else 38))
        frames.append(
            {
                "timeS": float(now),
                "jointPointsM": [point.tolist() for point in points],
                "linkQuaternionsXyzw": [t.as_quat().tolist() for t in transforms],
                "partCenterM": part.tolist(),
                "partQuaternionXyzw": part_pose.as_quat().tolist(),
                "gripperClosed": bool(1.1 <= now < 4.7),
            }
        )
    continuous = np.rad2deg(np.unwrap(joints, axis=0))
    peak = np.max(np.abs(np.diff(continuous, axis=0)), axis=0) / 0.1
    if np.any(peak > MAX_SPEED_DPS):
        raise ValueError(
            f"Reference trajectory exceeds modeled joint speed bounds: {peak}"
        )
    for frame, angles in zip(frames, continuous, strict=True):
        frame["jointAnglesDeg"] = angles.tolist()
    return {
        "model": "PanAI 6R reference cell",
        "catalogReference": "Epson C12-C1401",
        "hypotheticalGripperAndPartKg": 2.4,
        "modeledPeakSpeedDegS": peak.tolist(),
        "publishedMaxSpeedDegS": MAX_SPEED_DPS.tolist(),
        "frames": frames,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    trace = simulate()
    with args.output.open("x") as stream:
        json.dump(trace, stream, indent=2)
        stream.write("\n")
