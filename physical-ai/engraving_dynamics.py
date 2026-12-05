"""Offline inverse dynamics and cutting compliance for the reference 6R arm."""

import numpy as np
from scipy.interpolate import CubicSpline
from scipy.spatial.transform import Rotation

from epson_reference_tending import MAX_SPEED_DPS, forward

# Scenario values for six rigid links, including the spindle and cutter on J6.
# The C12 reference supplies the layout and joint-speed limits.
LINK_MASS_KG = np.array([12., 11., 8., 2., 1.5, 2.4])
LINK_INERTIA_KG_M2 = np.array([
    [.18, .16, .13], [.09, .38, .38], [.06, .30, .30],
    [.018, .022, .022], [.009, .010, .010], [.018, .030, .030],
])
JOINT_STIFFNESS_NM_RAD = np.array([38000., 48000., 36000., 12000., 10000., 7500.])
JOINT_TORQUE_LIMIT_NM = np.array([180., 180., 125., 38., 30., 18.])
SPINDLE_RPM = 18000
FLUTES = 2
SPECIFIC_CUTTING_FORCE_PA = 650e6
AXIAL_FORCE_RATIO = .30
SAMPLE_PERIOD_S = .005
PROFILE_TOLERANCE_M = .00020
GRAVITY_M_S2 = np.array([0., 0., -9.80665])


def inverse_dynamics(
    trajectory, speed_factor, effective_engagement_ratio=1.0, sample_period_s=SAMPLE_PERIOD_S
):
    frames = trajectory["frames"]
    times = np.array([f["timeS"] for f in frames]) / speed_factor
    angles = np.deg2rad([f["jointAnglesDeg"] for f in frames])
    spline = CubicSpline(times, angles, bc_type="clamped", axis=0)
    uniform_time = np.linspace(
        0., times[-1], int(np.ceil(times[-1] / sample_period_s)) + 1
    )
    time = np.unique(np.concatenate((uniform_time, times)))
    q, speed, acceleration = (spline(time, order) for order in range(3))
    poses = [forward(row) for row in q]
    points = np.asarray([p for p, _ in poses])
    wrist_rotations = [Rotation.from_quat([r[j].as_quat() for _, r in poses]) for j in range(6)]
    shoulder, elbow, wrist, flange, tcp = np.moveaxis(points, 1, 0)
    origins = np.stack((np.zeros_like(shoulder), shoulder, elbow, wrist, wrist, wrist), axis=1)
    axes = np.stack((
        np.broadcast_to([0., 0., 1.], shoulder.shape),
        wrist_rotations[0].apply([0., 1., 0.]),
        wrist_rotations[1].apply([0., 1., 0.]),
        wrist_rotations[2].apply([1., 0., 0.]),
        wrist_rotations[3].apply([0., 1., 0.]),
        wrist_rotations[4].apply([1., 0., 0.]),
    ), axis=1)
    centers = [shoulder*.5, (shoulder+elbow)*.5, (elbow+wrist)*.5,
               wrist, wrist, (flange+tcp)*.5]
    torque = np.zeros_like(q)
    gravity_torque = np.zeros_like(q)
    for j, (center, rotation) in enumerate(zip(centers, wrist_rotations, strict=True)):
        angular = axes[:, :j+1]
        linear = np.cross(angular, center[:, None]-origins[:, :j+1])
        joint_speed, joint_accel = speed[:, :j+1], acceleration[:, :j+1]
        angular_velocity = np.einsum("nji,nj->ni", angular, joint_speed)
        linear_accel = (np.einsum("nji,nj->ni", linear, joint_accel) +
                        np.einsum("nji,nj->ni", np.gradient(linear, time, axis=0, edge_order=2), joint_speed))
        angular_accel = (np.einsum("nji,nj->ni", angular, joint_accel) +
                         np.einsum("nji,nj->ni", np.gradient(angular, time, axis=0, edge_order=2), joint_speed))
        force = LINK_MASS_KG[j]*(linear_accel-GRAVITY_M_S2)
        moment = rotation.apply(LINK_INERTIA_KG_M2[j]*rotation.inv().apply(angular_accel))
        angular_momentum = rotation.apply(LINK_INERTIA_KG_M2[j]*rotation.inv().apply(angular_velocity))
        moment += np.cross(angular_velocity, angular_momentum)
        torque[:, :j+1] += np.einsum("nji,ni->nj", linear, force) + np.einsum("nji,ni->nj", angular, moment)
        gravity_torque[:, :j+1] += linear @ (-LINK_MASS_KG[j]*GRAVITY_M_S2)

    jacobian = np.cross(axes, tcp[:, None]-origins)
    normal = wrist_rotations[-1].apply([-1., 0., 0.])
    velocity = np.einsum("nji,nj->ni", jacobian, speed)
    tangent = velocity - np.sum(velocity*normal, axis=1)[:, None]*normal
    feed = np.linalg.norm(tangent, axis=1)
    engagement = np.maximum(0., -np.interp(time, times, [f["offsetM"] for f in frames]))
    chip = feed/(SPINDLE_RPM/60*FLUTES)
    force_n = SPECIFIC_CUTTING_FORCE_PA*effective_engagement_ratio*engagement*chip
    direction = tangent/np.maximum(feed, 1e-12)[:, None]
    force = force_n[:, None]*(AXIAL_FORCE_RATIO*normal-direction)
    tcp_moment = trajectory["cutterRadiusM"]*force_n[:, None]*normal
    cutting_torque = np.einsum("nji,ni->nj", jacobian, force)
    cutting_torque += np.einsum("nji,ni->nj", axes, tcp_moment)
    torque -= cutting_torque
    deflection = np.einsum("nji,nj->ni", jacobian, cutting_torque/JOINT_STIFFNESS_NM_RAD)
    normal_error = np.sum(deflection*normal, axis=1)
    full_depth = engagement >= trajectory["cutDepthM"] - 1e-7
    if not np.any(full_depth) or not np.isfinite(torque).all():
        raise ValueError("Reference trajectory must contain finite full-depth contact samples")
    torque_limit = np.abs(torque) > JOINT_TORQUE_LIMIT_NM
    speed_limit = np.rad2deg(np.abs(speed)) > MAX_SPEED_DPS
    profile_limit = full_depth & (np.abs(normal_error) > PROFILE_TOLERANCE_M)
    failed = np.any(torque_limit | speed_limit, axis=1) | profile_limit
    return {
        "stockRadiusM": trajectory["sphereRadiusM"], "speedFactor": speed_factor, "cycleS": float(time[-1]),
        "samplePeriodS": sample_period_s,
        "effectiveEngagementRatio": effective_engagement_ratio,
        "samples": len(time), "contactSamples": int(np.count_nonzero(engagement)),
        "peakJointTorqueNm": np.max(np.abs(torque), axis=0).tolist(),
        "peakJointRateDegS": np.rad2deg(np.max(np.abs(speed), axis=0)).tolist(),
        "peakCuttingForceN": float(np.linalg.norm(force, axis=1).max()),
        "peakDepthErrorM": float(np.max(np.abs(normal_error[full_depth]))),
        "torqueLimitSamplesByJoint": np.count_nonzero(torque_limit, axis=0).tolist(),
        "speedLimitSamplesByJoint": np.count_nonzero(speed_limit, axis=0).tolist(),
        "profileLimitSamples": int(np.count_nonzero(profile_limit)),
        "failedSamples": int(np.count_nonzero(failed)), "passed": not np.any(failed).item(),
        "trace": {
            "timeS": time.tolist(), "jointTorqueNm": torque.tolist(),
            "gravityTorqueNm": gravity_torque.tolist(), "cuttingTorqueNm": cutting_torque.tolist(),
            "idealCutDepthM": engagement.tolist(),
            "predictedCutDepthM": np.maximum(0., engagement-normal_error).tolist(),
        },
    }


def source_inputs(trajectory):
    return {
        "sphereRadiusM": trajectory["sphereRadiusM"],
        "cutterRadiusM": trajectory["cutterRadiusM"],
        "cutDepthM": trajectory["cutDepthM"],
        "frames": [
            {
                "timeS": frame["timeS"],
                "jointAnglesDeg": frame["jointAnglesDeg"],
                "offsetM": frame["offsetM"],
            }
            for frame in trajectory["frames"]
        ],
    }


def compare(trajectory):
    reference = trajectory()
    higher = trajectory(stock_radius=.28)
    return {
        "schema": "panai.engraving-inverse-dynamics.v1",
        "sourceTrajectory": source_inputs(reference),
        "higherCurvatureTrajectory": source_inputs(higher),
        "assumptions": {
            "linkMassKg": LINK_MASS_KG.tolist(), "linkInertiaKgM2": LINK_INERTIA_KG_M2.tolist(),
            "jointStiffnessNmRad": JOINT_STIFFNESS_NM_RAD.tolist(),
            "jointTorqueLimitNm": JOINT_TORQUE_LIMIT_NM.tolist(), "jointSpeedLimitDegS": MAX_SPEED_DPS.tolist(),
            "gravityMS2": GRAVITY_M_S2.tolist(), "specificCuttingForcePa": SPECIFIC_CUTTING_FORCE_PA,
            "axialForceRatio": AXIAL_FORCE_RATIO, "spindleRpm": SPINDLE_RPM, "flutes": FLUTES,
            "fullDepthProfileToleranceM": PROFILE_TOLERANCE_M, "maximumSamplePeriodS": SAMPLE_PERIOD_S,
        },
        "cases": {
            "reference": inverse_dynamics(reference, 1.0),
            "double feed": inverse_dynamics(reference, 2.0),
            "higher curvature": inverse_dynamics(higher, 1.0),
            "light engagement": inverse_dynamics(reference, 1.0, effective_engagement_ratio=.05),
        },
    }
