"""Check static holding and downhill sliding on a planar incline."""
import argparse
import json
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "physical-ai"))
from world import parse_scene, chrono_frames, drake_frames


def run(backend):
    solver = {"chrono": chrono_frames, "drake": drake_frames}[backend]
    scene = parse_scene({"schemaVersion": 1, "dtSeconds": .002, "steps": 600,
                         "bodies": [{"id": "box", "shape": "box", "sizeM": [.4,.4,.2],
                                     "positionM": [0.,0.,.1], "densityKgM3": 500.}]})
    results = {}
    for degrees in (15, 35):
        theta = math.radians(degrees)
        frames = list(solver("cpu", *scene, friction_coefficient=.5, ground_slope_rad=theta))
        # Tangential coordinate downhill and normal coordinate above the plane.
        def project(v):
            return (-math.cos(theta)*v[0]-math.sin(theta)*v[2],
                    -math.sin(theta)*v[0]+math.cos(theta)*v[2])
        positions = [project(f["box"]["positionM"]) for f in frames]
        velocities = [project(f["box"]["linearVelocityMps"])[0] for f in frames]
        actual = (velocities[500]-velocities[250])/.5
        expected = max(0., 9.81*(math.sin(theta)-.5*math.cos(theta)))
        drift = positions[-1][0]-positions[0][0]
        passed = abs(actual-expected)<.5 if degrees==35 else abs(drift)<.025
        results[str(degrees)] = dict(expectedAccelerationMps2=expected, observedAccelerationMps2=actual,
                                     downhillTravelM=drift, passed=passed)
    return results


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("backend",choices=("chrono","drake"))
    args=parser.parse_args()
    data=run(args.backend)
    print(json.dumps(data))
    if not all(x["passed"] for x in data.values()):
        raise SystemExit(1)
