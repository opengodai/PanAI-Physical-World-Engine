"""Reduced-order static response of the Technion Pre-Pazy wind-tunnel wing."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np


SPAN_M = .55
CHORD_M = .10
AIR_DENSITY = 1.225
GRAVITY = 9.80665


def solve(downstream_force, rigidity):
    """Solve the discrete elastica in terms of segment rotation."""
    n = len(downstream_force)
    ds = SPAN_M/n
    differences = np.eye(n) - np.eye(n, k=-1)
    bending = rigidity/ds * (differences.T @ differences)
    # The first segment angle is sampled half a cell from the fixed root.
    bending[0, 0] += rigidity/ds
    rotation = np.zeros(n)
    for _ in range(20):
        residual = bending @ rotation - ds * downstream_force * np.cos(rotation)
        if np.linalg.norm(residual, ord=np.inf) <= 1e-10:
            span = np.r_[0., np.cumsum(ds*np.cos(rotation))]
            height = np.r_[0., np.cumsum(ds*np.sin(rotation))]
            return span, height, np.r_[0., rotation], float(np.max(np.abs(residual)))
        tangent = bending + np.diag(ds * downstream_force * np.sin(rotation))
        rotation -= np.linalg.solve(tangent, residual)
    raise RuntimeError("Wing equilibrium did not converge")


def rigidity_from_tip_loads(samples):
    """Estimate equivalent EI from the first loading sequence, up to 0.6 kg."""
    data = samples[1:5]
    if not np.allclose(data[:, 0], [0., .2, .4, .6]):
        raise ValueError("Unexpected Pre-Pazy bending-test input sequence")
    load = data[1:, 0]*GRAVITY
    deflection = data[0, 1]-data[1:, 1]
    compliance = (load @ deflection)/(load @ load)
    if not np.isfinite(compliance) or compliance <= 0:
        raise ValueError("Expected a finite positive bending compliance")
    return SPAN_M**3/(3*compliance)


def run(bending_file, wind_files, output, segments):
    rigidity = rigidity_from_tip_loads(np.loadtxt(bending_file))
    stations = (np.arange(segments)+.5)/segments
    load_weights = np.sqrt(1-stations**2)
    load_weights /= load_weights.sum()
    aspect_ratio = 2*SPAN_M/CHORD_M
    lift_slope = 2*np.pi/(1+2/aspect_ratio)
    shape_v, shape_z, shape_theta = [], [], []
    tests, predictions = [], []
    maximum_residual = 0.
    speeds = np.arange(0., 55.01, 1.)
    for incidence, source in zip((5., 7.), wind_files, strict=True):
        observations = np.loadtxt(source, ndmin=2)
        if observations.shape[1] != 3 or observations[0, 0] != 0 or not np.isfinite(observations).all():
            raise ValueError("Expected velocity, measured deflection and uncertainty")
        if np.any(np.diff(observations[:, 0]) < 0) or np.any(observations[:, 2] < 0):
            raise ValueError("Experimental velocities or uncertainty values are invalid")
        lift_coefficient = lift_slope * np.deg2rad(incidence)

        def equilibrium(velocity):
            lift = .5*AIR_DENSITY*velocity**2*(SPAN_M*CHORD_M)*lift_coefficient
            distributed = lift*load_weights
            tail_loads = np.cumsum(distributed[::-1])[::-1] - .5*distributed
            return solve(tail_loads, rigidity)

        for velocity, observed, error_bar in observations:
            _, height, _, residual = equilibrium(velocity)
            maximum_residual = max(maximum_residual, residual)
            tests.append((incidence, velocity, observed, error_bar, float(height[-1])))
        run_v, run_z, run_theta = [], [], []
        for velocity in speeds:
            span, height, angles, residual = equilibrium(velocity)
            maximum_residual = max(maximum_residual, residual)
            run_v.append(span)
            run_z.append(height)
            run_theta.append(angles)
        shape_v.append(run_v)
        shape_z.append(run_z)
        shape_theta.append(run_theta)
        predictions.append(run_z[-1][-1])

    metrics = np.asarray(tests)
    error = metrics[:,4]-metrics[:,2]
    selected = metrics[:,1] > 0
    report = {
        "model": "Pre-Pazy quasi-static reduced-order bending",
        "spanM": SPAN_M, "chordM": CHORD_M, "airfoil": "NACA 0018",
        "segments": segments, "equivalentEINm2": rigidity,
        "maxEquilibriumResidualNm": maximum_residual,
        "windObservationCount": int(np.count_nonzero(selected)),
        "windRmseM": float(np.sqrt(np.mean(error[selected]**2))),
        "windMaxAbsoluteErrorM": float(np.max(np.abs(error[selected]))),
        "predictedTipAt55MpsM": list(map(float, predictions)),
        "sourceSha256": {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                         for p in (bending_file, *wind_files)},
    }
    output.mkdir()
    (output/"report.json").write_text(json.dumps(report, indent=2)+"\n")
    np.savez_compressed(output/"equilibrium.npz", speeds_mps=speeds, span_m=shape_v,
                        deflection_m=shape_z, rotation_rad=shape_theta,
                        observations=metrics)
    print(json.dumps(report))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bending", type=Path, help="Technion skin-on bending measurements")
    parser.add_argument("wind_5", type=Path, help="Technion 5-degree wind-tunnel measurements")
    parser.add_argument("wind_7", type=Path, help="Technion 7-degree wind-tunnel measurements")
    parser.add_argument("output", type=Path, help="New output directory")
    parser.add_argument("--segments", type=int, default=80)
    args = parser.parse_args()
    if not 8 <= args.segments <= 256:
        parser.error("--segments must be between 8 and 256")
    run(args.bending, (args.wind_5,args.wind_7), args.output, args.segments)
