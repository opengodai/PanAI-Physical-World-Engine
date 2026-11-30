"""Submit native solvers over a real local HTTP connection and download the published field."""
import csv
import hashlib
import io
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
from urllib.error import HTTPError


def check_thermal_water(request, project_dir, world, revision):
    # One element with opposite fixed-temperature faces has an exact linear temperature field.
    (project_dir/"water-heat.case").write_text(
        "PANAI_CAE 1 SI\nmesh bar.mesh\nmetres-per-mesh-unit .001\nmaterial 1 2e9 0 7800\n"
        "displacement 1 x 0\ndisplacement 1 y 0\ndisplacement 1 z 0\n"
        "thermal 1 1 100 0\nreference-K 293.15\ntemperature 1 283.15\ntemperature 2 303.15\n")
    world["assets"].extend([
        {"id":"pond-a","kind":"pond","label":"Pond","position":[.05,.005,.005]},
        {"id":"tank-a","kind":"tank","label":"Supply tank"},
    ])
    saved=request("/projects/native/world",{"baseRevision":revision,"world":world},method="PUT")["revision"]
    pond={"schemaVersion":1,"waterBodyId":"pond-a","volumeM3":10,"initialOxygenMgL":2,"stepMinutes":15,
          "periods":[{"steps":1,"inflowM3PerHour":0,"inletOxygenMgL":8,"reaerationPerHour":1,
                      "oxygenDemandGPerHour":0}]}
    example=Path(__file__).resolve().parents[2]/"physical-ai"/"water-world-search-example.json"
    search=json.loads(example.read_bytes())
    del search["world"]["pond"]["saturationOxygenMgL"]
    transfer={"node":"pond-temperature","port":"samples","adapter":"freshwater-temperature-to-saturation",
              "parameters":{}}
    body={"projectId":"native","worldRevision":saved,"name":"Thermal water search","nodes":[
        {"id":"heat","solver":"multiphysics","args":["water-heat.case","artifacts/pond-heat"]},
        {"id":"pond-temperature","solver":"field-probe","dependsOn":["heat"],
         "fieldProbe":{"fromNode":"heat","field":"temperature","meshOrigin":"rod-test","assetIds":["pond-a"]}},
        {"id":"oxygen","solver":"water-oxygen","assetId":"pond-a","dependsOn":["pond-temperature"],
         "args":["--oxygen-json",json.dumps(pond)],"resultFrom":transfer},
        {"id":"search","solver":"water-world-search","assetBindings":{"tank":"tank-a","pond":"pond-a"},
         "dependsOn":["pond-temperature"],"args":["--water-world-search-json",json.dumps(search)],"resultFrom":transfer},
    ]}
    candidates=body["nodes"]
    candidates[1]["fieldProbe"]["field"]="displacement"
    try:
        request("/jobs",body)
    except HTTPError as error:
        assert error.code==400 and "requires a temperature probe" in error.read().decode()
    else:
        raise AssertionError("Displacement was accepted as water temperature")
    candidates[1]["fieldProbe"]["field"]="temperature"
    candidates[1]["fieldProbe"]["assetIds"]=["tip"]
    try:
        request("/jobs",body)
    except HTTPError as error:
        assert error.code==400 and "same water asset" in error.read().decode()
    else:
        raise AssertionError("An unrelated asset was accepted as the water temperature")
    candidates[1]["fieldProbe"]["assetIds"]=["pond-a"]
    pond["periods"][0]["saturationOxygenMgL"]=8
    candidates[2]["args"][1]=json.dumps(pond)
    try:
        request("/jobs",body)
    except HTTPError as error:
        assert error.code==400 and "Omit manually specified saturation" in error.read().decode()
    else:
        raise AssertionError("An explicit saturation value was silently overwritten")
    del pond["periods"][0]["saturationOxygenMgL"]
    candidates[2]["args"][1]=json.dumps(pond)
    job=request("/jobs",body)
    for _ in range(200):
        job=request("/jobs/"+job["id"])
        if job["state"] in {"succeeded","failed","cancelled","blocked"}: break
        time.sleep(.07)
    assert job["state"]=="succeeded", [(node["id"],node["stderr"][-800:]) for node in job["nodes"]]
    probe,oxygen,study=job["nodes"][1:]
    reference=oxygen["resultBinding"]
    evidence=reference["transfer"]
    assert math.isclose(evidence["temperatureK"],293.15,abs_tol=1e-8)
    assert math.isclose(evidence["saturationOxygenMgL"],9.09,abs_tol=.01)
    assert study["resultBinding"]==reference
    assert reference["sha256"]==probe["fieldProbeEvidence"]["outputSha256"]["field-samples.json"]
    oxygen_result=request("/projects/native/"+oxygen["resultArtifact"])["metrics"]
    saturation=evidence["saturationOxygenMgL"]
    expected=saturation+(2-saturation)*math.exp(-.25)
    assert math.isclose(oxygen_result["finalOxygenMgL"],expected,abs_tol=1e-10)
    study_dir=study["resultArtifact"].rsplit("/",1)[0]
    selected=request("/projects/native/"+study_dir+"/selected-world.json")
    assert selected["pond"]["saturationOxygenMgL"]==saturation
    print(json.dumps({"thermalWaterJob":job["id"],"temperatureK":evidence["temperatureK"],
                      "saturationMgL":saturation,"oxygenAfter15MinutesMgL":oxygen_result["finalOxygenMgL"],
                      "selectedScenario":study_dir+"/selected-world.json"}))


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
        def request(path,body=None,binary=False,method=None):
            req=Request(origin+"/api/v1"+path,data=json.dumps(body).encode() if body is not None else None,
                        headers={"Content-Type":"application/json"},method=method)
            with client.open(req,timeout=5) as response:
                return response.read() if binary else json.load(response)
        caps={s["id"]:s for s in request("/capabilities")["solvers"]}
        for name in ("nonlinear","contact","structural-dynamics","fatigue","fracture","multiphysics","field-probe"):
            assert caps[name]["available"] and caps[name]["command"]=="advanced-cae"
        project=request("/projects",{"id":"native","name":"Native CAE"})
        project_dir=root/"projects"/project["id"]
        example=Path(__file__).with_name("tension.case")
        shutil.copy2(example.parent.parent/"bar.mesh",project_dir/"bar.mesh")
        deck=example.read_text().replace("../bar.mesh","bar.mesh")
        (project_dir/"solid.case").write_text(deck)
        (project_dir/"fatigue.case").write_text(deck+"\nstress-life 1e9 -0.1\n")
        world_path="/projects/native/world"
        world={"schemaVersion":1,"referenceFrame":{"type":"local-cartesian","origin":"rod-test"},
               "assets":[{"id":"middle","kind":"sensor","label":"Midpoint","position":[.05,.005,.005]},
                         {"id":"outside","kind":"sensor","label":"Outside","position":[.12,.005,.005]},
                         {"id":"tip","kind":"sensor","label":"Tip","position":[.1,.005,.005]}],
               "observations":[]}
        revision=request(world_path,{"baseRevision":None,"world":world},method="PUT")["revision"]
        world["assets"][0]["position"][0]=.18
        current=request(world_path,{"baseRevision":revision,"world":world},method="PUT")["revision"]
        assert revision!=current
        field_probe={"id":"probes","solver":"field-probe","dependsOn":["stretch"],
                     "fieldProbe":{"fromNode":"stretch","field":"displacement","meshOrigin":"rod-test",
                                   "assetIds":["middle","outside"]}}
        body={"projectId":project["id"],"worldRevision":revision,"nodes":[
            {"id":"stretch","solver":"nonlinear","args":["solid.case","artifacts/stretch"]},
            {"id":"life","solver":"fatigue","dependsOn":["stretch"],"args":["fatigue.case","artifacts/life"]},
            field_probe]}
        field_probe["fieldProbe"]["meshOrigin"]="wrong-origin"
        try:
            request("/jobs",body)
        except HTTPError as error:
            assert error.code==400 and "same local metre origin" in error.read().decode()
        else:
            raise AssertionError("Field probe accepted mismatched origins")
        field_probe["fieldProbe"]["meshOrigin"]="rod-test"
        job=request("/jobs",body)
        deadline=time.monotonic()+25
        while time.monotonic()<deadline:
            job=request("/jobs/"+job["id"])
            if job["state"] in {"succeeded","failed","cancelled","blocked"}: break
            time.sleep(.07)
        assert job["state"]=="succeeded" and [n["exitCode"] for n in job["nodes"]]==[0,0,0],job["nodes"]
        report=request("/projects/native/artifacts/stretch/result.json")
        assert math.isclose(report["maxAbsDisplacementM"],.025,rel_tol=1e-7)
        field=request("/projects/native/artifacts/life/miner-damage.gf",binary=True)
        assert field==(project_dir/"artifacts/life/miner-damage.gf").read_bytes()
        node=job["nodes"][2]
        evidence=node["fieldProbeEvidence"]
        samples=request("/projects/native/"+node["samplesArtifact"],binary=True)
        rows=list(csv.DictReader(io.StringIO(samples.decode())))
        assert job["worldRevision"]==revision and evidence["points"][0]["positionM"]==[.05,.005,.005]
        assert evidence["outputSha256"]["samples.csv"]==hashlib.sha256(samples).hexdigest()
        source=request("/projects/native/"+evidence["source"]+"/displacement.gf",binary=True)
        assert evidence["sourceSha256"]["displacement.gf"]==hashlib.sha256(source).hexdigest()
        assert rows[0]["probeId"]=="middle" and rows[0]["status"]=="sampled"
        assert math.isclose(float(rows[0]["value0"]),.0125,rel_tol=1e-7)
        assert rows[1]["probeId"]=="outside" and rows[1]["status"]=="outside" and not rows[1]["value0"]
        if caps.get("water-oxygen",{}).get("available") and caps.get("water-world-search",{}).get("available"):
            check_thermal_water(request,project_dir,world,current)
        if len(sys.argv)==5:
            node,playwright,chromium=sys.argv[2:]
            subprocess.run([node,Path(__file__).with_name("check_workbench.mjs"),origin,playwright,chromium],
                           check=True,timeout=50)
        print(json.dumps({"job":job["id"],"state":job["state"],"solver":report["solver"],"tipM":report["maxAbsDisplacementM"],
                          "worldRevision":revision,"assetReadingM":float(rows[0]["value0"]),"outside":rows[1]["status"],
                          "fieldBytes":len(field),"endpoints":sorted(k for k,s in caps.items() if s["available"])}))
    finally:
        proc.terminate()
        try: proc.wait(timeout=4)
        except subprocess.TimeoutExpired: proc.kill(); proc.wait(timeout=4)


if __name__=="__main__":
    if folder := os.environ.get("PANAI_CAE_PROOF_DIR"):
        run(Path(sys.argv[1]).resolve(),Path(folder))
    else:
        with tempfile.TemporaryDirectory(prefix="panai-cae-http-") as folder:
            run(Path(sys.argv[1]).resolve(),Path(folder))
