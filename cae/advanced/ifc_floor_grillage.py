"""Run an offline vertical-load grillage test on a complete IFC floor beam set."""

import argparse
from collections import defaultdict
import hashlib
import json
import math
from pathlib import Path

import ifcopenshell
from ifcopenshell.util import element, placement, unit
import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import spsolve

from ifc_i_beam import STEEL_E, member_from_model


def project(ends, point):
    direction = ends[1] - ends[0]
    t = float(np.clip((point-ends[0]) @ direction/(direction @ direction), 0, 1))
    return t, ends[0]+t*direction


def nearest_pair(a, b):
    da, db = a[1]-a[0], b[1]-b[0]
    system = np.column_stack((da, -db))
    if abs(np.linalg.det(system)) > 1e-10:
        sa, sb = np.linalg.solve(system, b[0]-a[0])
        if 0 <= sa <= 1 and 0 <= sb <= 1:
            return float(sa), float(sb), 0.
    candidates = []
    for index, end in enumerate(a):
        t, point = project(b, end)
        candidates.append((float(index), t, math.dist(end, point)))
    for index, end in enumerate(b):
        t, point = project(a, end)
        candidates.append((t, float(index), math.dist(end, point)))
    return min(candidates, key=lambda pair: pair[2])


def collect(source, elevations, exclude, tolerance):
    model = ifcopenshell.open(str(source))
    metres = unit.calculate_unit_scale(model)
    members = {}
    excluded = []
    for beam in model.by_type("IfcBeam"):
        if not beam.ObjectPlacement:
            continue
        z = placement.get_local_placement(beam.ObjectPlacement)[2, 3]*metres
        if min(abs(z-level) for level in elevations)>1e-5:
            continue
        if any((beam.Name or "").startswith(name) for name in exclude):
            excluded.append({"ifcGlobalId":beam.GlobalId, "name":beam.Name})
            continue
        record = member_from_model(model, beam, metres)
        matrix = np.asarray(record["worldFromSection"])
        if abs(matrix[2, 2])>1e-7 or abs(matrix[2, 1])<1-1e-7:
            raise ValueError(f"Expected a horizontal, upright floor beam: {beam.Name}")
        start=matrix[:3, 3]
        end=start+matrix[:3, 2]*record["lengthM"]
        container = element.get_container(beam)
        members[beam.id()] = dict(record, axis=(start,end), container=container.Name if container else None)
    if len(members)<2:
        raise ValueError("The selected elevations must contain a floor beam assembly")

    connections, supports, rejected = [], [], []
    for relation in model.by_type("IfcRelConnectsElements"):
        a,b=relation.RelatingElement,relation.RelatedElement
        if a.id() not in members:
            a,b=b,a
        if a.id() not in members:
            continue
        first=np.asarray(members[a.id()]["axis"])[:,:2]
        if b.id() in members:
            second=np.asarray(members[b.id()]["axis"])[:,:2]
            t,u,gap=nearest_pair(first,second)
            match=(a.id(),t,b.id(),u)
            destination=connections
        elif b.is_a("IfcColumn") and b.ObjectPlacement:
            origin=placement.get_local_placement(b.ObjectPlacement)[:2,3]*metres
            t, point=project(first,origin)
            gap=math.dist(point,origin)
            match=(a.id(),t,b.GlobalId,b.Name)
            destination=supports
        else:
            continue
        if gap>tolerance:
            rejected.append({"ifcRelationId":relation.GlobalId, "beam":a.GlobalId,
                             "related":b.GlobalId,"planGapM":gap})
        else:
            destination.append((match,relation.GlobalId,gap))
    if not supports:
        raise ValueError("No authored beam-to-column relationship fits the connection tolerance")
    return members,connections,supports,rejected,excluded


def grillage(members, connections, supports, mesh_m, load_n_m):
    stations = {key:{0.,1.} for key in members}

    def point_key(member,t):
        station=round(t,8)
        stations[member].add(station)
        return member,station

    joints = [(point_key(a,t),point_key(b,u)) for (a,t,b,u),_,_ in connections]
    anchors = [point_key(a,t) for (a,t,_,_),_,_ in supports]
    for key, points in stations.items():
        split=sorted(points)
        for a,b in zip(split,split[1:]):
            pieces=math.ceil((b-a)*members[key]["lengthM"]/mesh_m)
            points.update(float(t) for t in np.linspace(a,b,pieces+1)[1:-1])

    coordinates={}
    for key, values in stations.items():
        start,end=members[key]["axis"]
        for t in values:
            coordinates[key,t]=start+t*(end-start)
    parent={key:key for key in coordinates}

    def root(key):
        while parent[key]!=key:
            parent[key]=parent[parent[key]]
            key=parent[key]
        return key

    for a,b in joints:
        parent[root(a)]=root(b)
    groups=defaultdict(list)
    for key, xyz in coordinates.items():
        groups[root(key)].append(xyz[:2])
    cases=list(groups)
    numbers={key:i for i,key in enumerate(cases)}
    centers=np.asarray([np.mean(groups[key],axis=0) for key in cases])
    fixed_nodes={numbers[root(key)] for key in anchors}
    rows, cols, data, parts = [], [], [], []
    force=np.zeros(3*len(cases))
    adjacent=defaultdict(set)

    def dofs(index):
        return np.arange(3*index,3*index+3)

    for member, fractions in stations.items():
        record=members[member]
        width,depth,web,flange=(record[k] for k in ("widthM","depthM","webM","flangeM"))
        inertia=(width*depth**3-(width-web)*(depth-2*flange)**3)/12
        torsion=(2*width*flange**3+(depth-2*flange)*web**3)/3
        local_xy=np.asarray(record["worldFromSection"])[:2,2]
        ex,ey=local_xy
        ordered=sorted(fractions)
        for a,b in zip(ordered,ordered[1:]):
            length=(b-a)*record["lengthM"]
            na,nb=(numbers[root((member,t))] for t in (a,b))
            adjacent[na].add(nb)
            adjacent[nb].add(na)
            l=length
            bending=STEEL_E*inertia/l**3*np.array([
                [12,6*l,-12,6*l], [6*l,4*l*l,-6*l,2*l*l],
                [-12,-6*l,12,-6*l], [6*l,2*l*l,-6*l,4*l*l],
            ])
            transform=np.zeros((4,6))
            for side,(t,node) in enumerate(((a,na),(b,nb))):
                dx,dy=coordinates[member,t][:2]-centers[node]
                transform[2*side:2*side+2,3*side:3*side+3]=[[1,dy,-dx],[0,ey,-ex]]
            twist=np.array([0,ex,ey,0,-ex,-ey])
            stiffness=(transform.T @ bending @ transform
                       + STEEL_E/(2*1.3)*torsion/l*np.outer(twist,twist))
            indices=np.r_[dofs(na),dofs(nb)]
            applied=transform.T @ (-load_n_m*np.array([l/2,l*l/12,l/2,-l*l/12]))
            rows.extend(np.repeat(indices,6)); cols.extend(np.tile(indices,6))
            data.extend(stiffness.ravel())
            np.add.at(force,indices,applied)
            parts.append((member,a,b,na,nb,transform,indices))

    visited=set(fixed_nodes)
    frontier=list(fixed_nodes)
    while frontier:
        more=adjacent[frontier.pop()]-visited
        visited.update(more)
        frontier.extend(more)
    if len(visited)!=len(cases):
        unconnected=sorted({members[key[0]]["name"] for key in coordinates if numbers[root(key)] not in visited})
        raise ValueError("Floor members without a supported connection path: "+", ".join(unconnected))

    stiffness=coo_matrix((data,(rows,cols)),shape=(len(force),len(force))).tocsr()
    free=np.ones(len(force),dtype=bool)
    for node in fixed_nodes:
        free[dofs(node)]=False
    if not free.any():
        raise ValueError("The model requires free beam degrees of freedom")
    solution=np.zeros(len(force))
    solution[free]=spsolve(stiffness[free][:,free],force[free])
    residual=stiffness @ solution-force
    if not np.isfinite(solution).all() or np.max(np.abs(residual[free]))>1e-4:
        raise ValueError("The free equilibrium residual exceeds the offline acceptance tolerance")

    reactions=residual.reshape(-1,3)[sorted(fixed_nodes)]
    balance=(force.reshape(-1,3)+np.where(free,0.,residual).reshape(-1,3))
    total_force=float(balance[:,0].sum())
    moment_x=float((balance[:,1]+centers[:,1]*balance[:,0]).sum())
    moment_y=float((balance[:,2]-centers[:,0]*balance[:,0]).sum())
    if max(abs(total_force),abs(moment_x),abs(moment_y))>1e-3:
        raise ValueError("Global force or moment balance failed")

    result=defaultdict(list)
    for key,a,b,na,nb,transform,indices in parts:
        w=transform @ solution[indices]
        if not result[key]:
            result[key].append((a,coordinates[key,a].tolist(),float(w[0])))
        result[key].append((b,coordinates[key,b].tolist(),float(w[2])))
    return {
        "elements":len(parts),"joints":len(cases),"supports":len(fixed_nodes),
        "reactionVerticalN":float(reactions[:,0].sum()),
        "appliedVerticalN":float(force[::3].sum()),
        "forceBalanceErrorN":total_force,"momentBalanceErrorNm":[moment_x,moment_y],
        "maximumFreeResidual":float(np.abs(residual[free]).max()),
    },result


def run(source, output, elevations, exclude, tolerance, mesh_m, load_n_m):
    if not elevations or not all(math.isfinite(level) for level in elevations):
        raise ValueError("At least one finite beam axis elevation is required")
    if not all(math.isfinite(v) and v>0 for v in (tolerance,mesh_m,load_n_m)):
        raise ValueError("Connection tolerance, mesh spacing and load must be positive and finite")
    if output.exists():
        raise FileExistsError(output)
    members, connections, supports, rejected, excluded=collect(source,elevations,exclude,tolerance)
    metrics, field=grillage(members,connections,supports,mesh_m,load_n_m)
    output.mkdir()
    node_field={
        record["globalId"]:{
            "name":record["name"],"storey":record["container"],"section":record["sectionName"],
            "referenceLengthM":record["lengthM"],
            "samples":[{"stationFraction":t,"worldPositionM":xyz,"verticalDisplacementM":u}
                       for t,xyz,u in field[key]],
        } for key,record in members.items()
    }
    metrics["maximumAbsoluteDisplacementM"]=max(
        abs(sample["verticalDisplacementM"]) for v in node_field.values() for sample in v["samples"]
    )
    if len(node_field)!=len(members) or any(len(row["samples"])<2 for row in node_field.values()):
        raise ValueError("At least one original IFC member has no analysis result")
    with source.open("rb") as stream:
        source_sha=hashlib.file_digest(stream,"sha256").hexdigest()
    proof={
        "schema":"panai.ifc-floor-grillage.v1","sourceSha256":source_sha,
        "axisElevationsM":elevations,"members":len(members),"elementSizeM":mesh_m,
        "verticalTestLineLoadNPerM":load_n_m,"connectionToleranceM":tolerance,
        "model":"vertical elastic grillage with rigid plan offsets and fixed column ties",
        "authoredBeamConnections":[{"relation":guid,"from":members[a]["globalId"],
                                    "to":members[b]["globalId"],"planGapM":gap}
                                   for (a,_,b,_),guid,gap in connections],
        "columnTies":[{"relation":guid,"beam":members[a]["globalId"],"column":column,
                       "name":name,"planGapM":gap} for (a,_,column,name),guid,gap in supports],
        "rejectedDistantRelations":rejected,"excludedByName":excluded,"equilibrium":metrics,
    }
    (output/"member-displacement.json").write_text(json.dumps(node_field,ensure_ascii=False,allow_nan=False,indent=2)+"\n")
    (output/"result.json").write_text(json.dumps(proof,ensure_ascii=False,allow_nan=False,indent=2)+"\n")
    print(json.dumps({"members":len(members),"connections":len(connections),"columnTies":len(supports),
                      "distanceRejections":len(rejected),**metrics},ensure_ascii=False))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ifc",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--axis-elevation-m",type=float,action="append",required=True)
    parser.add_argument("--exclude-prefix",action="append",default=[])
    parser.add_argument("--connection-tolerance-m",type=float,default=.30)
    parser.add_argument("--mesh-m",type=float,default=.5)
    parser.add_argument("--load-n-per-m",type=float,default=1000.)
    args=parser.parse_args()
    run(args.ifc,args.output,args.axis_elevation_m,args.exclude_prefix,args.connection_tolerance_m,
        args.mesh_m,args.load_n_per_m)
