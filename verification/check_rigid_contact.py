"""Cross-backend box contact benchmark, using the production scene parser and adapters."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "physical-ai"))
from world import parse_scene, chrono_frames, drake_frames


def run(backend):
    solver = {"chrono": chrono_frames, "drake": drake_frames}[backend]
    results = {}
    for case in ("slide", "stack"):
        boxes = [{"id": "lower", "shape": "box", "sizeM": [.4, .4, .2],
                  "positionM": [0., 0., .1], "densityKgM3": 500.}]
        if case == "stack":
            boxes.append({**boxes[0], "id": "upper", "positionM": [0., 0., .3]})
        scene = {"schemaVersion": 1, "dtSeconds": .002, "steps": 600,
                 "gravityMps2": -9.81, "ground": True, "bodies": boxes,
                 "actions": [{"step": 100, "body": "lower", "setVelocityMps": [1., 0., 0.]}]
                 if case == "slide" else []}
        native = {}
        started = time.perf_counter()
        frames = list(solver("cpu", *parse_scene(scene), friction_coefficient=.5,
                             model_readback=native))
        elapsed = time.perf_counter()-started
        for box in boxes:
            mass = math.prod(box["sizeM"])*box["densityKgM3"]
            size = box["sizeM"]
            expected = [mass*(size[(i+1)%3]**2+size[(i+2)%3]**2)/12 for i in range(3)]
            actual = native[box["id"]]
            assert math.isclose(actual["massKg"],mass,rel_tol=1e-9)
            assert all(math.isclose(a,b,rel_tol=1e-9) for a,b in zip(actual["inertiaKgM2"],expected))
        end = frames[-1]
        ids = [box["id"] for box in boxes]
        for body in boxes:
            state = frames[0][body["id"]]
            assert max(abs(a-b) for a,b in zip(state["positionM"],body["positionM"])) < 1e-9
        travel = end["lower"]["positionM"][0] - frames[100]["lower"]["positionM"][0]
        # Analytic kinetic Coulomb friction stopping distance v²/(2 μ g).
        analytic = 1/(2*.5*9.81)
        def vertical_extent(state, size):
            x, y, z, w = state["orientationXyzw"]
            row = (2*(x*z-w*y), 2*(y*z+w*x), 1-2*(x*x+y*y))
            return sum(abs(r)*length for r,length in zip(row,size))/2
        penetration = max(max(0., vertical_extent(f["lower"],boxes[0]["sizeM"])-f["lower"]["positionM"][2]) for f in frames)
        drift = max(math.hypot(*end[i]["positionM"][:2]) for i in ids)
        gap = end["upper"]["positionM"][2]-end["lower"]["positionM"][2] if case == "stack" else None
        passed = penetration < .015 and (abs(travel-analytic) < .04 if case == "slide"
                  else drift < .02 and abs(gap-.2)<.02)
        results[case] = {"sceneSha256":hashlib.sha256(json.dumps(scene,sort_keys=True).encode()).hexdigest(),
                         "initial":frames[0], "final":end, "nativeModel":native, "runtimeS":elapsed,
                         "massKg":[math.prod(b["sizeM"])*b["densityKgM3"] for b in boxes],
                         "travelM":travel, "analyticStopM":analytic if case=="slide" else None,
                         "groundPenetrationM":penetration,"horizontalDriftM":drift,"stackGapM":gap,"passed":passed}
    return {"backend":backend,"friction":.5,"cases":results}


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("backend",choices=("chrono","drake"))
    p.add_argument("output",type=Path)
    a=p.parse_args()
    results=run(a.backend)
    with a.output.open("x") as f:
        json.dump(results,f,indent=2,allow_nan=False)
    print(json.dumps(results))
    if not all(c["passed"] for c in results["cases"].values()):
        raise SystemExit(1)
