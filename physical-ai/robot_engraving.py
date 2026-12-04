"""Solve the offline path for one C12-inspired arm engraving PanAI."""

import argparse
import json
from pathlib import Path

import numpy as np
from epson_reference_tending import MAX_SPEED_DPS, forward, inverse_pose
from scipy.spatial.transform import Rotation

TOP = 0.68
STOCK_RADIUS = 0.36
CENTER = np.array([0.69, 0.0, TOP - STOCK_RADIUS])
DEPTH = 0.0025
RADIUS = 0.006
BOUNDS = ((0.56, 0.82), (-0.28, 0.28))
STROKES = (
    ((0, 0), (0, 1), (0.53, 1), (0.71, 0.85), (0.71, 0.62), (0.53, 0.5), (0, 0.5)),
    (
        (1.52, 0.52),
        (1.35, 0.65),
        (1.13, 0.63),
        (1, 0.47),
        (1, 0.17),
        (1.13, 0.02),
        (1.33, 0.02),
        (1.52, 0.18),
    ),
    ((1.52, 0.64), (1.52, 0)),
    ((1.85, 0), (1.85, 0.64)),
    ((1.85, 0.42), (2.03, 0.64), (2.25, 0.64), (2.37, 0.49), (2.37, 0)),
    ((2.66, 0), (3.04, 1), (3.43, 0)),
    ((2.8, 0.37), (3.29, 0.37)),
    ((3.74, 1), (4.2, 1)),
    ((3.97, 1), (3.97, 0)),
    ((3.74, 0), (4.2, 0)),
)


def surface_pose(uv, offset):
    """Map developed metre coordinates to the spherical patch and its tangent frame."""
    latitude, longitude = (uv - CENTER[:2]) / STOCK_RADIUS
    sl, cl = np.sin(latitude), np.cos(latitude)
    sp, cp = np.sin(longitude), np.cos(longitude)
    normal = np.array([sl, cl * sp, cl * cp])
    tangent = np.array([0.0, cp, -sp])
    goal = Rotation.from_matrix(
        np.column_stack((-normal, tangent, np.cross(-normal, tangent)))
    )
    return CENTER + (STOCK_RADIUS + offset) * normal, normal, goal


def simulate():
    frames, contacts = [], []
    current = np.array([0.72, -0.24, 0.105])
    elapsed = 0.0

    def sample(param, time):
        uv, offset = param[:2], param[2]
        tip, normal, target = surface_pose(uv, offset)
        angles, _ = inverse_pose(tip, target)
        points, rotations = forward(angles)
        actual = rotations[-1].apply([1.0, 0.0, 0.0])
        position_error = np.linalg.norm(points[-1] - tip)
        if position_error > 1e-8 or (rotations[-1].inv() * target).magnitude() > 1e-8:
            raise ValueError("Forward kinematics did not reproduce the tool pose")
        if offset < 0:
            for value, (low, high) in zip(uv, BOUNDS, strict=True):
                if not low + RADIUS * 2 < value < high - RADIUS * 2:
                    raise ValueError("Contact too close to a stock edge")
            contacts.append([*uv.tolist(), *(points[-1] - RADIUS * actual).tolist()])
        frames.append(
            {
                "timeS": time,
                "jointAnglesDeg": np.rad2deg(angles).tolist(),
                "jointPointsM": [p.tolist() for p in points],
                "linkQuaternionsXyzw": [q.as_quat().tolist() for q in rotations],
                "cutsCompleted": len(contacts),
                "normal": normal.tolist(),
                "offsetM": float(offset),
                "tcpErrorM": float(position_error),
                "axisErrorDeg": float(
                    np.degrees(
                        np.arctan2(
                            np.linalg.norm(np.cross(actual, -normal)),
                            actual @ (-normal),
                        )
                    )
                ),
            }
        )

    def move(destination, feed):
        nonlocal current, elapsed
        delta = destination - current
        distance = np.linalg.norm(delta)
        if distance == 0:
            return
        # Quintic interpolation stops at stroke corners; peak normalized speed is 1.875.
        duration = 1.875 * distance / feed
        count = max(2, int(np.ceil(1.875 * distance / 0.001)))
        for index in range(1, count + 1):
            u = index / count
            blend = u**3 * (10 - 15 * u + 6 * u * u)
            sample(current + blend * delta, float(elapsed + u * duration))
        elapsed += duration
        current = destination

    sample(current, 0.0)
    for stroke in STROKES:
        path = [
            np.array([0.76 - 0.145 * v, -0.213 + 0.101 * u, -DEPTH]) for u, v in stroke
        ]
        move(path[0] + [0, 0, 0.035 + DEPTH], 0.14)
        move(path[0], 0.04)
        for point in path[1:]:
            move(point, 0.075)
        move(path[-1] + [0, 0, 0.035 + DEPTH], 0.04)
    move(np.array([0.59, 0.245, 0.14]), 0.14)
    times = np.array([f["timeS"] for f in frames])
    qs = np.rad2deg(
        np.unwrap(np.deg2rad([f["jointAnglesDeg"] for f in frames]), axis=0)
    )
    peaks = np.max(np.abs(np.diff(qs, axis=0)) / np.diff(times)[:, None], axis=0)
    if np.any(peaks > MAX_SPEED_DPS):
        raise ValueError(f"Reference joint speed exceeded: {peaks}")
    for frame, q in zip(frames, qs, strict=True):
        frame["jointAnglesDeg"] = q.tolist()
    return {
        "operation": "engraving",
        "surfaceModel": "spherical-cap",
        "stockBoundsM": BOUNDS,
        "stockTopM": TOP,
        "sphereCenterM": CENTER.tolist(),
        "sphereRadiusM": STOCK_RADIUS,
        "cutDepthM": DEPTH,
        "cutterRadiusM": RADIUS,
        "ballContacts": contacts,
        "peakJointRateDegS": peaks.tolist(),
        "frames": frames,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = simulate()
    with args.output.open("x") as file:
        json.dump(result, file, allow_nan=False)
        file.write("\n")
