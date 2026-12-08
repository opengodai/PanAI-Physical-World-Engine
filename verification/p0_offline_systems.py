"""Verify IFC floor result mapping and real worker interruption of a coupled job."""

import argparse
from contextlib import contextmanager
from copy import deepcopy
import hashlib
import json
import math
import os
from pathlib import Path
import selectors
import signal
import subprocess
import time
from urllib.request import ProxyHandler, Request, build_opener
from platform_paths import physical_ai


REPO = Path(__file__).resolve().parents[1]
FIXTURE = physical_ai("coupled-process-example.json")
TERMINAL = {"succeeded", "failed", "blocked", "cancelled"}


def read_json(path):
    return json.loads(path.read_bytes())


def check_ifc(coarse, fine):
    import numpy as np

    receipts = [read_json(path/"result.json") for path in (coarse,fine)]
    fields = [read_json(path/"member-displacement.json") for path in (coarse,fine)]
    assert receipts[0]["sourceSha256"]==receipts[1]["sourceSha256"]
    assert receipts[0]["authoredBeamConnections"]==receipts[1]["authoredBeamConnections"]
    assert receipts[0]["columnTies"]==receipts[1]["columnTies"]
    assert fields[0].keys()==fields[1].keys() and len(fields[0])==receipts[0]["members"]
    for receipt in receipts:
        assert abs(receipt["equilibrium"]["forceBalanceErrorN"])<1e-3
        assert max(map(abs,receipt["equilibrium"]["momentBalanceErrorNm"]))<1e-3
    errors=[]
    for guid in fields[0]:
        a,b=(field[guid]["samples"] for field in fields)
        pa,pb=(np.asarray([s["worldPositionM"] for s in points]) for points in (a,b))
        assert np.allclose(pa[[0,-1]],pb[[0,-1]],rtol=0,atol=1e-9)
        assert fields[0][guid]["name"]==fields[1][guid]["name"]
        np.testing.assert_allclose(np.linalg.norm(pa[-1]-pa[0]),fields[0][guid]["referenceLengthM"],atol=1e-8,rtol=0)
        af,bf=(np.array([s["stationFraction"] for s in points]) for points in (a,b))
        au,bu=(np.array([s["verticalDisplacementM"] for s in points]) for points in (a,b))
        assert np.isfinite(au).all() and np.isfinite(bu).all()
        errors.append(float(np.max(np.abs(np.interp(af,bf,bu)-au))))
    peak=max(r["equilibrium"]["maximumAbsoluteDisplacementM"] for r in receipts)
    assert peak>0 and max(errors)/peak<.02
    return {"membersWithMappedResults":len(fields[0]),"coarseElements":receipts[0]["equilibrium"]["elements"],
            "fineElements":receipts[1]["equilibrium"]["elements"],"maximumCoarseFineDifferenceM":max(errors)}


def check_native_ifc(source, directory):
    import ifcopenshell
    import ifcopenshell.geom
    import numpy as np

    with source.open("rb") as stream:
        digest=hashlib.file_digest(stream,"sha256").hexdigest()
    fields=read_json(directory/"member-displacement.json")
    receipt=read_json(directory/"result.json")
    assert digest==receipt["sourceSha256"]
    model=ifcopenshell.open(str(source))
    members=[model.by_guid(guid) for guid in fields]
    assert all(e.is_a("IfcBeam") and fields[e.GlobalId]["name"]==e.Name for e in members)
    settings=ifcopenshell.geom.settings()
    settings.set("use-world-coords",True)
    settings.set("disable-opening-subtractions",True)
    iterator=ifcopenshell.geom.iterator(settings,model,4,include=members)
    assert iterator.initialize()
    covered=set()
    errors={}
    while True:
        shape=iterator.get()
        key=model.by_id(shape.id).GlobalId
        assert key in fields and key not in covered
        samples=fields[key]["samples"]
        start,end=np.array([samples[0]["worldPositionM"],samples[-1]["worldPositionM"]])
        length=np.linalg.norm(end-start)
        projection=(np.array(shape.geometry.verts).reshape(-1,3)-start) @ ((end-start)/length)
        errors[fields[key]["name"]]=float(max(abs(projection.min()),abs(projection.max()-length)))
        covered.add(key)
        if not iterator.next():
            break
    maximum_error=max(errors.values())
    assert covered==fields.keys() and maximum_error<1e-4, (
        len(covered), sorted(errors.items(),key=lambda item:item[1],reverse=True)[:5]
    )
    return {"nativeWorldGeometryReadbacks":len(covered),"maximumEndpointErrorM":float(maximum_error)}


@contextmanager
def server_at(engine, data, environment):
    with subprocess.Popen([engine,"serve","--host","127.0.0.1","--port","0","--data",data],
                          stdout=subprocess.PIPE,text=True,env=environment) as server:
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(server.stdout,selectors.EVENT_READ)
                if not selector.select(10):
                    raise RuntimeError("Workbench failed to publish its local address")
            banner=server.stdout.readline()
            if not banner.startswith("PanAI workbench: http://127.0.0.1:"):
                raise RuntimeError(f"Unexpected local server start: {banner!r}")
            base=banner.split()[-1]+"/api/v1"
            opener=build_opener(ProxyHandler({}))

            def api(path,body=None,method=None):
                contents=None if body is None else json.dumps(body).encode()
                request=Request(base+path,contents,{"Content-Type":"application/json"},method=method)
                with opener.open(request,timeout=5) as response:
                    return json.load(response)

            yield server.pid,api
        finally:
            server.terminate()
            try:
                server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait(timeout=5)


def descendants_of(pid, ancestor):
    while pid>1 and pid!=ancestor:
        stat=Path(f"/proc/{pid}/stat").read_text()
        pid=int(stat[stat.rindex(")")+2:].split()[1])
    return pid==ancestor


def interrupt_battery(pid, server_pid, run):
    # A pidfd prevents a recycled PID from becoming the signal target.
    handle=os.pidfd_open(pid)
    try:
        args=Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
        if not any(arg.endswith(b"/physical_ai_coupling_process.py") for arg in args):
            raise RuntimeError("Refused to signal a process other than a coupling worker")
        if not Path(f"/proc/{pid}/cwd").resolve().is_relative_to(run.resolve()):
            raise RuntimeError("Refused to signal a worker outside this verification run")
        if not descendants_of(pid,server_pid):
            raise RuntimeError("Refused to signal a worker outside the verification server")
        signal.pidfd_send_signal(handle,signal.SIGKILL)
    finally:
        os.close(handle)


def check_coupling(engine, directory, fmi_python, registry, battery_python):
    case=read_json(FIXTURE)
    environment={**os.environ,"PYTHONUNBUFFERED":"1","PYTHONDONTWRITEBYTECODE":"1",
                 "PANAI_COUPLED_WORLD_PYTHON":str(Path(os.sys.executable).absolute()),
                 "PANAI_FMI_PYTHON":str(fmi_python),"PANAI_FMI_REGISTRY":str(registry),
                 "PANAI_BATTERY_PYTHON":str(battery_python)}
    with server_at(engine,directory,environment) as (pid,api):
        project=api("/projects",{"name":"P0 offline coupled recovery"})["id"]
        project_dir=directory/"projects"/project
        world={
            "schemaVersion":1,"referenceFrame":{"type":"local-cartesian","origin":"p0-coupling"},
            "observations":[],
            "assets":[{"id":"controller-a","kind":"controller","label":"FMI controller"},
                      {"id":"battery-a","kind":"battery","label":"Simulated battery"},
                      {"id":"tank-a","kind":"tank","label":"Simulated water tank"}],
        }
        revision=api(f"/projects/{project}/world",{"baseRevision":None,"world":world},"PUT")["revision"]

        def submit(payload):
            return api("/jobs",{"projectId":project,"worldRevision":revision,"nodes":[
                {"id":"coupled","solver":"coupled-world","args":["--coupled-world-json",json.dumps(payload)]},
            ]})["id"]

        def finish(job,expected):
            deadline=time.monotonic()+50
            while time.monotonic()<deadline:
                state=api("/jobs/"+job)
                if state["state"] in TERMINAL:
                    node=state["nodes"][0]
                    assert state["state"]==expected,(state["state"],node.get("stderr","")[-1600:])
                    return node
                time.sleep(.08)
            raise RuntimeError(f"Hydraulic and battery job {job} failed to finish")

        baseline_id=submit(case)
        baseline=finish(baseline_id,"succeeded")
        baseline_dir=(project_dir/baseline["resultArtifact"]).parent
        failed_id=submit(case)
        clock=case["stepSeconds"]
        directory_hint=project_dir/"artifacts"/"physical-ai"
        deadline=time.monotonic()+30
        failure_dir=None
        while time.monotonic()<deadline:
            candidates=[p.parent for p in directory_hint.glob("*/coupled-world-recovery.json")
                        if p.parent!=baseline_dir]
            for candidate in candidates:
                state=read_json(candidate/"coupled-world-recovery.json")
                if 2*clock <= state["elapsedSeconds"] < case["steps"]*clock:
                    workers=read_json(candidate/"coupled-world-workers.json")
                    interrupt_battery(workers["storage"]["pid"],pid,candidate)
                    failure_dir=candidate
                    break
            if failure_dir is not None:
                break
            time.sleep(.015)
        if failure_dir is None:
            raise RuntimeError("No committed checkpoint was observed before the failure deadline")
        failed=finish(failed_id,"failed")
        recovered=failed["recovery"]
        failed_checkpoint=project_dir/failed["recoveryArtifact"]
        assert failed_checkpoint.parent==failure_dir
        assert hashlib.sha256(failed_checkpoint.read_bytes()).hexdigest()==recovered["sha256"]
        resume=deepcopy(case)
        boundary=recovered["elapsedSeconds"]
        assert 0<boundary<case["steps"]*clock and boundary%clock==0
        resume["steps"]-=boundary//clock
        resume["resumeFrom"]={"jobId":failed_id,"nodeId":"coupled","sha256":recovered["sha256"]}
        resume["participants"]["pump-tank"]["model"].pop("initial")
        resume["participants"]["pump-tank"]["forcing"][0]["steps"]=resume["steps"]
        recovered_id=submit(resume)
        continuation=finish(recovered_id,"succeeded")
        suffix_dir=(project_dir/continuation["resultArtifact"]).parent
        def trace(folder):
            return [json.loads(row) for row in (folder/"coupled-world-exchange.jsonl").read_text().splitlines()]
        expected=trace(baseline_dir)
        prefix=[row for row in trace(failure_dir) if row["stopSeconds"]<=boundary]
        suffix=trace(suffix_dir)
        assert prefix and suffix and prefix[-1]["stopSeconds"]==boundary and suffix[0]["startSeconds"]==boundary
        assert len(prefix)+len(suffix)==len(expected)
        for ref,actual in zip(expected,prefix+suffix,strict=True):
            compare(ref,actual)
        whole=read_json(baseline_dir/"coupled-world-accounts.json")
        resumed=read_json(suffix_dir/"coupled-world-accounts.json")
        assert whole["modelSha256"]==resumed["modelSha256"] and whole["stopSeconds"]==resumed["stopSeconds"]
        assert resumed["startSeconds"]==boundary
        baseline_checkpoint, resumed_checkpoint=(
            read_json(folder/"coupled-world-checkpoint.json") for folder in (baseline_dir,suffix_dir)
        )
        baseline_blob=baseline_checkpoint["participants"]["control"].pop("state")
        resumed_blob=resumed_checkpoint["participants"]["control"].pop("state")
        compare(baseline_checkpoint,resumed_checkpoint)
        for folder in (baseline_dir,suffix_dir):
            metrics=read_json(folder/"result.json")["metrics"]
            assert metrics["maximumWaterBalanceResidualM3"]<1e-8
            assert metrics["maximumElectricalBalanceResidualWh"]<1e-8
        return {"worldRevision":revision,"baselineJob":baseline_id,"failedJob":failed_id,"resumedJob":recovered_id,
                "resumeSecond":boundary,"comparedTransactions":len(expected),
                "opaqueFmuFinalStateByteIdentical":baseline_blob==resumed_blob,
                "terminalSecond":whole["stopSeconds"],"scenario":"offline FMI, battery and hydraulic tank"}


def compare(reference, actual):
    if isinstance(reference,dict):
        assert isinstance(actual,dict) and reference.keys()==actual.keys()
        for key in reference:
            compare(reference[key],actual[key])
    elif isinstance(reference,list):
        assert isinstance(actual,list) and len(reference)==len(actual)
        for a,b in zip(reference,actual,strict=True):
            compare(a,b)
    elif isinstance(reference,float):
        assert math.isclose(reference,actual,rel_tol=1e-8,abs_tol=1e-8),(reference,actual)
    else:
        assert reference==actual,(reference,actual)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ifc",type=Path)
    parser.add_argument("coarse",type=Path)
    parser.add_argument("fine",type=Path)
    parser.add_argument("engine",type=Path)
    parser.add_argument("fmi_python",type=Path)
    parser.add_argument("fmi_registry",type=Path)
    parser.add_argument("battery_python",type=Path)
    parser.add_argument("proof",type=Path)
    args=parser.parse_args()
    floor={**check_ifc(args.coarse,args.fine),**check_native_ifc(args.ifc,args.fine)}
    proof=args.proof.absolute()
    proof.mkdir()
    coupling=check_coupling(args.engine.resolve(strict=True),proof/"workbench",
                            args.fmi_python.absolute(),args.fmi_registry.resolve(strict=True),
                            args.battery_python.absolute())
    result={"ifcFloor":floor,"interruptedCoupling":coupling}
    (proof/"p0-acceptance.json").write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps(result))
