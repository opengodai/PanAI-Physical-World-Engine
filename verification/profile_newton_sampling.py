"""Profile the current Newton batch worker for two output sampling intervals."""
import argparse
import hashlib
import gc
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
import time


def workload(every):
    return {"schemaVersion":1,"worlds":64,"episodes":1,"seed":47,
            "sampleEverySteps":every,"scene":{"schemaVersion":1,"steps":80,
                "dtSeconds":.01,"gravityMps2":0.,"ground":False,
                "bodies":[{"id":"driver","shape":"box","sizeM":[.2]*3,
                           "positionM":[-.4,0.,1.]},
                          {"id":"target","shape":"box","sizeM":[.2]*3,
                           "positionM":[0.,0.,1.]}]},
            "actionsByWorld":[{"world":i,"step":0,"body":"driver","setVelocityMps":[1.,0.,0.]}
                              for i in range(64) if i!=1]}


def worker(device, root):
    import newton
    import warp as wp
    # The worker loads the scene parser from its installed sibling.
    repo=Path(__file__).resolve().parents[1]
    source=root/"source"
    source.mkdir()
    for original,name in (("newton_batch.py","newton_batch.py"),("world.py","physical_ai_world.py")):
        (source/name).write_bytes((repo/"physical-ai"/original).read_bytes())
    sys.path.insert(0,str(source))
    from newton_batch import run_job

    last_final = None

    def one(every, number):
        nonlocal last_final
        directory=root/f"{every}-{number}"
        directory.mkdir()
        request=directory/"request.json"
        request.write_text(json.dumps(workload(every)))
        previous=Path.cwd()
        try:
            os.chdir(directory)
            began=time.perf_counter()
            receipt=run_job("newton-batch",device,request)
            wp.synchronize_device(device)
            total=time.perf_counter()-began
            trace=directory/"newton-batch-trajectories.jsonl"
            rows=[json.loads(line) for line in trace.read_text().splitlines()]
            assert len(rows)==1+80//every
            final=rows[-1]["worlds"]
            last_final = final
            assert final[0]["bodies"]["target"]["positionM"][0]>.05
            assert abs(final[1]["bodies"]["target"]["positionM"][0])<1e-6
            return {"elapsedS":total,"rolloutAndArchiveS":receipt["rolloutAndArchiveWallSeconds"],
                    "environmentSteps":receipt["environmentSteps"],"bytes":trace.stat().st_size,
                    "finalStateSha256":hashlib.sha256(json.dumps(final,sort_keys=True).encode()).hexdigest()}
        finally:
            os.chdir(previous)

    cold=one(10,0)
    print("cold complete",device,flush=True)
    gc.collect()
    cases={}
    for every in (1,10):
        runs=[]
        for i in range(5):
            runs.append(one(every,i+1))
            print("complete",device,every,i+1,flush=True)
            gc.collect()
        cases[str(every)]={"runs":runs,
                           "medianElapsedS":statistics.median(r["elapsedS"] for r in runs),
                           "maxElapsedS":max(r["elapsedS"] for r in runs),
                           "medianRolloutAndArchiveS":statistics.median(r["rolloutAndArchiveS"] for r in runs)}
    assert len({r["finalStateSha256"] for c in cases.values() for r in c["runs"]})==1
    return {"device":device,"newton":newton.__version__,"warp":wp.__version__,
            "cold":cold,"cases":cases,"matchingFinalStateAcrossSampling":True,
            "finalState":last_final,
            "pythonVersion":sys.version.split()[0],
            "sourceSha256":{name:hashlib.sha256((source/name).read_bytes()).hexdigest()
                            for name in ("newton_batch.py","physical_ai_world.py")}}


def monitor(device, root):
    output=root/"worker.json"
    argv=[sys.executable,"-u","-B",__file__,"--worker",device,str(root)]
    start=time.perf_counter()
    with (root/"worker.log").open("w") as log:
        process=subprocess.Popen(argv,stdout=log,stderr=subprocess.STDOUT)
        peak=None
        samples=0
        try:
            while process.poll() is None:
                if time.perf_counter()-start>60:
                    process.kill()
                    raise TimeoutError("Newton profile exceeded 60 s")
                if device.startswith("cuda"):
                    check=subprocess.run(["nvidia-smi","--query-compute-apps=pid,used_gpu_memory",
                                          "--format=csv,noheader,nounits"],capture_output=True,text=True,timeout=3)
                    for row in check.stdout.splitlines():
                        entries=row.split(",")
                        if len(entries)==2 and entries[0].strip()==str(process.pid) and entries[1].strip().isdigit():
                            value=int(entries[1])
                            peak=value if peak is None else max(peak,value)
                            samples+=1
                time.sleep(.1)
            if process.returncode:
                raise RuntimeError(f"worker exit {process.returncode}: " + (root/"worker.log").read_text()[-2000:])
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
    result=json.loads(output.read_text())
    result.update(processTotalS=time.perf_counter()-start,
                  sampledPeakProcessVramMiB=peak,vramSamples=samples)
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker",action="store_true")
    parser.add_argument("device",choices=("cpu","cuda:0"))
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    if args.worker:
        (args.output/"worker.json").write_text(json.dumps(worker(args.device,args.output),indent=2))
    else:
        with tempfile.TemporaryDirectory(dir="/dev/shm",prefix="panai-newton-profile-") as directory:
            result=monitor(args.device,Path(directory))
        with args.output.open("x") as stream:
            json.dump(result,stream,indent=2,allow_nan=False)
