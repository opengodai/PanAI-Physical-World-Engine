"""Analytic continuous collision reference for translating axis-aligned boxes.

Only fixed orientations and linear translation over one window are admitted.
"""
import argparse
import json
import math
from pathlib import Path
import sys


def swept_overlap(start_a, end_a, size_a, start_b, end_b, size_b):
    enter, leave = 0., 1.
    for a, ae, sa, b, be, sb in zip(start_a, end_a, size_a, start_b, end_b, size_b, strict=True):
        if not all(math.isfinite(v) for v in (a, ae, sa, b, be, sb)) or min(sa, sb) <= 0:
            raise ValueError("invalid axis-aligned box")
        offset = a-b
        velocity = (ae-a)-(be-b)
        radius = (sa+sb)/2
        if velocity == 0:
            if abs(offset) > radius:
                return None
            continue
        first, last = sorted(((-radius-offset)/velocity, (radius-offset)/velocity))
        enter, leave = max(enter, first), min(leave, last)
        if enter > leave:
            return None
    return enter, leave


def native_probe(backend, dt):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "physical-ai"))
    from world import parse_scene, chrono_frames, drake_frames

    scene = parse_scene({
        "schemaVersion": 1, "dtSeconds": dt, "steps": round(.02/dt),
        "gravityMps2": 0., "ground": False,
        "bodies": [
            {"id":"traveller","shape":"box","sizeM":[.02,.02,.02],
             "positionM":[-.1,0.,0.],"densityKgM3":500.},
            {"id":"thin","shape":"box","sizeM":[.01,.3,.3],
             "positionM":[0.,0.,0.],"densityKgM3":500.},
        ],
        "actions":[{"step":0,"body":"traveller","setVelocityMps":[20.,0.,0.]}],
    }, backend=backend)
    solver={"chrono":chrono_frames,"drake":drake_frames}[backend]
    frames=list(solver("cpu",*scene,friction_coefficient=.5))
    crossings=[]
    for i,(start,end) in enumerate(zip(frames,frames[1:])):
        a,b=start["traveller"],start["thin"]
        ae,be=end["traveller"],end["thin"]
        # Rotation changes invalidate a translating-box certificate.
        if any(abs(s["orientationXyzw"][j])>1e-6
               for s in (a,b,ae,be) for j in range(3)):
            continue
        args=(a["positionM"],ae["positionM"],[.02,.02,.02],
              b["positionM"],be["positionM"],[.01,.3,.3])
        interval=swept_overlap(*args)
        if interval is not None and interval[0]>0 and interval[1]<1:
            crossings.append({"step":i,"enterS":(i+interval[0])*dt,
                              "leaveS":(i+interval[1])*dt})
    return {"backend":backend,"stepS":dt,"frames":len(frames),
            "final":frames[-1],
            "maxThinDisplacementM":max(abs(f["thin"]["positionM"][0]) for f in frames),
            "unresolvedPassThrough": frames[-1]["traveller"]["positionM"][0] > frames[-1]["thin"]["positionM"][0] and abs(frames[-1]["traveller"]["linearVelocityMps"][0]-20)<1e-6,
            "interiorCrossingsOfAxisAlignedBoxes":crossings}


if __name__ == "__main__":
    thin = (.01, .3, .3)
    moving = (.02, .02, .02)
    obstacle = (0., 0., 0.)
    start, end = (-.1, 0., 0.), (.1, 0., 0.)
    assert swept_overlap(start, start, moving, obstacle, obstacle, thin) is None
    assert swept_overlap(end, end, moving, obstacle, obstacle, thin) is None
    hit = swept_overlap(start, end, moving, obstacle, obstacle, thin)
    assert all(math.isclose(a,b) for a,b in zip(hit,(.425,.575),strict=True))
    assert swept_overlap((-.1,.3,0.),(.1,.3,0.),moving, obstacle,obstacle,thin) is None
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend",choices=("chrono","drake"))
    args=parser.parse_args()
    print("continuous contact interval:", hit, "endpoint collision checks missed the crossing",file=sys.stderr)
    if args.backend:
        probes = [native_probe(args.backend, dt) for dt in (.01, .001, .00025)]
        print(json.dumps(probes))
        fine = probes[-1]
        if fine["unresolvedPassThrough"] or fine["maxThinDisplacementM"] <= 0:
            raise SystemExit("250 microsecond native contact regression failed")
