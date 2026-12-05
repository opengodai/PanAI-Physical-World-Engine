"""Generate the offline Chrono::Vehicle suspension replay used in the vehicle lab."""
import argparse
import json
import math
from pathlib import Path

import pychrono as ch
import pychrono.vehicle as veh


def simulate(mode, dt):
    speed = 0 if mode == "static" else 4
    car = veh.Sedan()
    car.SetContactMethod(ch.ChContactMethod_SMC)
    car.SetTireType(veh.TireModelType_TMEASY)
    car.SetInitPosition(ch.ChCoordsysd(ch.ChVector3d(-10, 0, .5), ch.QUNIT))
    car.SetInitFwdVel(speed)
    car.SetInitWheelAngVel([speed / .3266] * 4)
    car.Initialize()
    vehicle = car.GetVehicle()
    body = car.GetChassisBody()
    terrain = veh.RigidTerrain(car.GetSystem())
    material = ch.ChContactMaterialSMC()
    material.SetFriction(.9)
    terrain.AddPatch(material, ch.CSYSNORM, 60, 8)
    if mode in ("both", "left"):
        center_y, width = (0, 4) if mode == "both" else (1, 1.6)
        terrain.AddPatch(material, ch.ChCoordsysd(ch.ChVector3d(0, center_y, .035), ch.QUNIT), .6, width)
    terrain.Initialize()
    inputs = veh.DriverInputs()
    wheels = [(a, s) for a in (0, 1) for s in (veh.LEFT, veh.RIGHT)]
    frames = []
    for i in range(round(5 / dt) + 1):
        t = i * dt
        terrain.Synchronize(t)
        car.Synchronize(t, inputs, terrain)
        if i % round(.02 / dt) == 0:
            positions = [vehicle.GetSpindlePos(a, s) for a, s in wheels]
            loads = [vehicle.GetTire(a, s).ReportTireForce(terrain).force.z for a, s in wheels]
            frames.append(dict(timeS=round(t, 4), wheelLoadsN=loads,
                hubHeightM=[body.TransformPointParentToLocal(p).z for p in positions],
                frontXM=positions[0].x, rearXM=positions[2].x,
                speedMps=vehicle.GetSpeed(), pitchRad=body.GetRot().GetCardanAnglesXYZ().y,
                accelerationMps2=body.GetLinAcc().z))
        if i < round(5 / dt):
            terrain.Advance(dt)
            car.Advance(dt)
    return vehicle.GetMass(), frames


def build(dt):
    mass, static = simulate("static", dt)
    datum = static[-1]["hubHeightM"]
    runs = {}
    for mode in ("flat", "both", "left"):
        _, frames = simulate(mode, dt)
        for f in frames:
            f["travelMm"] = [1000*(z-base) for z, base in zip(f.pop("hubHeightM"), datum)]
        runs[mode] = frames
    weight_error = abs(sum(static[-1]["wheelLoadsN"]) / (mass*9.81) - 1)
    peaks = {}
    for mode, frames in runs.items():
        # Only the front axle crosses the raised patch during this window.
        window = [f for f in frames if -.25 <= f["frontXM"] <= .8 and f["rearXM"] < -.65]
        if not window:
            raise ValueError("front axle did not cross the obstacle")
        peaks[mode] = max(abs(f["wheelLoadsN"][0]-f["wheelLoadsN"][1]) for f in window)
        if any(not math.isfinite(v) for f in frames for value in f.values()
               for v in (value if isinstance(value, list) else [value])):
            raise ValueError("nonfinite trajectory")
    if weight_error > .02 or peaks["left"] < max(200, 4*peaks["both"], 4*peaks["flat"]):
        raise ValueError((weight_error, peaks))
    return dict(model="Chrono Sedan / TMeasy", massKg=mass, stepS=dt, sampleS=.02,
                wheelOrder=["FL","FR","RL","RR"], staticLoadsN=static[-1]["wheelLoadsN"],
                weightResidualFraction=weight_error, peakFrontDifferenceN=peaks, runs=runs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--step", type=float, choices=(.001, .0005), default=.001)
    args = parser.parse_args()
    data = build(args.step)
    with args.output.open("x") as stream:
        json.dump(data, stream, allow_nan=False, separators=(",", ":"))
    print(data["massKg"], data["weightResidualFraction"], data["peakFrontDifferenceN"])
