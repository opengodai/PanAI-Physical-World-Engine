"""Solve the offline path for one C12-inspired arm engraving PanAI."""

import argparse
import json
from pathlib import Path

import numpy as np
from epson_reference_tending import MAX_SPEED_DPS, forward, inverse

TOP = 0.56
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


def tool_path(strokes, initial, park=None):
    frames = []
    cuts = []
    current = np.asarray(initial)
    clock = 0.0

    def emit(position, time):
        frames.append((time, position.copy(), len(cuts)))

    def move(destination, cutting=False, plunge=False):
        nonlocal current, clock
        delta = destination - current
        distance = float(np.linalg.norm(delta))
        count = max(1, int(np.ceil(distance / 0.005)))
        duration = max(0.05, distance / (0.035 if cutting else 0.14))
        start = current
        for index in range(1, count + 1):
            position = start + delta * (index / count)
            if cutting:
                cuts.append([current[:2].tolist(), position[:2].tolist()])
            if plunge and index == count:
                cuts.append([position[:2].tolist()] * 2)
            emit(position, clock + duration * index / count)
            current = position
        clock += duration

    emit(current, clock)
    for stroke in strokes:
        path = [
            np.array([0.76 - 0.145 * v, -0.213 + 0.101 * u, TOP - DEPTH])
            for u, v in stroke
        ]
        if any(
            not lo + RADIUS < value < hi - RADIUS
            for p in path
            for value, (lo, hi) in zip(p[:2], BOUNDS, strict=True)
        ):
            raise ValueError("Cutter crosses a plate edge")
        move(path[0] + [0, 0, DEPTH + 0.032])
        move(path[0], plunge=True)
        for position in path[1:]:
            move(position, cutting=True)
        move(path[-1] + [0, 0, DEPTH + 0.032])
    if park is not None:
        move(park)
    return frames, cuts


def simulate():
    groups = [STROKES[:1], STROKES[1:3], STROKES[3:5], STROKES[5:7], STROKES[7:]]
    tracks = []
    for strokes in groups:
        u, v = strokes[0][0]
        initial = [0.76 - 0.145 * v, -0.213 + 0.101 * u, TOP + 0.032]
        track, segments = tool_path(strokes, initial)
        tracks.append(
            (
                np.array([t for t, _, _ in track]),
                np.stack([p for _, p, _ in track]),
                np.array([n for _, _, n in track]),
                segments,
            )
        )
    # Merge all event times, preserving every corner and plunge for each independent head.
    knots = np.unique(np.round(np.concatenate([t for t, _, _, _ in tracks]), 9))
    elapsed = knots[-1]
    cuts, frames = [], []
    consumed = [0] * len(tracks)
    # The arm brings the entire fixture down, follows the centroid, then lifts it clear.
    times = np.r_[
        np.linspace(-1, 0, 21)[:-1], knots, elapsed + np.linspace(0.05, 1, 20)
    ]
    for now in times:
        phase = float(np.clip(now, 0, elapsed))
        lift = max(-now, now - elapsed, 0) * 0.12
        tips = []
        per_head = []
        for i, (t, path, n, segments) in enumerate(tracks):
            tip = np.array([np.interp(phase, t, column) for column in path.T])
            tip[2] += lift
            tip[0] -= 0.28 * max(now - elapsed, 0)
            tips.append(tip)
            k = min(len(t) - 1, np.searchsorted(t, phase + 1e-8, side="right") - 1)
            count = int(n[k])
            cuts.extend(segments[consumed[i] : count])
            consumed[i] = count
            per_head.append(count)
        tips = np.array(tips)
        if np.min(np.diff(tips[:, 1])) <= 0.025:
            raise ValueError("Adjacent head clearance violated")
        center = np.mean(tips, axis=0) + [0, 0, 0.065]
        angles, target = inverse(center, 0.0, 0.0)
        points, rotations = forward(angles)
        if (
            np.linalg.norm(points[-1] - center) > 1e-8
            or (rotations[-1].inv() * target).magnitude() > 1e-8
        ):
            raise ValueError("Carrier tool pose mismatch")
        local = rotations[-1].inv().apply(tips - points[-2])
        if not np.allclose(
            rotations[-1].apply(local) + points[-2], tips, rtol=0, atol=1e-9
        ):
            raise ValueError("Mounted head positions do not reproduce the planned tips")
        frames.append(
            {
                "timeS": float(now + 1),
                "jointAnglesDeg": np.rad2deg(angles).tolist(),
                "jointPointsM": [p.tolist() for p in points],
                "linkQuaternionsXyzw": [r.as_quat().tolist() for r in rotations],
                "headTipsFlangeM": local.tolist(),
                "headCutCounts": per_head,
                "cutsCompleted": len(cuts),
            }
        )
    if consumed != [len(segments) for _, _, _, segments in tracks]:
        raise ValueError("Not all five toolpaths were consumed")
    serial, _ = tool_path(
        STROKES, [0.72, -0.24, TOP + 0.085], np.array([0.68, 0.26, TOP + 0.16])
    )
    angles = np.array([f["jointAnglesDeg"] for f in frames])
    times = np.array([f["timeS"] for f in frames])
    peak = np.max(np.abs(np.diff(angles, axis=0)) / np.diff(times)[:, None], axis=0)
    if np.any(peak > MAX_SPEED_DPS):
        raise ValueError(f"Modeled joint rates exceed their reference ceilings: {peak}")
    return {
        "operation": "engraving",
        "headLetters": list("PanAI"),
        "serialReferenceS": serial[-1][0],
        "parallelCycleS": frames[-1]["timeS"],
        "stockBoundsM": BOUNDS,
        "stockTopM": TOP,
        "cutDepthM": DEPTH,
        "cutterRadiusM": RADIUS,
        "cutsXYm": cuts,
        "peakJointRateDegS": peak.tolist(),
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
