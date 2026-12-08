"""Independent implicit network, conservation and real result-transfer tests."""
import argparse
import copy
import ctypes
import json
import math
import os
from pathlib import Path
import random
import runpy
import sys
import tempfile
import time
from platform_paths import physical_ai

REPO=Path(__file__).resolve().parents[1]

def reference(nodes,edges,dt):
    """Independent dense Gaussian elimination on absolute-temperature equations."""
    n=len(nodes)
    matrix=[[0.]*(n+1) for _ in nodes]
    for i,(c,t,ambient,g,power) in enumerate(nodes):
        matrix[i][i]=c/dt+g
        matrix[i][-1]=c/dt*t+g*ambient+power
    for a,b,g in edges:
        matrix[a][a]+=g;matrix[b][b]+=g
        matrix[a][b]-=g;matrix[b][a]-=g
    for k in range(n):
        j=max(range(k,n),key=lambda i:abs(matrix[i][k]))
        matrix[k],matrix[j]=matrix[j],matrix[k]
        for i in range(k+1,n):
            factor=matrix[i][k]/matrix[k][k]
            for col in range(k,n+1):matrix[i][col]-=factor*matrix[k][col]
    x=[0.]*n
    for i in range(n-1,-1,-1):
        x[i]=(matrix[i][-1]-math.fsum(matrix[i][j]*x[j] for j in range(i+1,n)))/matrix[i][i]
    return x

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("module_dir",type=Path);p.add_argument("--platform-dir",type=Path)
    p.add_argument("--evidence",type=Path)
    a=p.parse_args()
    directory=a.module_dir.resolve()
    platform=a.platform_dir.resolve() if a.platform_dir else None
    worker=runpy.run_path(str(directory/"physical_ai_thermal_network.py"))
    step=worker["native_step"]
    rng=random.Random(20261207)
    worst={"errorK":0.}
    for index in range(128):
        n=2+index%11
        nodes=[(rng.uniform(10000,100000),rng.uniform(285,315),295.,rng.uniform(0,10),rng.uniform(-30,50)) for _ in range(n)]
        edges=[(i,i+1,rng.uniform(1,100)) for i in range(n-1)]
        dt=rng.uniform(1,120)
        computed,residual=step(nodes,edges,dt)
        expected=reference(nodes,edges,dt)
        error=max(abs(x-y) for x,y in zip(computed,expected,strict=True))
        if error>worst["errorK"]:worst={"index":index,"errorK":error,"residualW":residual}
        assert error<1e-8
    # Independent continuous two-node analytic solution; implicit step
    # refinement must converge, with exactly conservative closed exchange.
    errors=[]
    for dt in (60,30,15,5):
        temps=[300.,310.]
        for _ in range(600//dt):
            temps,_=step([(41800.,temps[0],295.,0.,0.),(60000.,temps[1],295.,0.,0.)],[(0,1,100.)],dt)
        expected_diff=10*math.exp(-100*(1/41800+1/60000)*600)
        errors.append(abs((temps[1]-temps[0])-expected_diff))
        assert math.isclose(41800*temps[0]+60000*temps[1],41800*300+60000*310,rel_tol=1e-12,abs_tol=1e-5)
    assert all(x>y for x,y in zip(errors,errors[1:]))
    # Check status and unchanged caller outputs when input is rejected.
    lib=ctypes.CDLL(str(directory/"libpanai-thermal-exchange.so"))
    fn=lib.panai_thermal_network_step
    Node,Edge=worker["Node"],worker["Edge"]
    fn.argtypes=[ctypes.POINTER(Node),ctypes.c_size_t,ctypes.POINTER(Edge),ctypes.c_size_t,
                 ctypes.c_double,ctypes.POINTER(ctypes.c_double),ctypes.POINTER(ctypes.c_double)]
    fn.restype=ctypes.c_int
    valid=(Node*2)(Node(10000,300,295,0,0),Node(10000,305,295,0,0))
    for links,dt in ([(Edge(0,0,5),),60],[(Edge(0,1,5),Edge(1,0,5)),60],[(),0]):
        arr=(Edge*len(links))(*links);out=(ctypes.c_double*2)(-1,-1);res=ctypes.c_double(-1)
        assert fn(valid,2,arr,len(links),dt,out,ctypes.byref(res))!=0
        assert list(out)==[-1,-1] and res.value==-1
    job=json.loads(physical_ai("thermal-network-example.json").read_text())
    directory_path=Path.cwd()
    old_mode=os.environ.get("PANAI_THERMAL_EXCHANGE_MODE")
    adapter_rejections=0
    try:
        with tempfile.TemporaryDirectory(dir=directory) as tmp:
            os.chdir(tmp);request=Path("job.json")
            if platform:
                aux=runpy.run_path(str(directory/"physical_ai_auxiliary_heat.py"))
                rows=[[60.,100.,0.,0.,300.]]*4
                heater={"schemaVersion":1,"heaterId":"building-heater","stepSeconds":60,
                        "thermalEfficiency":.9,"ratedElectricalW":200.,"maximumDeliveryK":320.,
                        "availableAuxiliaryW":[100.]*4,"heatShortfall":{
                            "schema":"panai.thermal-shortfall.v1","bufferId":"buffer",
                            "startAt":"2026-12-07T00:00:00Z","durationSeconds":240,
                            "unservedDemandJ":24000.,"segments":rows}}
                request.write_text(json.dumps(heater))
                os.environ["PANAI_THERMAL_EXCHANGE_MODE"]="cpu"
                aux["run_job"]("auxiliary-heat","cpu",request)
                result=json.loads(Path("auxiliary-heat-result.json").read_text())
                adapter=runpy.run_path(str(platform/"panai_result_transfer.py"))["auxiliary_heat_to_network"]
                original=job
                job,transfer=adapter(result,job,{"heaterId":"building-heater","nodeId":"buffer"})
                for bad in ({**result,"heaterId":"wrong"},{**result,"mode":"rated-heater"},{**result,"startAt":"2026-12-08T00:00:00Z"}):
                    try:adapter(bad,original,{"heaterId":"building-heater","nodeId":"buffer"})
                    except ValueError:adapter_rejections+=1
                    else:raise AssertionError("Invalid coupling was accepted")
            request.write_text(json.dumps(job))
            output=worker["run_job"]("thermal-network","cpu",request)
            assert output["physicalState"]["clock"]["elapsedSeconds"]==240
            assert output["capacitySources"]["buffer"]=="material-geometry"
            assert output["physicalState"]["materials"]==job["physicalState"]["materials"]
            assert output["physicalState"]["geometry"]==job["physicalState"]["geometry"]
            maximum_balance=max(abs(w["energyResidualJ"]) for w in output["windows"])
            assert maximum_balance<1e-4
            if platform:
                assert math.isclose(math.fsum(w["transferredHeatJ"] for w in output["windows"]),transfer["transferredHeatJ"],abs_tol=1e-8)
                assert math.isclose(math.fsum(w["storageDeltaJ"] for w in output["windows"]),transfer["transferredHeatJ"],abs_tol=1e-4)
                sys.path.insert(0,str(platform))
                from panai_world_store import WorldStore
                project=Path("project")
                project.mkdir();(project/"project.json").write_text("{}")
                world={"schemaVersion":1,"referenceFrame":{"type":"local-cartesian","origin":"building"},
                       "assets":[{"id":name,"kind":"thermal-buffer","label":name} for name in ("buffer","room")],
                       "observations":[],"physicalState":job["physicalState"]}
                store=WorldStore(project)
                initial=store.update({"baseRevision":None,"world":world})
                final=copy.deepcopy(world);final["physicalState"]=output["physicalState"]
                published=store.update({"baseRevision":initial["revision"],"world":final})
                assert published["revision"]!=initial["revision"]
                assert store.read()["world"]["physicalState"]==output["physicalState"]
    finally:
        os.chdir(directory_path)
        if old_mode is None:os.environ.pop("PANAI_THERMAL_EXCHANGE_MODE",None)
        else:os.environ["PANAI_THERMAL_EXCHANGE_MODE"]=old_mode
    result={"independentCases":128,"worst":worst,"stepSizesSeconds":[60,30,15,5],
            "continuousSolutionErrorK":errors,"invalidNativeInputsRejected":3,
            "invalidCouplingInputsRejected":adapter_rejections,"worldStateClockAdvanced":True,
            "materialGeometryCapacityDerived":True,"maximumEnergyResidualJ":maximum_balance,
            "worldRevisionRoundTrip":bool(platform)}
    if a.evidence:a.evidence.write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps(result))

if __name__=="__main__":main()
