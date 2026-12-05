"""Independently check the 6R engraving dynamics with Lagrange's equations."""

import argparse
import json
from pathlib import Path
import sys

import numpy as np
from scipy.interpolate import CubicSpline
from scipy.spatial.transform import Rotation

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "physical-ai"))
from engraving_dynamics import inverse_dynamics as production_inverse_dynamics


LINK_MASS_KG = np.array([12., 11., 8., 2., 1.5, 2.4])
LINK_INERTIA_KG_M2 = np.array([
    [.18, .16, .13], [.09, .38, .38], [.06, .30, .30],
    [.018, .022, .022], [.009, .010, .010], [.018, .030, .030],
])
GEOMETRY_M = {
    "shoulderOffset": .12,
    "shoulderZ": .45,
    "upperArm": .61,
    "forearm": .6706,
    "flange": .08,
    "tool": .12,
}
JOINT_NAMES = ["J1", "J2", "J3", "J4", "J5", "J6"]
GRAVITY_WORLD = np.array([0., 0., -9.80665])

# Numerical differentiation error budget, declared before inspecting comparisons.
MAX_RMSE_NM = .05
MAX_ABSOLUTE_ERROR_NM = .20
FINITE_DIFFERENCE_STEP_RAD = 2e-5
EXPECTED_CASES = {
    "reference": (30.65561667937943, 337.86218039282403, 3.5725174404428905, 4939, False),
    "double feed": (15.327808339689716, 675.26885609559, 7.145034880885781, 3873, False),
    "higher curvature": (30.65561667937943, 337.1613747944221, 3.6584804518242624, 5059, False),
    "light engagement": (30.65561667937943, 16.893109019641205, .17862587202214456, 0, True),
}


def independent_kinematics(q):
    """Build the serial chain directly from axis rotations and link dimensions."""
    base = Rotation.from_rotvec([0., 0., q[0]])
    upper = base * Rotation.from_rotvec([0., q[1], 0.])
    forearm = upper * Rotation.from_rotvec([0., q[2], 0.])
    roll = forearm * Rotation.from_rotvec([q[3], 0., 0.])
    bend = roll * Rotation.from_rotvec([0., q[4], 0.])
    end = bend * Rotation.from_rotvec([q[5], 0., 0.])

    g = GEOMETRY_M
    shoulder = base.apply([g["shoulderOffset"], 0., g["shoulderZ"]])
    elbow = shoulder + upper.apply([g["upperArm"], 0., 0.])
    wrist = elbow + forearm.apply([g["forearm"], 0., 0.])
    flange = wrist + end.apply([g["flange"], 0., 0.])
    tcp = flange + end.apply([g["tool"], 0., 0.])

    centers = np.array([
        shoulder * .5,
        (shoulder + elbow) * .5,
        (elbow + wrist) * .5,
        wrist,
        wrist,
        (flange + tcp) * .5,
    ])
    orientations = [base, upper, forearm, roll, bend, end]
    return centers, orientations, tcp


def mass_matrix(q):
    step = FINITE_DIFFERENCE_STEP_RAD
    centers, orientations, _ = independent_kinematics(q)
    linear_jacobians = np.empty((6, 3, 6))
    angular_jacobians = np.empty((6, 3, 6))
    for joint in range(6):
        delta = np.zeros(6)
        delta[joint] = step
        plus_centers, plus_rotations, _ = independent_kinematics(q + delta)
        minus_centers, minus_rotations, _ = independent_kinematics(q - delta)
        linear_jacobians[:, :, joint] = (plus_centers - minus_centers) / (2 * step)
        for body in range(6):
            relative = plus_rotations[body] * minus_rotations[body].inv()
            angular_jacobians[body, :, joint] = relative.as_rotvec() / (2 * step)

    matrix = np.zeros((6, 6))
    for body in range(6):
        rotation = orientations[body].as_matrix()
        inertia_world = rotation @ np.diag(LINK_INERTIA_KG_M2[body]) @ rotation.T
        linear = linear_jacobians[body]
        angular = angular_jacobians[body]
        matrix += LINK_MASS_KG[body] * linear.T @ linear
        matrix += angular.T @ inertia_world @ angular
    return matrix


def gravity_torque(q):
    step = FINITE_DIFFERENCE_STEP_RAD
    result = np.empty(6)

    def potential(position):
        centers, _, _ = independent_kinematics(position)
        return -sum(
            mass * float(GRAVITY_WORLD @ center)
            for mass, center in zip(LINK_MASS_KG, centers, strict=True)
        )

    for joint in range(6):
        delta = np.zeros(6)
        delta[joint] = step
        result[joint] = (potential(q + delta) - potential(q - delta)) / (2 * step)
    return result


def inverse_dynamics(q, dq, ddq, tcp_force, tcp_moment):
    """Evaluate M(q)ddq + C(q,dq) + grad(U) - J.T wrench."""
    step = FINITE_DIFFERENCE_STEP_RAD
    matrix = mass_matrix(q)
    derivatives = np.empty((6, 6, 6))
    for coordinate in range(6):
        delta = np.zeros(6)
        delta[coordinate] = step
        derivatives[coordinate] = (
            mass_matrix(q + delta) - mass_matrix(q - delta)
        ) / (2 * step)

    coriolis = np.zeros(6)
    for first in range(6):
        for second in range(6):
            for third in range(6):
                christoffel = .5 * (
                    derivatives[third, first, second]
                    + derivatives[second, first, third]
                    - derivatives[first, second, third]
                )
                coriolis[first] += christoffel * dq[second] * dq[third]

    _, _, tcp = independent_kinematics(q)
    tcp_linear_jacobian = np.empty((6, 3))
    tcp_angular_jacobian = np.empty((6, 3))
    for joint in range(6):
        delta = np.zeros(6)
        delta[joint] = step
        _, plus_orientations, plus_tcp = independent_kinematics(q + delta)
        _, minus_orientations, minus_tcp = independent_kinematics(q - delta)
        tcp_linear_jacobian[joint] = (plus_tcp - minus_tcp) / (2 * step)
        relative = plus_orientations[-1] * minus_orientations[-1].inv()
        tcp_angular_jacobian[joint] = relative.as_rotvec() / (2 * step)
    external_generalized = tcp_linear_jacobian @ tcp_force + tcp_angular_jacobian @ tcp_moment
    return matrix @ ddq + coriolis + gravity_torque(q) - external_generalized


def summarize_errors(reference, candidate, times):
    errors = np.asarray(candidate) - np.asarray(reference)
    axes = {}
    for joint, name in enumerate(JOINT_NAMES):
        absolute = np.abs(errors[:, joint])
        worst = int(np.argmax(absolute))
        axes[name] = {
            "rmseNm": float(np.sqrt(np.mean(errors[:, joint] ** 2))),
            "maxAbsoluteErrorNm": float(absolute[worst]),
            "worstTimeS": float(times[worst]),
            "worstReferenceNm": float(reference[worst][joint]),
            "worstCandidateNm": float(candidate[worst][joint]),
            "passed": bool(
                np.sqrt(np.mean(errors[:, joint] ** 2)) <= MAX_RMSE_NM
                and absolute[worst] <= MAX_ABSOLUTE_ERROR_NM
            ),
        }
    return axes


def reconstruct_inputs(source_trajectory, assumptions, speed_factor, times, effective_engagement_ratio=1.):
    frames = source_trajectory["frames"]
    source_times = np.asarray([frame["timeS"] for frame in frames]) / speed_factor
    source_positions = np.deg2rad([
        frame["jointAnglesDeg"] for frame in frames
    ])
    spline = CubicSpline(
        source_times, source_positions, bc_type="clamped", axis=0
    )
    q, dq, ddq = (spline(times, order) for order in range(3))
    offsets = np.asarray([frame["offsetM"] for frame in frames])
    engagement = np.maximum(
        0., -np.interp(times, source_times, offsets)
    )

    axes = np.empty((len(times), 6, 3))
    origins = np.empty((len(times), 6, 3))
    tcp = np.empty((len(times), 3))
    normals = np.empty((len(times), 3))
    for sample, position in enumerate(q):
        centers, orientations, tcp[sample] = independent_kinematics(position)
        shoulder = 2 * centers[0]
        elbow = 2 * centers[1] - shoulder
        wrist = 2 * centers[2] - elbow
        origins[sample] = np.array([
            [0., 0., 0.], shoulder, elbow, wrist, wrist, wrist
        ])
        axes[sample] = np.array([
            [0., 0., 1.],
            orientations[0].apply([0., 1., 0.]),
            orientations[1].apply([0., 1., 0.]),
            orientations[2].apply([1., 0., 0.]),
            orientations[3].apply([0., 1., 0.]),
            orientations[4].apply([1., 0., 0.]),
        ])
        normals[sample] = orientations[-1].apply([-1., 0., 0.])

    linear_jacobians = np.cross(axes, tcp[:, None, :] - origins)
    velocity = np.einsum("nji,nj->ni", linear_jacobians, dq)
    tangent = velocity - np.sum(velocity * normals, axis=1)[:, None] * normals
    feed = np.linalg.norm(tangent, axis=1)
    chip = feed / (assumptions["spindleRpm"] / 60 * assumptions["flutes"])
    cutting_force_magnitude = (
        assumptions["specificCuttingForcePa"]
        * effective_engagement_ratio
        * engagement
        * chip
    )
    direction = tangent / np.maximum(feed, 1e-12)[:, None]
    force = cutting_force_magnitude[:, None] * (
        assumptions["axialForceRatio"] * normals - direction
    )
    moment = (
        source_trajectory["cutterRadiusM"]
        * cutting_force_magnitude[:, None]
        * normals
    )
    return q, dq, ddq, force, moment


def nearest_samples(trace, count=25):
    indices = np.unique(np.linspace(0, len(trace["timeS"]) - 1, count).astype(int))
    return indices


def resampling_convergence(source_trajectory, assumptions):
    runs = {}
    for period in (.005, .0025, .00125):
        result = production_inverse_dynamics(
            source_trajectory, 1.0, sample_period_s=period
        )
        trace = result["trace"]
        times = np.asarray(trace["timeS"])
        q, dq, ddq, _, _ = reconstruct_inputs(
            source_trajectory, assumptions, 1.0, times
        )
        runs[period] = {
            "times": times,
            "torque": np.asarray(trace["jointTorqueNm"]),
            "depth": np.asarray(trace["predictedCutDepthM"]),
            "position": q,
            "velocity": dq,
            "acceleration": ddq,
            "result": result,
        }

    comparisons = []
    start_position = np.deg2rad(
        source_trajectory["frames"][0]["jointAnglesDeg"]
    )
    end_position = np.deg2rad(
        source_trajectory["frames"][-1]["jointAnglesDeg"]
    )
    for coarse_period, fine_period in ((.005, .0025), (.0025, .00125)):
        coarse, fine = runs[coarse_period], runs[fine_period]
        common_torque = np.column_stack([
            np.interp(coarse["times"], fine["times"], fine["torque"][:, joint])
            for joint in range(6)
        ])
        common_depth = np.interp(coarse["times"], fine["times"], fine["depth"])
        torque_difference = np.abs(coarse["torque"] - common_torque)
        depth_difference = np.abs(coarse["depth"] - common_depth)
        worst_index, worst_joint = np.unravel_index(
            np.argmax(torque_difference), torque_difference.shape
        )
        worst_time = float(coarse["times"][worst_index])
        probe_inputs = reconstruct_inputs(
            source_trajectory, assumptions, 1.0, np.array([worst_time])
        )
        independent_worst = inverse_dynamics(
            probe_inputs[0][0], probe_inputs[1][0], probe_inputs[2][0],
            probe_inputs[3][0], probe_inputs[4][0],
        )[worst_joint]
        fine_worst = float(np.interp(
            worst_time, fine["times"], fine["torque"][:, worst_joint]
        ))
        fine_index = int(np.argmin(np.abs(fine["times"] - worst_time)))
        fine_time = float(fine["times"][fine_index])
        fine_inputs = reconstruct_inputs(
            source_trajectory, assumptions, 1.0, np.array([fine_time])
        )
        independent_fine = inverse_dynamics(
            fine_inputs[0][0], fine_inputs[1][0], fine_inputs[2][0],
            fine_inputs[3][0], fine_inputs[4][0],
        )[worst_joint]
        endpoint_position_error = max(
            float(np.max(np.abs(coarse["position"][0] - start_position))),
            float(np.max(np.abs(coarse["position"][-1] - end_position))),
            float(np.max(np.abs(fine["position"][0] - start_position))),
            float(np.max(np.abs(fine["position"][-1] - end_position))),
        )
        endpoint_velocity = max(
            float(np.max(np.abs(coarse["velocity"][[0, -1]]))),
            float(np.max(np.abs(fine["velocity"][[0, -1]]))),
        )
        endpoint_acceleration = float(np.max(np.abs(
            coarse["acceleration"][[0, -1]] -
            fine["acceleration"][[0, -1]]
        )))
        comparisons.append({
            "coarsePeriodS": coarse_period,
            "finePeriodS": fine_period,
            "commonSampleCount": int(len(coarse["times"])),
            "maxTorqueDifferenceByJointNm": np.max(torque_difference, axis=0).tolist(),
            "maxTorqueDifferenceNm": float(np.max(torque_difference)),
            "maxPredictedDepthDifferenceM": float(np.max(depth_difference)),
            "worstJoint": JOINT_NAMES[worst_joint],
            "maxDifferenceTimeS": worst_time,
            "coarseTorqueAtWorstNm": float(coarse["torque"][worst_index, worst_joint]),
            "fineTorqueAtWorstNm": fine_worst,
            "independentTorqueAtWorstNm": float(independent_worst),
            "nearestFineTimeS": fine_time,
            "fineTorqueAtNearestSampleNm": float(
                fine["torque"][fine_index, worst_joint]
            ),
            "independentTorqueAtNearestFineSampleNm": float(independent_fine),
            "coarseReferenceErrorAtWorstNm": float(
                coarse["torque"][worst_index, worst_joint] - independent_worst
            ),
            "fineReferenceErrorAtWorstNm": fine_worst - float(independent_worst),
            "endpointPositionErrorRad": endpoint_position_error,
            "endpointVelocityRadS": endpoint_velocity,
            "endpointAccelerationDifferenceRadS2": endpoint_acceleration,
        })

    periods = {}
    for period, run in runs.items():
        times = run["times"]
        periods[f"{period * 1000:g}ms_step"] = {
            "requestedPeriodS": period,
            "actualPeriodS": float(times[1] - times[0]),
            "sampleCount": int(len(times)),
            "cycleS": float(times[-1]),
            "peakDepthErrorM": run["result"]["peakDepthErrorM"],
            "profileLimitSamples": run["result"]["profileLimitSamples"],
            "startTorqueNm": run["torque"][0].tolist(),
            "endTorqueNm": run["torque"][-1].tolist(),
        }
    return {"runs": periods, "comparisons": comparisons}


def run(source_path):
    document = json.loads(source_path.read_text())
    case_regressions = {}
    for name, expected in EXPECTED_CASES.items():
        case = document["cases"][name]
        cycle_s, peak_force_n, peak_depth_mm, profile_samples, passed = expected
        checks = {
            "cycleS": abs(case["cycleS"] - cycle_s) <= .000001,
            "peakCuttingForceN": abs(case["peakCuttingForceN"] - peak_force_n) <= .000001,
            "peakDepthErrorMm": abs(1000 * case["peakDepthErrorM"] - peak_depth_mm) <= .000001,
            "profileLimitSamples": case["profileLimitSamples"] == profile_samples,
            "physicalLimitStatus": case["passed"] is passed,
        }
        case_regressions[name] = {
            "cycleS": case["cycleS"],
            "sampleCount": case["samples"],
            "peakCuttingForceN": case["peakCuttingForceN"],
            "peakDepthErrorMm": 1000 * case["peakDepthErrorM"],
            "profileLimitSamples": case["profileLimitSamples"],
            "torqueLimitSamplesByJoint": case["torqueLimitSamplesByJoint"],
            "speedLimitSamplesByJoint": case["speedLimitSamplesByJoint"],
            "physicalLimitStatus": case["passed"],
            "checks": checks,
            "passed": all(checks.values()),
        }
    case = document["cases"]["reference"]
    trace = case["trace"]
    source_trajectory = document["sourceTrajectory"]
    assumptions = document["assumptions"]
    times = np.asarray(trace["timeS"])
    q, dq, ddq, forces, moments = reconstruct_inputs(
        source_trajectory, assumptions, 1.0, times
    )
    indices = nearest_samples(trace)
    measured = np.asarray(trace["jointTorqueNm"])
    independent = np.asarray([
        inverse_dynamics(q[i], dq[i], ddq[i], forces[i], moments[i])
        for i in indices
    ])
    errors = summarize_errors(measured[indices], independent, times[indices])

    static_rows = []
    static_indices = sorted(set([0, len(times) // 2, len(times) - 1]))
    recorded_gravity = np.asarray(trace["gravityTorqueNm"])
    static_wrench_rows = []
    for index in static_indices:
        expected = gravity_torque(q[index])
        actual = recorded_gravity[index]
        difference = expected - actual
        static_rows.append({
            "timeS": float(times[index]),
            "maxAbsoluteErrorNm": float(np.max(np.abs(difference))),
            "passed": bool(np.max(np.abs(difference)) <= MAX_ABSOLUTE_ERROR_NM),
        })
        force = np.array([20. + index % 7, -15., 35.])
        moment = np.array([1.2, -.7, .9])
        loaded = inverse_dynamics(
            q[index], np.zeros(6), np.zeros(6), force, moment
        )
        centers, orientations, tcp = independent_kinematics(q[index])
        axes = np.array([
            [0., 0., 1.],
            orientations[0].apply([0., 1., 0.]),
            orientations[1].apply([0., 1., 0.]),
            orientations[2].apply([1., 0., 0.]),
            orientations[3].apply([0., 1., 0.]),
            orientations[4].apply([1., 0., 0.]),
        ])
        shoulder = 2 * centers[0]
        elbow = 2 * centers[1] - shoulder
        wrist = 2 * centers[2] - elbow
        origins = np.array([[0., 0., 0.], shoulder, elbow, wrist, wrist, wrist])
        analytic_external = (
            np.cross(axes, tcp[None, :] - origins) @ force + axes @ moment
        )
        analytic_loaded = expected - analytic_external
        wrench_error = loaded - analytic_loaded
        static_wrench_rows.append({
            "timeS": float(times[index]),
            "maxAbsoluteErrorNm": float(np.max(np.abs(wrench_error))),
            "passed": bool(np.max(np.abs(wrench_error)) <= MAX_ABSOLUTE_ERROR_NM),
        })

    probe = int(indices[len(indices) // 2])
    force = np.array([20., -15., 35.])
    moment = np.array([1.2, -0.7, 0.9])
    nominal = inverse_dynamics(q[probe], np.zeros(6), np.zeros(6), force, moment)
    reversed_force = inverse_dynamics(q[probe], np.zeros(6), np.zeros(6), -force, moment)
    injection_delta = float(np.max(np.abs(nominal - reversed_force)))
    convergence = resampling_convergence(source_trajectory, assumptions)

    return {
        "schema": "panai.engraving-independent-dynamics-check.v1",
        "sourceSha256": __import__("hashlib").sha256(source_path.read_bytes()).hexdigest(),
        "referenceMethod": "independent FK plus finite-difference Lagrangian mass matrix",
        "referenceLimits": {
            "maxRmseNm": MAX_RMSE_NM,
            "maxAbsoluteErrorNm": MAX_ABSOLUTE_ERROR_NM,
            "finiteDifferenceStepRad": FINITE_DIFFERENCE_STEP_RAD,
        },
        "comparedSampleCount": int(len(indices)),
        "samples": [{"index": int(i), "timeS": float(times[i])} for i in indices],
        "perJoint": errors,
        "legacyFourCaseRegression": case_regressions,
        "staticGravityChecks": static_rows,
        "staticKnownWrenchChecks": static_wrench_rows,
        "forceSignInjection": {
            "maxTorqueChangeNm": injection_delta,
            "detected": injection_delta > MAX_ABSOLUTE_ERROR_NM,
        },
        "resamplingConvergence": convergence,
        "overallPassed": bool(
            all(axis["passed"] for axis in errors.values())
            and all(row["passed"] for row in case_regressions.values())
            and all(row["passed"] for row in static_rows)
            and all(row["passed"] for row in static_wrench_rows)
            and injection_delta > MAX_ABSOLUTE_ERROR_NM
            and convergence["comparisons"][-1]["maxTorqueDifferenceNm"]
            <= convergence["comparisons"][0]["maxTorqueDifferenceNm"]
        ),
        "fieldValidation": {
            "realMachineDataAvailable": False,
            "status": "not_run",
            "required": [
                "joint-side torque or calibrated motor current",
                "sensor location and calibration",
                "timestamped joint position and velocity",
                "tool, workpiece and contact-force metadata",
                "a held-out trajectory not used for parameter fitting",
            ],
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="dynamics JSON from --dynamics")
    parser.add_argument("output", type=Path, help="new JSON result path")
    args = parser.parse_args()
    result = run(args.source)
    with args.output.open("x") as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write("\n")
    if not result["overallPassed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
