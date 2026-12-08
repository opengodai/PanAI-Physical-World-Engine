"""Civil wall strip model: analytic homogeneous baseline and synthetic bridge."""
import argparse
import copy
import csv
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
    build=runpy.run_path(str(physical_ai("building_thermal_bridge.py")))["build_bridge"]
    reference=runpy.run_path(str(Path(__file__).with_name("check_thermal_network.py")))["reference"]
    worker=runpy.run_path(str(directory/"physical_ai_thermal_network.py"))
    layer={"label":"building insulation","thicknessM":.2,"densityKgM3":35.,
           "specificHeatJkgK":1400.,"thermalConductivityWmK":.04,"cells":4}
    case={"schemaVersion":1,"wallId":"civil-wall-bridge","originUtc":"2026-01-01T00:00:00Z",
          "heightM":3.,"initialK":283.,"stepSeconds":900,
          "insideFilmWm2K":8.,"outsideFilmWm2K":20.,
          "strips":[{"widthM":.8,"layers":[layer]}, {"widthM":.2,"layers":[copy.deepcopy(layer)]}],
          "weather":[{"indoorK":293.,"outdoorK":273.}]*96}
    homogeneous=build(case)
    flux=20/(1/8+.2/.04+1/20)
    exact=[293-flux*(1/8+(i+.5)*.05/.04) for i in range(4)]
    for i,obj in enumerate(homogeneous["physicalState"]["objects"]):
        obj["state"][0]["value"]=exact[i%4]
    bridge_case=copy.deepcopy(case)
    bridge_case["strips"][1]["layers"][0].update(
        label="masonry junction",thermalConductivityWmK=.8,densityKgM3=1800.,specificHeatJkgK=850.)
    bridge=build(bridge_case)
    # Independently check the half-cell resistance for a lateral face.
    expected_lateral=.05*3/(.8/(2*.04)+.2/(2*.8))
    lateral=[e["conductanceWPerK"] for e in bridge["edges"]
             if e["sourceId"][:8]!=e["targetId"][:8]]
    assert len(lateral)==4 and all(math.isclose(g,expected_lateral,rel_tol=1e-12) for g in lateral)
    cwd=Path.cwd()
    try:
        with tempfile.TemporaryDirectory(dir=directory) as tmp:
            os.chdir(tmp);request=Path("job.json")
            def execute(job):
                request.write_text(json.dumps(job,allow_nan=False))
                return worker["run_job"]("thermal-network","cpu",request)
            out=execute(homogeneous)
            homogeneous_t=[next(s["value"] for s in o["state"] if s["quantity"]=="temperature")
                           for o in out["physicalState"]["objects"]]
            uniform_error=max(abs(t-exact[i%4]) for i,t in enumerate(homogeneous_t))
            assert uniform_error<1e-8
            out=execute(bridge)
            rows=list(csv.DictReader(Path("thermal-network-state.csv").open()))
            ids=[node["id"] for node in bridge["nodes"]]
            idx={name:i for i,name in enumerate(ids)}
            edges=[(idx[e["sourceId"]],idx[e["targetId"]],e["conductanceWPerK"]) for e in bridge["edges"]]
            materials={m["id"]:m for m in bridge["physicalState"]["materials"]}
            geometries={g["id"]:g for g in bridge["physicalState"]["geometry"]}
            capacities=[]
            for obj in bridge["physicalState"]["objects"]:
                material=materials[obj["materialId"]]
                capacities.append(material["densityKgM3"]*material["specificHeatJkgK"]*
                                  math.prod(geometries[obj["geometryId"]]["dimensionsM"]))
            temps=[283.]*len(ids)
            maximum_error=0.
            for j,w in enumerate(bridge["ambientKByWindow"]):
                inputs=[(c,t,w[node["id"]],node["ambientWPerK"],0.)
                        for c,t,node in zip(capacities,temps,bridge["nodes"],strict=True)]
                temps=reference(inputs,edges,900.)
                sample=rows[(j+1)*len(ids):(j+2)*len(ids)]
                assert [r["assetId"] for r in sample]==ids
                maximum_error=max(maximum_error,max(abs(float(r["temperatureK"])-t)
                                  for r,t in zip(sample,temps,strict=True)))
            assert maximum_error<1e-8
            maximum_balance=max(abs(w["energyResidualJ"]) for w in out["windows"])
            assert maximum_balance<1e-3
    finally:
        os.chdir(cwd)
    invalid=copy.deepcopy(case)
    invalid["strips"][1]["layers"][0]["cells"]=3
    try:build(invalid)
    except ValueError:pass
    else:raise AssertionError("Misaligned thermal bridge grid accepted")
    result={"scope":"synthetic civil building envelope strips with insulated lateral perimeter",
            "cells":8,"lateralFaceCount":len(lateral),"lateralConductanceWPerK":expected_lateral,
            "homogeneousAnalyticFluxWm2":flux,"homogeneousMaxTemperatureErrorK":uniform_error,
            "nonuniformWindows":96,"independentTemperatureSamples":768,
            "nonuniformMaxTemperatureErrorK":maximum_error,"maximumEnergyResidualJ":maximum_balance,
            "misalignedGridRejected":True}
    if evidence:evidence.write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps(result))


if __name__=="__main__":
    main()
