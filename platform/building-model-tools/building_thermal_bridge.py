"""Prepare a civil building wall with adjacent construction strips."""
import argparse
import json
from pathlib import Path
import runpy


wall=runpy.run_path(str(Path(__file__).with_name("building_wall.py")))
build_wall,number=wall["build_wall"],wall["number"]


def build_bridge(case):
    expected={"schemaVersion","wallId","originUtc","heightM","initialK","stepSeconds",
              "insideFilmWm2K","outsideFilmWm2K","strips","weather"}
    if not isinstance(case,dict) or set(case)!=expected:
        raise ValueError("Invalid building thermal bridge case")
    strips=case["strips"]
    if not isinstance(strips,list) or not 2<=len(strips)<=16:
        raise ValueError("Expected 2–16 adjacent construction strips")
    height=number(case["heightM"],.1,10.)
    pieces=[]; mesh=None
    total_area=0.
    for strip in strips:
        if not isinstance(strip,dict) or set(strip)!={"widthM","layers"}:
            raise ValueError("Each construction strip requires width and layers")
        width=number(strip["widthM"],.01,20.)
        total_area+=width*height
        if total_area>1000.:
            raise ValueError("Combined construction area exceeds limit")
        spec={k:v for k,v in case.items() if k not in ("heightM","strips")}
        spec.update(areaM2=width*height,layers=strip["layers"])
        job=build_wall(spec)
        signature=[g["dimensionsM"][0] for g in job["physicalState"]["geometry"]]
        if mesh is None:
            mesh=signature
        elif mesh!=signature:
            raise ValueError("Adjacent strips require aligned through-wall cells")
        if len(job["nodes"])*(len(pieces)+1)>128:
            raise ValueError("Total thermal bridge cells must not exceed 128")
        pieces.append((width,job))
    result={k:v for k,v in pieces[0][1].items()
            if k not in ("physicalState","nodes","edges","ambientKByWindow","forcingW")}
    result.update(physicalState={"schemaVersion":1,"clock":pieces[0][1]["physicalState"]["clock"],
                                "materials":[],"geometry":[],"objects":[]},
                  nodes=[],edges=[],ambientKByWindow=[{} for _ in case["weather"]],
                  forcingW=[{} for _ in case["weather"]])
    previous=None
    for i,(width,job) in enumerate(pieces):
        prefix=f"strip-{i:02d}-"
        state=job["physicalState"]
        materials={m["id"]:m for m in state["materials"]}
        current=[]
        for obj,geom in zip(state["objects"],state["geometry"],strict=True):
            name=prefix+obj["id"]
            dx=geom["dimensionsM"][0]
            conductivity=materials[obj["materialId"]]["thermalConductivityWmK"]
            current.append((name,dx,conductivity))
            result["physicalState"]["objects"].append(
                {**obj,"id":name,"materialId":prefix+obj["materialId"],"geometryId":prefix+obj["geometryId"]})
            result["physicalState"]["geometry"].append(
                {**geom,"id":prefix+geom["id"],"dimensionsM":[dx,width,height]})
        result["physicalState"]["materials"].extend({**m,"id":prefix+m["id"]} for m in materials.values())
        result["nodes"].extend({**n,"id":prefix+n["id"]} for n in job["nodes"])
        result["edges"].extend({**e,"sourceId":prefix+e["sourceId"],"targetId":prefix+e["targetId"]}
                               for e in job["edges"])
        if previous is not None:
            previous_width,previous_cells=previous
            for (a,dx,k),(b,_,h) in zip(previous_cells,current,strict=True):
                result["edges"].append({"sourceId":a,"targetId":b,
                    "conductanceWPerK":dx*height/(previous_width/(2*k)+width/(2*h))})
        for key in ("ambientKByWindow","forcingW"):
            for target,source in zip(result[key],job[key],strict=True):
                target.update({prefix+name:value for name,value in source.items()})
        previous=(width,current)
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input",type=Path)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    args.output.write_text(json.dumps(build_bridge(json.loads(args.input.read_text())),indent=2)+"\n")
