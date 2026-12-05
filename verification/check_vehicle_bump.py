"""Independent seven-degree-of-freedom vertical ride comparison for Chrono Sedan."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.integrate import solve_ivp


def compare(data, mode):
    frames = data["runs"][mode]
    t = np.array([f["timeS"] for f in frames])
    # Chrono uses X forward, Y left, Z up. Positive pitch here raises the nose.
    ax = np.array([[f["frontXM"], f["rearXM"]] for f in frames])
    wheelbase = ax[0, 0] - ax[0, 1]
    mass = data["massKg"]
    static = np.array(data["staticLoadsN"])
    front_share = static[:2].sum() / static.sum()
    x = wheelbase * (np.array([1, 1, 0, 0]) - front_share)
    y = np.array([.8, -.8, .8, -.8])
    geometry = np.column_stack([np.ones(4), x, y])
    unsprung = 40.
    kg = mass - 4*unsprung
    inertia = [kg, kg*1.2**2, kg*.65**2]
    spring = np.array([31000, 31000, 33000, 33000])
    preload = mass * 9.81 * static / static.sum()
    active = np.array([mode != "flat", mode == "both"] * 2)

    def dynamics(now, state, observe=False):
        z, rate = state[:7], state[7:]
        front, rear = (np.interp(now, t, a) for a in ax.T)
        height = .035 * (np.abs([front, front, rear, rear]) <= .3) * active
        compression = z[3:] - geometry @ z[:3]
        spring_force = spring * compression + 2400 * (rate[3:] - geometry @ rate[:3])
        tire = np.maximum(0., preload + 200000*(height-z[3:]))
        body_acc = (geometry.T @ spring_force) / inertia
        if observe:
            return np.r_[tire, compression*1000, body_acc[0]]
        return np.r_[rate, body_acc, (tire-preload-spring_force)/unsprung]

    solution = solve_ivp(dynamics, (0, t[-1]), np.zeros(14), t_eval=t,
                         max_step=.004, rtol=1e-6, atol=1e-9)
    if not solution.success:
        raise RuntimeError(solution.message)
    reduced = np.array([dynamics(now, state, True) for now, state in zip(t, solution.y.T)])
    native = np.array([f["wheelLoadsN"]+f["travelMm"]+[f["accelerationMps2"]] for f in frames])
    window = (ax[:, 0] >= -.25) & (ax[:, 0] <= .8) & (ax[:, 1] < -.65)
    rmse = np.sqrt(np.mean((native[window]-reduced[window])**2, axis=0))
    difference = np.max(np.abs(reduced[window, 0]-reduced[window, 1]))
    return dict(frontLoadDifferenceN=float(difference), wheelLoadRmseN=rmse[:4].tolist(),
                travelRmseMm=rmse[4:8].tolist(), verticalAccelerationRmseMps2=rmse[8])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trajectory", type=Path)
    args = parser.parse_args()
    data = json.loads(args.trajectory.read_text())
    report = {mode: compare(data, mode) for mode in ("flat", "both", "left")}
    print(json.dumps(report, indent=2, allow_nan=False))
    for peaks in [data["peakFrontDifferenceN"], {k:v["frontLoadDifferenceN"] for k,v in report.items()}]:
        if not peaks["left"] > max(200, 4*peaks["flat"], 4*peaks["both"]):
            raise SystemExit("single-wheel asymmetric load check failed")
