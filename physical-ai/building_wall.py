"""Prepare a one-dimensional civil building envelope heat-network job."""
import argparse
import json
import math
from pathlib import Path


def number(value, minimum, maximum):
    if type(value) not in (int,float) or not minimum<=value<=maximum:
        raise ValueError(f"Expected finite SI value in [{minimum}, {maximum}]")
    return float(value)


def build_wall(case):
    expected={"schemaVersion","wallId","originUtc","areaM2","initialK","stepSeconds",
              "insideFilmWm2K","outsideFilmWm2K","layers","weather"}
    if not isinstance(case,dict) or set(case)!=expected or type(case["schemaVersion"]) is not int or case["schemaVersion"]!=1:
        raise ValueError("Expected building wall schema version 1")
    import re
    from datetime import datetime
    wall=case["wallId"]
    if not isinstance(wall,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}",wall):
        raise ValueError("Invalid building wall identifier")
    origin=case["originUtc"]
    if not isinstance(origin,str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ",origin):
        raise ValueError("Expected whole-second UTC origin")
    datetime.fromisoformat(origin)
    area=number(case["areaM2"],.01,1000.)
    initial=number(case["initialK"],200.,350.)
    step=case["stepSeconds"]
    if type(step) is not int or not 1<=step<=3600:
        raise ValueError("Expected stepSeconds in [1,3600]")
    films=[number(case[k],.01,100.) for k in ("insideFilmWm2K","outsideFilmWm2K")]
    layers=case["layers"]
    if not isinstance(layers,list) or not 1<=len(layers)<=16:
        raise ValueError("A wall requires 1–16 construction layers")
    cells=[];materials=[];geometry=[];objects=[]
    for i,layer in enumerate(layers):
        fields={"label","thicknessM","densityKgM3","specificHeatJkgK","thermalConductivityWmK","cells"}
        if not isinstance(layer,dict) or set(layer)!=fields:
            raise ValueError("Invalid building wall layer")
        if not isinstance(layer["label"],str) or not layer["label"].strip() or len(layer["label"])>200:
            raise ValueError("Expected construction layer label")
        count=layer["cells"]
        if type(count) is not int or not 1<=count<=128 or len(cells)+count>128:
            raise ValueError("Total wall cells must not exceed 128")
        width=number(layer["thicknessM"],.001,2.)/count
        k=number(layer["thermalConductivityWmK"],.001,20.)
        material=f"layer-{i:02d}"
        materials.append({"id":material,"label":layer["label"],
            "densityKgM3":number(layer["densityKgM3"],1.,3000.),
            "specificHeatJkgK":number(layer["specificHeatJkgK"],100.,5000.),
            "thermalConductivityWmK":k})
        for _ in range(count):
            name=f"cell-{len(cells):03d}"
            shape=f"geometry-{name}"
            cells.append((name,width,k))
            geometry.append({"id":shape,"kind":"box","dimensionsM":[width,math.sqrt(area),math.sqrt(area)]})
            objects.append({"id":name,"materialId":material,"geometryId":shape,
                "state":[{"quantity":"temperature","unit":"K","value":initial}]})
    if len(cells)<2:
        raise ValueError("At least two wall cells are required to represent both surfaces")
    nodes=[{"id":name,"ambientK":initial,"ambientWPerK":0.} for name,_,_ in cells]
    for idx,film in ((0,films[0]),(-1,films[1])):
        _,width,k=cells[idx]
        nodes[idx]["ambientWPerK"]=area/(1./film+width/(2.*k))
    edges=[{"sourceId":a,"targetId":b,"conductanceWPerK":area/(dx/(2*k)+dy/(2*h))}
           for (a,dx,k),(b,dy,h) in zip(cells,cells[1:])]
    weather=case["weather"]
    if not isinstance(weather,list) or not 1<=len(weather)<=256:
        raise ValueError("Expected 1–256 complete weather windows")
    ambient=[]
    for row in weather:
        if not isinstance(row,dict) or set(row)!={"indoorK","outdoorK"}:
            raise ValueError("Each weather window requires indoorK and outdoorK")
        values={name:initial for name,_,_ in cells}
        values[cells[0][0]]=number(row["indoorK"],200.,350.)
        values[cells[-1][0]]=number(row["outdoorK"],200.,350.)
        ambient.append(values)
    return {"schemaVersion":1,"networkId":wall,"stepSeconds":step,
            "physicalState":{"schemaVersion":1,"clock":{"originUtc":origin,"elapsedSeconds":0},
                             "materials":materials,"geometry":geometry,"objects":objects},
            "nodes":nodes,"edges":edges,"ambientKByWindow":ambient,
            "forcingW":[{name:0. for name,_,_ in cells} for _ in weather]}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input",type=Path)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    args.output.write_text(json.dumps(build_wall(json.loads(args.input.read_text())),indent=2)+"\n")
