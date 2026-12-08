"""Validate coupled civil building room temperatures and wall energy exchange."""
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
    build=runpy.run_path(str(physical_ai("building_energy_model.py")))["build_building"]
    reference=runpy.run_path(str(Path(__file__).with_name("check_thermal_network.py")))["reference"]
    worker=runpy.run_path(str(directory/"physical_ai_thermal_network.py"))
    case=json.loads(physical_ai("building-energy-example.json").read_text())
    case["weather"]=[copy.deepcopy(row) for _ in range(24) for row in case["weather"]]
    job=build(case)
    assert sum(n["ambientWPerK"] for n in job["nodes"])==0.
    assert len(job["edges"])==5
    def final_temperatures(out):
        return {o["id"]:next(x["value"] for x in o["state"] if x["quantity"]=="temperature")
                for o in out["physicalState"]["objects"]}
    cwd=Path.cwd()
    try:
        with tempfile.TemporaryDirectory(dir=directory) as tmp:
            os.chdir(tmp);request=Path("job.json")
            def execute(value):
                request.write_text(json.dumps(value,allow_nan=False))
                return worker["run_job"]("thermal-network","cpu",request)
            out=execute(job)
            closed=final_temperatures(out)
            assert closed["room-east"]<300. and closed["room-west"]>290.
            assert abs(math.fsum(w["storageDeltaJ"] for w in out["windows"]))<1e-4
            # Add one exterior wall and an explicit room gain. This is a civil
            # building test case, not measured weather or calibrated occupancy.
            exterior=copy.deepcopy(case["walls"][0])
            exterior.update(id="east-envelope",outsideRoom=None)
            case["walls"].append(exterior)
            for row in case["weather"][:48]:
                row["roomHeatW"]["east"]=120.
            job=build(case)
            out=execute(job)
            rows=list(csv.DictReader(Path("thermal-network-state.csv").open()))
            nodes=sorted(job["nodes"],key=lambda n:n["id"])
            ids=[n["id"] for n in nodes];idx={name:i for i,name in enumerate(ids)}
            objects={o["id"]:o for o in job["physicalState"]["objects"]}
            materials={m["id"]:m for m in job["physicalState"]["materials"]}
            geometry={g["id"]:g for g in job["physicalState"]["geometry"]}
            capacities=[]
            temps=[]
            for node in nodes:
                obj=objects[node["id"]]
                temps.append(obj["state"][0]["value"])
                if "capacityJPerK" in node:
                    capacities.append(node["capacityJPerK"])
                else:
                    m=materials[obj["materialId"]]
                    capacities.append(m["densityKgM3"]*m["specificHeatJkgK"]*
                                      math.prod(geometry[obj["geometryId"]]["dimensionsM"]))
            edges=[(idx[e["sourceId"]],idx[e["targetId"]],e["conductanceWPerK"]) for e in job["edges"]]
            maximum_error=0.
            for i,(ambient,power) in enumerate(zip(job["ambientKByWindow"],job["forcingW"],strict=True)):
                inputs=[(c,t,ambient[n["id"]],n["ambientWPerK"],power[n["id"]])
                        for c,t,n in zip(capacities,temps,nodes,strict=True)]
                temps=reference(inputs,edges,900.)
                actual=rows[(i+1)*len(ids):(i+2)*len(ids)]
                assert [r["assetId"] for r in actual]==ids
                maximum_error=max(maximum_error,max(abs(float(r["temperatureK"])-t)
                                  for r,t in zip(actual,temps,strict=True)))
            assert maximum_error<1e-7
            maximum_balance=max(abs(w["energyResidualJ"]) for w in out["windows"])
            assert maximum_balance<1e-3
    finally:
        os.chdir(cwd)
    invalid=copy.deepcopy(case);invalid["walls"][0]["outsideRoom"]="unknown"
    try:build(invalid)
    except ValueError:pass
    else:raise AssertionError("Unknown room reference accepted")
    data={"scope":"synthetic civil two-room building and exposed envelope",
          "closedPartitionFinalRoomK":{k:closed[k] for k in ("room-east","room-west")},
          "coupledNodes":len(ids),"windows":len(job["forcingW"]),
          "referenceTemperatureSamples":len(ids)*len(job["forcingW"]),
          "maximumTemperatureErrorK":maximum_error,"maximumEnergyResidualJ":maximum_balance,
          "unknownRoomRejected":True}
    if evidence:evidence.write_text(json.dumps(data,indent=2)+"\n")
    print(json.dumps(data))


if __name__=="__main__":
    main()
