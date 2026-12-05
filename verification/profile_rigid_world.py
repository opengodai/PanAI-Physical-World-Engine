"""Measure the current production rigid-body iterator and JSONL archive stages."""
import argparse
import json
from pathlib import Path
import statistics
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "physical-ai"))
from world import parse_scene, chrono_frames, drake_frames


def measure(solver, count):
    size = [.4,.4,.2]
    scene = parse_scene({"schemaVersion":1,"dtSeconds":.002,"steps":600,
        "bodies":[{"id":f"box{i}","shape":"box","sizeM":size,"densityKgM3":500,
                   "positionM":[float(i%4),float(i//4),.1]} for i in range(count)]})
    started = time.perf_counter()
    frames = iter(solver("cpu", *scene))
    first = next(frames)
    setup = time.perf_counter()-started
    durations = dict(nativeAdvanceAndReadbackS=0., serializationS=0., archiveWriteS=0.)
    total = 0
    with tempfile.TemporaryFile(dir="/dev/shm") as output:
        for step in range(scene[1]+1):
            if step:
                tick=time.perf_counter()
                first=next(frames)
                durations["nativeAdvanceAndReadbackS"]+=time.perf_counter()-tick
            tick=time.perf_counter()
            payload=(json.dumps({"step":step,"timeSeconds":step*scene[0],"bodies":first},
                                separators=(",",":"),allow_nan=False)+"\n").encode()
            durations["serializationS"]+=time.perf_counter()-tick
            tick=time.perf_counter()
            output.write(payload)
            durations["archiveWriteS"]+=time.perf_counter()-tick
            total+=len(payload)
        tick=time.perf_counter()
        output.flush()
        durations["archiveWriteS"]+=time.perf_counter()-tick
    return dict(setupS=setup,elapsedS=time.perf_counter()-started,bytes=total,**durations)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("backend",choices=("chrono","drake"))
    p.add_argument("output",type=Path)
    a=p.parse_args()
    solver={"chrono":chrono_frames,"drake":drake_frames}[a.backend]
    result={}
    cold=measure(solver,1)
    for count in (1,4,16):
        runs=[measure(solver,count) for _ in range(5)]
        summary={k:statistics.median(r[k] for r in runs) for k in runs[0]}
        summary["maxElapsedS"]=max(r["elapsedS"] for r in runs)
        result[str(count)]={"median":summary,"runs":runs}
    with a.output.open("x") as f:
        json.dump({"backend":a.backend,"coldOneBody":cold,"warm":result},f,indent=2)
