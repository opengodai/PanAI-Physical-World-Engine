"""Plan-view swept-envelope example for a 104 m wind blade on two steerable carriers."""

import argparse
import json
import math
from pathlib import Path

import numpy as np

LENGTH = 104.0
SUPPORT_SPAN = 64.0
TURN_RADIUS = 76.0
ROAD_HALF_WIDTH = 14.0
# Assumed plan envelope. Stations run from the root toward the tip in metres.
SECTIONS = [
    (0, 3.8),
    (5, 3.8),
    (14, 4.9),
    (24, 5.3),
    (40, 4.45),
    (60, 3.15),
    (80, 1.9),
    (98, 0.8),
    (104, 0.12),
]


def route(s):
    arc = math.pi * TURN_RADIUS / 2
    if s < 0:
        return np.array([s, 0.0]), 0.0
    if s > arc:
        return np.array([TURN_RADIUS, TURN_RADIUS + s - arc]), math.pi / 2
    angle = s / TURN_RADIUS
    return TURN_RADIUS * np.array([math.sin(angle), 1 - math.cos(angle)]), angle


def road_distance(points):
    """Shortest distance to the straight/quarter-circle/straight centreline."""
    x, y = points.T
    incoming = np.hypot(np.maximum(x, 0), y)
    outgoing = np.hypot(x - TURN_RADIUS, np.minimum(y - TURN_RADIUS, 0))
    bend = np.where(
        (x >= 0) & (y <= TURN_RADIUS),
        abs(np.hypot(x, y - TURN_RADIUS) - TURN_RADIUS),
        np.inf,
    )
    return np.minimum(np.minimum(incoming, outgoing), bend)


def simulate(step):
    stations = np.linspace(0, LENGTH, math.ceil(LENGTH / step) + 1)
    widths = np.interp(stations, *zip(*SECTIONS, strict=True))
    # Sample material across the width as well as both edges (curved inside boundary).
    across = widths[:, None] * np.linspace(-0.5, 0.5, 9)
    travel = math.pi * TURN_RADIUS / 2 + LENGTH + 24
    poses = []
    for s in np.linspace(-12, travel - 12, math.ceil(travel / step) + 1):
        front, yaw = route(s)
        lo, hi = s - 2 * SUPPORT_SPAN, s
        for _ in range(36):
            mid = (lo + hi) / 2
            if np.linalg.norm(front - route(mid)[0]) > SUPPORT_SPAN:
                lo = mid
            else:
                hi = mid
        rear, rear_yaw = route((lo + hi) / 2)
        axis = (rear - front) / SUPPORT_SPAN
        if abs(np.linalg.norm(axis) - 1) > 1e-8:
            raise ValueError("Rigid support span not satisfied")
        side = np.array([-axis[1], axis[0]])
        center = front + stations[:, None] * axis
        grid = center[:, None, :] + across[:, :, None] * side
        positions = grid.reshape(-1, 2)
        distances = road_distance(positions)
        worst = int(distances.argmax())
        poses.append(
            {
                "frontStationM": float(s),
                "front": front.tolist(),
                "rear": rear.tolist(),
                "frontYaw": yaw,
                "rearYaw": rear_yaw,
                "bladeYaw": math.atan2(axis[1], axis[0]),
                "tip": center[-1].tolist(),
                "criticalPoint": positions[worst].tolist(),
                "criticalBladeStationM": float(stations[worst // across.shape[1]]),
                "clearanceM": float(ROAD_HALF_WIDTH - distances[worst]),
            }
        )
    return {
        "lengthM": LENGTH,
        "supportSpanM": SUPPORT_SPAN,
        "turnRadiusM": TURN_RADIUS,
        "roadHalfWidthM": ROAD_HALF_WIDTH,
        "bladeSectionsM": SECTIONS,
        "sampleStepM": step,
        "criticalPose": min(range(len(poses)), key=lambda i: poses[i]["clearanceM"]),
        "poses": poses,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--step", type=float, default=0.5, choices=(0.25, 0.5, 1.0))
    args = parser.parse_args()
    report = simulate(args.step)
    with args.output.open("x") as out:
        json.dump(report, out, allow_nan=False)
        out.write("\n")
    print(report["poses"][report["criticalPose"]])
