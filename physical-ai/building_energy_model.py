"""Assemble civil building rooms and layered walls into a thermal-network job."""
import argparse
import json
from pathlib import Path
import runpy

wall=runpy.run_path(str(Path(__file__).with_name("building_wall.py")))
build_wall,number=wall["build_wall"],wall["number"]


def build_building(case):
    expected={"schemaVersion","buildingId","originUtc","stepSeconds","rooms","walls","weather"}
    if not isinstance(case,dict) or set(case)!=expected or type(case["schemaVersion"]) is not int or case["schemaVersion"]!=1:
        raise ValueError("Expected building energy model schema version 1")
    import re
    from datetime import datetime
    def identifier(value):
        if not isinstance(value,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,40}",value):
            raise ValueError("Invalid building element identifier")
        return value
    building=identifier(case["buildingId"])
    origin=case["originUtc"]
    if not isinstance(origin,str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ",origin):
        raise ValueError("Expected whole-second UTC origin")
    datetime.fromisoformat(origin)
    step=case["stepSeconds"]
    if type(step) is not int or not 1<=step<=3600:
        raise ValueError("Invalid building energy time window")
    rooms=case["rooms"]
    if not isinstance(rooms,list) or not 1<=len(rooms)<=32:
        raise ValueError("Expected 1–32 civil building rooms")
    room_ids={}
    state={"schemaVersion":1,"clock":{"originUtc":origin,"elapsedSeconds":0},
           "materials":[],"geometry":[],"objects":[]}
    nodes=[]
    for room in rooms:
        if not isinstance(room,dict) or set(room)!={"id","initialK","capacityJPerK","ventilationWPerK"}:
            raise ValueError("Invalid civil building room")
        name=identifier(room["id"])
        if name in room_ids:raise ValueError("Duplicate room identifier")
        rid="room-"+name;room_ids[name]=rid
        initial=number(room["initialK"],200.,350.)
        nodes.append({"id":rid,"ambientK":initial,"ambientWPerK":number(room["ventilationWPerK"],0.,1e5),
                      "capacityJPerK":number(room["capacityJPerK"],1.,1e12)})
        state["objects"].append({"id":rid,"state":[{"quantity":"temperature","unit":"K","value":initial}]})
    weather=case["weather"]
    if not isinstance(weather,list) or not 1<=len(weather)<=256:
        raise ValueError("Expected complete building weather windows")
    ambient=[];forcing=[]
    for row in weather:
        if not isinstance(row,dict) or set(row)!={"outdoorK","roomHeatW"} or not isinstance(row["roomHeatW"],dict) or set(row["roomHeatW"])!=set(room_ids):
            raise ValueError("Every window requires outdoor temperature and heat input for each room")
        ambient.append({rid:number(row["outdoorK"],200.,350.) for rid in room_ids.values()})
        forcing.append({rid:number(row["roomHeatW"][name],-1e6,1e6) for name,rid in room_ids.items()})
    walls=case["walls"]
    if not isinstance(walls,list) or not 1<=len(walls)<=32:
        raise ValueError("Expected 1–32 civil building walls")
    seen=set();edges=[]
    for entry in walls:
        expected_wall={"id","insideRoom","outsideRoom","areaM2","initialK",
                       "insideFilmWm2K","outsideFilmWm2K","layers"}
        if not isinstance(entry,dict) or set(entry)!=expected_wall:
            raise ValueError("Invalid building envelope wall")
        name=identifier(entry["id"])
        inside,outside=entry["insideRoom"],entry["outsideRoom"]
        if name in seen or not isinstance(inside,str) or inside not in room_ids:
            raise ValueError("Duplicate wall or unknown inside room")
        if outside is not None and (not isinstance(outside,str) or outside not in room_ids or outside==inside):
            raise ValueError("Invalid neighboring room")
        seen.add(name)
        spec={key:entry[key] for key in ("areaM2","initialK","insideFilmWm2K","outsideFilmWm2K","layers")}
        spec.update(schemaVersion=1,wallId=name,originUtc=origin,stepSeconds=step,
                    weather=[{"indoorK":entry["initialK"],"outdoorK":row["outdoorK"]} for row in weather])
        part=build_wall(spec)
        if len(nodes)+len(part["nodes"])>128:
            raise ValueError("Total room and wall cells must not exceed 128")
        prefix="wall-"+name+"-"
        for item in part["physicalState"]["materials"]:
            state["materials"].append({**item,"id":prefix+item["id"]})
        for item in part["physicalState"]["geometry"]:
            state["geometry"].append({**item,"id":prefix+item["id"]})
        for item in part["physicalState"]["objects"]:
            state["objects"].append({**item,"id":prefix+item["id"],
                "materialId":prefix+item["materialId"],"geometryId":prefix+item["geometryId"]})
        edges.extend({**edge,"sourceId":prefix+edge["sourceId"],"targetId":prefix+edge["targetId"]}
                     for edge in part["edges"])
        for idx,room_id in ((0,inside),(-1,outside)):
            if room_id is None:
                continue
            boundary=part["nodes"][idx]
            edges.append({"sourceId":room_ids[room_id],"targetId":prefix+boundary["id"],
                          "conductanceWPerK":boundary["ambientWPerK"]})
            boundary["ambientWPerK"]=0.
        nodes.extend({**node,"id":prefix+node["id"]} for node in part["nodes"])
        for target,source in zip(ambient,part["ambientKByWindow"],strict=True):
            target.update({prefix+k:v for k,v in source.items()})
        for target,source in zip(forcing,part["forcingW"],strict=True):
            target.update({prefix+k:v for k,v in source.items()})
    return {"schemaVersion":1,"networkId":building,"stepSeconds":step,"physicalState":state,
            "nodes":nodes,"edges":edges,"ambientKByWindow":ambient,"forcingW":forcing}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input",type=Path)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    args.output.write_text(json.dumps(build_building(json.loads(args.input.read_text())),indent=2)+"\n")
