"""Native conservative implicit thermal network for civil building energy."""
import copy
import ctypes
import csv
import hashlib
from datetime import datetime, timedelta
import json
import math
from pathlib import Path
import runpy

HERE = Path(__file__).parent
validation = runpy.run_path(str(HERE/"physical_ai_world.py"))
record, scalar, unique_object = (validation[k] for k in ("record","scalar","unique_object"))
contract = runpy.run_path(str(HERE/"panai_physical_state_contract.py"))
identifier, validate_state = contract["identifier"], contract["validate_physical_state"]

class Node(ctypes.Structure):
    _fields_ = [("capacity",ctypes.c_double),("temperature",ctypes.c_double),
                ("ambient",ctypes.c_double),("ambient_g",ctypes.c_double),("input_w",ctypes.c_double)]

class Edge(ctypes.Structure):
    _fields_ = [("source",ctypes.c_uint32),("target",ctypes.c_uint32),("conductance",ctypes.c_double)]

def native_step(nodes, edges, seconds):
    library = ctypes.CDLL(str(HERE/"libpanai-thermal-exchange.so"))
    step = library.panai_thermal_network_step
    step.argtypes = [ctypes.POINTER(Node),ctypes.c_size_t,ctypes.POINTER(Edge),ctypes.c_size_t,
                     ctypes.c_double,ctypes.POINTER(ctypes.c_double),ctypes.POINTER(ctypes.c_double)]
    step.restype = ctypes.c_int
    data = (Node*len(nodes))(*(Node(*row) for row in nodes))
    links = (Edge*len(edges))(*(Edge(*row) for row in edges))
    output = (ctypes.c_double*len(nodes))()
    residual = ctypes.c_double()
    status = step(data,len(nodes),links,len(edges),seconds,output,ctypes.byref(residual))
    if status:
        raise RuntimeError(f"Native thermal network rejected window, status {status}")
    return list(output),residual.value

def prepare(job):
    record(job,("schemaVersion","networkId","physicalState","stepSeconds","nodes","edges","forcingW"),("heatInput","resumeCheckpoint","ambientKByWindow"))
    if type(job["schemaVersion"]) is not int or job["schemaVersion"]!=1:
        raise ValueError("Expected thermal network schema version 1")
    network_id=identifier(job["networkId"])
    seconds=job["stepSeconds"]
    if type(seconds) is not int or not 1<=seconds<=3600:
        raise ValueError("Thermal network step must be 1–3600 seconds")
    raw=job["nodes"]
    if not isinstance(raw,list) or not 1<=len(raw)<=128:
        raise ValueError("Thermal network requires 1–128 lumped nodes")
    names={}
    for row in raw:
        record(row,("id","ambientK","ambientWPerK"),("capacityJPerK",))
        name=identifier(row["id"])
        if name in names:raise ValueError("Duplicate thermal node")
        names[name]=row
    snapshot=copy.deepcopy(job["physicalState"])
    validate_state(snapshot,names)
    objects={o["id"]:o for o in snapshot["objects"]}
    if set(objects)!=set(names):raise ValueError("Thermal nodes must match the selected physical state objects")
    materials={m["id"]:m for m in snapshot["materials"]}
    geometry={g["id"]:g for g in snapshot["geometry"]}
    ids=sorted(names)
    nodes=[]
    sources={}
    for name in ids:
        row,obj=names[name],objects[name]
        values={x["quantity"]:x["value"] for x in obj["state"]}
        initial=scalar(values.get("temperature"),200.,600.)
        if "capacityJPerK" in row:
            capacity=scalar(row["capacityJPerK"],1.,1e12)
            sources[name]="declared-lumped-capacity"
        else:
            material=materials.get(obj.get("materialId"),{})
            shape=geometry.get(obj.get("geometryId"),{})
            if shape.get("kind")!="box" or not {"densityKgM3","specificHeatJkgK"}<=material.keys():
                raise ValueError("Derived capacity requires box geometry and material density and specific heat")
            capacity=scalar(math.prod(shape["dimensionsM"])*material["densityKgM3"]*material["specificHeatJkgK"],1.,1e12)
            sources[name]="material-geometry"
        if "thermal-energy" in values and not math.isclose(values["thermal-energy"],capacity*initial,rel_tol=1e-9,abs_tol=1e-5):
            raise ValueError("Initial thermal energy does not match its declared temperature and capacity")
        nodes.append((capacity,initial,scalar(row["ambientK"],200.,600.),scalar(row["ambientWPerK"],0.,1e9)))
    raw_edges=job["edges"]
    if not isinstance(raw_edges,list) or len(raw_edges)>4096:
        raise ValueError("Thermal network requires a bounded edge list")
    index={name:i for i,name in enumerate(ids)}
    edges,seen=[],set()
    for edge in raw_edges:
        record(edge,("sourceId","targetId","conductanceWPerK"))
        a,b=identifier(edge["sourceId"]),identifier(edge["targetId"])
        if a not in index or b not in index or a==b or tuple(sorted((a,b))) in seen:
            raise ValueError("Thermal edge must have two unique existing endpoints")
        seen.add(tuple(sorted((a,b))))
        edges.append((index[a],index[b],scalar(edge["conductanceWPerK"],1e-9,1e9)))
    forcing=job["forcingW"]
    if not isinstance(forcing,list) or not 1<=len(forcing)<=256:
        raise ValueError("Thermal forcing requires 1–256 complete windows")
    powers=[]
    for window in forcing:
        if not isinstance(window,dict) or set(window)!=set(ids):
            raise ValueError("Each forcing window requires every thermal node")
        powers.append([scalar(window[name],-1e9,1e9) for name in ids])
    ambient_windows=job.get("ambientKByWindow")
    if "ambientKByWindow" in job:
        if not isinstance(ambient_windows,list) or len(ambient_windows)!=len(powers):
            raise ValueError("Building weather requires one ambient window per forcing window")
        for window in ambient_windows:
            if not isinstance(window,dict) or set(window)!=set(ids):
                raise ValueError("Building weather requires every thermal node in each window")
            for value in window.values():
                scalar(value,200.,600.)
    start=datetime.fromisoformat(snapshot["clock"]["originUtc"])+timedelta(seconds=snapshot["clock"]["elapsedSeconds"])
    supplied=[0.]*len(powers)
    if "heatInput" in job:
        heat=record(job["heatInput"],("schema","heaterId","nodeId","startAt","stepSeconds","energyJ"))
        if (heat["schema"]!="panai.thermal-network-heat-input.v1" or heat["nodeId"] not in index or
            datetime.fromisoformat(heat["startAt"])!=start or heat["stepSeconds"]!=seconds or
            not isinstance(heat["energyJ"],list) or len(heat["energyJ"])!=len(powers)):
            raise ValueError("Transferred heat must match the thermal network identity and clock")
        identifier(heat["heaterId"])
        supplied=[scalar(value,0.,1e12) for value in heat["energyJ"]]
        for window,energy in zip(powers,supplied,strict=True):
            window[index[heat["nodeId"]]]+=energy/seconds
    return network_id,snapshot,ids,nodes,edges,powers,seconds,sources,supplied

def canonical_sha256(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,allow_nan=False,separators=(",",":")).encode()).hexdigest()

def checkpoint_identity(job, snapshot):
    """Bind a building thermal checkpoint to its exact model and solver."""
    descriptors={key:copy.deepcopy(snapshot[key]) for key in ("materials","geometry","objects")}
    for obj in descriptors["objects"]:
        obj.pop("state")
    model={"networkId":job["networkId"],"stepSeconds":job["stepSeconds"],
           "nodes":job["nodes"],"edges":job["edges"],"descriptors":descriptors}
    with (HERE/"libpanai-thermal-exchange.so").open("rb") as stream:
        binary=hashlib.file_digest(stream,"sha256").hexdigest()
    return {"schema":"panai.building-thermal-checkpoint.v1",
            "modelSha256":canonical_sha256(model),"solverSha256":binary,
            "stateSha256":canonical_sha256(snapshot)}

def run_job(_backend,device,request):
    if device!="cpu":raise ValueError("Implicit thermal network uses the native CPU solver")
    job=json.loads(request.read_bytes(),object_pairs_hook=unique_object)
    network,snapshot,ids,nodes,edges,powers,seconds,sources,supplied=prepare(job)
    if "resumeCheckpoint" in job:
        if job["resumeCheckpoint"]!=checkpoint_identity(job,snapshot):
            raise ValueError("Building thermal checkpoint does not match the model, solver and state")
    origin=snapshot["clock"]["elapsedSeconds"]
    history=[(origin,[r[1] for r in nodes])]
    ledger=[]
    # The solver returns a candidate only after its residual passes. The
    # Python exchange ledger independently verifies conservation before commit.
    for index,power in enumerate(powers):
        if "ambientKByWindow" in job:
            nodes=[(n[0],n[1],float(job["ambientKByWindow"][index][name]),n[3])
                   for name,n in zip(ids,nodes,strict=True)]
        result,residual=native_step([(*node,p) for node,p in zip(nodes,power,strict=True)],edges,seconds)
        if any(not 200.<=v<=600. for v in result):
            raise RuntimeError("Thermal network exceeded its declared temperature range")
        storage=math.fsum(n[0]*(t-n[1]) for n,t in zip(nodes,result,strict=True))
        ambient=math.fsum(n[3]*(n[2]-t)*seconds for n,t in zip(nodes,result,strict=True))
        input_j=math.fsum(power)*seconds
        balance=storage-input_j-ambient
        tolerance=1e-4+1e-8*max(abs(storage),abs(input_j),abs(ambient))
        if not math.isfinite(balance) or abs(balance)>tolerance:
            raise RuntimeError("Thermal network energy balance exceeded tolerance")
        nodes=[(n[0],t,n[2],n[3]) for n,t in zip(nodes,result,strict=True)]
        clock=origin+(index+1)*seconds
        history.append((clock,result))
        ledger.append({"startSeconds":clock-seconds,"stopSeconds":clock,"inputJ":input_j,
                       "transferredHeatJ":supplied[index],"ambientJ":ambient,"storageDeltaJ":storage,
                       "energyResidualJ":balance,"maximumEquationResidualW":residual})
    snapshot["clock"]["elapsedSeconds"]=origin+len(powers)*seconds
    final={name:node for name,node in zip(ids,nodes,strict=True)}
    for obj in snapshot["objects"]:
        cap,t,_,_=final[obj["id"]]
        state={field["quantity"]:field for field in obj["state"]}
        state["temperature"]={"quantity":"temperature","unit":"K","value":t}
        state["thermal-energy"]={"quantity":"thermal-energy","unit":"J","value":cap*t}
        obj["state"]=list(state.values())
    validate_state(snapshot,{name:{} for name in ids})
    result={"schema":"panai.thermal-network-result.v1","networkId":network,
            "solver":"native-implicit-pcg","stepSeconds":seconds,"steps":len(powers),
            "capacitySources":sources,"windows":ledger,"physicalState":snapshot}
    result["checkpoint"]=checkpoint_identity(job,snapshot)
    Path("thermal-network-result.json").write_text(json.dumps(result,allow_nan=False,separators=(",",":")))
    with Path("thermal-network-state.csv").open("w",newline="") as stream:
        writer=csv.writer(stream)
        writer.writerow(["timeSeconds","assetId","temperatureK","thermalEnergyJ"])
        capacities=[n[0] for n in nodes]
        for clock,values in history:
            for name,cap,t in zip(ids,capacities,values,strict=True):
                writer.writerow([clock,name,t,cap*t])
    return {**result,"files":[request.name,"thermal-network-result.json","thermal-network-state.csv"]}
