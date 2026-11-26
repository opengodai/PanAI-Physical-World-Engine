"""Submit native solvers over a real local HTTP connection and download the published field."""
import json
import math
import os
from pathlib import Path
import re
import selectors
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.request import Request,build_opener,ProxyHandler


def run(engine, root):
    env=dict(os.environ,PYTHONUNBUFFERED="1")
    proc=subprocess.Popen([engine,"serve","--host","127.0.0.1","--port","0","--data",root],
                          env=env,stdout=subprocess.PIPE,text=True)
    try:
        with selectors.DefaultSelector() as sel:
            sel.register(proc.stdout,selectors.EVENT_READ)
            assert sel.select(10),"Service startup deadline"
        banner=proc.stdout.readline()
        origin=re.fullmatch(r"PanAI workbench: (http://127\.0\.0\.1:\d+)\s*",banner)[1]
        client=build_opener(ProxyHandler({}))
        def request(path,body=None,binary=False):
            req=Request(origin+"/api/v1"+path,data=json.dumps(body).encode() if body is not None else None,
                        headers={"Content-Type":"application/json"})
            with client.open(req,timeout=5) as response:
                return response.read() if binary else json.load(response)
        caps={s["id"]:s for s in request("/capabilities")["solvers"]}
        for name in ("nonlinear","contact","structural-dynamics","fatigue","fracture","multiphysics"):
            assert caps[name]["available"] and caps[name]["command"]=="advanced-cae"
        project=request("/projects",{"id":"native","name":"Native CAE"})
        project_dir=root/"projects"/project["id"]
        example=Path(__file__).with_name("tension.case")
        shutil.copy2(example.parent.parent/"bar.mesh",project_dir/"bar.mesh")
        deck=example.read_text().replace("../bar.mesh","bar.mesh")
        (project_dir/"solid.case").write_text(deck)
        (project_dir/"fatigue.case").write_text(deck+"\nstress-life 1e9 -0.1\n")
        job=request("/jobs",{"projectId":project["id"],"nodes":[
            {"id":"stretch","solver":"nonlinear","args":["solid.case","artifacts/stretch"]},
            {"id":"life","solver":"fatigue","dependsOn":["stretch"],"args":["fatigue.case","artifacts/life"]}]})
        deadline=time.monotonic()+25
        while time.monotonic()<deadline:
            job=request("/jobs/"+job["id"])
            if job["state"] in {"succeeded","failed","cancelled","blocked"}: break
            time.sleep(.07)
        assert job["state"]=="succeeded" and [n["exitCode"] for n in job["nodes"]]==[0,0],job["nodes"]
        report=request("/projects/native/artifacts/stretch/result.json")
        assert math.isclose(report["maxAbsDisplacementM"],.025,rel_tol=1e-7)
        field=request("/projects/native/artifacts/life/miner-damage.gf",binary=True)
        assert field==(project_dir/"artifacts/life/miner-damage.gf").read_bytes()
        if len(sys.argv)==5:
            node,playwright,chromium=sys.argv[2:]
            subprocess.run([node,Path(__file__).with_name("check_workbench.mjs"),origin,playwright,chromium],
                           check=True,timeout=50)
        print(json.dumps({"state":job["state"],"solver":report["solver"],"tipM":report["maxAbsDisplacementM"],
                          "fieldBytes":len(field),"endpoints":sorted(k for k,s in caps.items() if s["available"])}))
    finally:
        proc.terminate()
        try: proc.wait(timeout=4)
        except subprocess.TimeoutExpired: proc.kill(); proc.wait(timeout=4)


if __name__=="__main__":
    with tempfile.TemporaryDirectory(prefix="panai-cae-http-") as folder:
        run(Path(sys.argv[1]).resolve(),Path(folder))
