"""Independent steady and transient one-dimensional building-envelope references."""
import argparse
import copy
import json
import math
import os
from pathlib import Path
import runpy
import tempfile
from platform_paths import physical_ai


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("module_dir",type=Path)
    parser.add_argument("--evidence",type=Path)
    args=parser.parse_args()
    directory=args.module_dir.resolve()
    evidence=args.evidence.resolve() if args.evidence else None
    repo=Path(__file__).resolve().parents[1]
    build=runpy.run_path(str(physical_ai("building_wall.py")))["build_wall"]
    worker=runpy.run_path(str(directory/"physical_ai_thermal_network.py"))
    case={"schemaVersion":1,"wallId":"civil-envelope","originUtc":"2026-01-01T00:00:00Z",
          "areaM2":12.,"initialK":293.,"stepSeconds":900,
          "insideFilmWm2K":8.,"outsideFilmWm2K":20.,
          "layers":[
              {"label":"masonry","thicknessM":.18,"densityKgM3":1800.,
               "specificHeatJkgK":850.,"thermalConductivityWmK":.8,"cells":8},
              {"label":"building insulation","thicknessM":.12,"densityKgM3":35.,
               "specificHeatJkgK":1400.,"thermalConductivityWmK":.04,"cells":6}],
          "weather":[{"indoorK":293.,"outdoorK":273.}]*12}
    # Exact steady series-resistance solution including both surface films.
    resistance=1/8+1/20+sum(l["thicknessM"]/l["thermalConductivityWmK"] for l in case["layers"])
    flux=20/resistance
    position=1/8
    temperatures=[]
    for layer in case["layers"]:
        r=layer["thicknessM"]/layer["cells"]/layer["thermalConductivityWmK"]
        for _ in range(layer["cells"]):
            temperatures.append(293.-flux*(position+r/2))
            position+=r
    job=build(case)
    for obj,t in zip(job["physicalState"]["objects"],temperatures,strict=True):
        obj["state"][0]["value"]=t
    cwd=Path.cwd()
    try:
        with tempfile.TemporaryDirectory(dir=directory) as tmp:
            os.chdir(tmp)
            request=Path("wall.json")
            request.write_text(json.dumps(job))
            out=worker["run_job"]("thermal-network","cpu",request)
            result=[next(s["value"] for s in o["state"] if s["quantity"]=="temperature")
                    for o in out["physicalState"]["objects"]]
            steady_error=max(abs(a-b) for a,b in zip(temperatures,result,strict=True))
            assert steady_error<1e-8
            measured_flux=job["nodes"][0]["ambientWPerK"]*(293-result[0])/case["areaM2"]
            assert abs(measured_flux-flux)<1e-8
            assert all(v=="material-geometry" for v in out["capacitySources"].values())
    finally:
        os.chdir(cwd)
    # Insulated homogeneous building wall, cosine temperature mode.
    # Compare cell-center finite-volume unknowns with a cell-average exact
    # solution. The mesh and time studies isolate spatial and temporal error.
    length=.2; conductivity=.8; density=1800.; cp=850.; end=240.
    alpha=conductivity/(density*cp)
    def transient(n,dt):
        dx=length/n
        sinc=math.sin(math.pi/(2*n))/(math.pi/(2*n))
        initial=[293.+5.*sinc*math.cos(math.pi*(i+.5)/n) for i in range(n)]
        vals=initial[:]
        capacity=density*cp*dx
        edges=[(i,i+1,conductivity/dx) for i in range(n-1)]
        for _ in range(round(end/dt)):
            vals,_=worker["native_step"]([(capacity,t,293.,0.,0.) for t in vals],edges,dt)
        decay=math.exp(-alpha*(math.pi/length)**2*end)
        exact=[293.+(t-293.)*decay for t in initial]
        discrete_decay=math.exp(-4*alpha/dx**2*math.sin(math.pi/(2*n))**2*end)
        discrete=[293.+(t-293.)*discrete_decay for t in initial]
        conserved=abs(math.fsum(capacity*t for t in vals)-math.fsum(capacity*t for t in initial))
        assert conserved<1e-4
        return {"cells":n,"stepSeconds":dt,
                "continuousErrorK":max(abs(a-b) for a,b in zip(vals,exact,strict=True)),
                "timeErrorK":max(abs(a-b) for a,b in zip(vals,discrete,strict=True)),
                "energyResidualJ":conserved}
    meshes=[transient(n,.25) for n in (8,16,32,64)]
    assert all(a["continuousErrorK"]>b["continuousErrorK"] for a,b in zip(meshes,meshes[1:]))
    time_steps=[transient(32,dt) for dt in (60.,30.,15.,5.)]
    assert all(a["timeErrorK"]>b["timeErrorK"] for a,b in zip(time_steps,time_steps[1:]))
    rejected=0
    for mutate in (lambda c:c["layers"][0].update(thermalConductivityWmK=0),
                   lambda c:c["layers"][0].update(cells=129),
                   lambda c:c["weather"][0].pop("outdoorK")):
        invalid=copy.deepcopy(case);mutate(invalid)
        try:build(invalid)
        except ValueError:rejected+=1
        else:raise AssertionError("Invalid civil wall accepted")
    data={"scope":"civil building wall; synthetic analytic references",
          "layeredWall":{"cells":14,"steadyMaxErrorK":steady_error,"analyticHeatFluxWm2":flux,
                         "solverHeatFluxWm2":measured_flux},
          "meshRefinement":meshes,"timeRefinement":time_steps,"invalidInputsRejected":rejected}
    if evidence:evidence.write_text(json.dumps(data,indent=2)+"\n")
    print(json.dumps(data))


if __name__=="__main__":
    main()
