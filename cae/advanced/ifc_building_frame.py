"""Offline linear 3D steel frame analysis with IFC member and joint provenance."""

import argparse
from collections import defaultdict
import hashlib
import json
import math
from pathlib import Path

import ifcopenshell
from ifcopenshell.util import placement, unit
import numpy as np
from scipy.sparse import coo_matrix, diags
from scipy.sparse.linalg import splu

from ifc_i_beam import STEEL_E


def member(entity, scale, use_gross_section=False):
    if not entity.ObjectPlacement or not entity.Representation:
        raise ValueError("requires an object placement and Body representation")
    items = [item for rep in entity.Representation.Representations
             if rep.RepresentationIdentifier == "Body" for item in rep.Items]
    if len(items) != 1:
        raise ValueError("requires a single extruded Body")
    solid = items[0]
    if use_gross_section:
        if not solid.is_a("IfcBooleanResult") or solid.Operator != "DIFFERENCE":
            raise ValueError("gross-section approval applies to one subtractive Boolean Body")
        solid = solid.FirstOperand
    if not solid.is_a("IfcExtrudedAreaSolid"):
        raise ValueError("requires a single extruded Body")
    profile = solid.SweptArea
    if not np.allclose(solid.ExtrudedDirection.DirectionRatios, [0, 0, 1]):
        raise ValueError("extrusion must follow the section normal")
    if any(getattr(profile, name, None) for name in
           ("FilletRadius", "FlangeEdgeRadius", "FlangeSlope", "InnerFilletRadius", "OuterFilletRadius")):
        raise ValueError("rounded or tapered profiles require explicit section properties")
    if profile.is_a("IfcIShapeProfileDef") and profile.is_a() != "IfcAsymmetricIShapeProfileDef":
        w, h, tw, tf = (float(v)*scale for v in
                        (profile.OverallWidth, profile.OverallDepth, profile.WebThickness, profile.FlangeThickness))
        if not (0 < tw < w and 0 < 2*tf < h):
            raise ValueError("invalid I-section")
        web_h = h-2*tf
        properties = (2*w*tf+web_h*tw, (w*h**3-(w-tw)*web_h**3)/12,
                      (2*tf*w**3+web_h*tw**3)/12, (2*w*tf**3+web_h*tw**3)/3)
    elif profile.is_a("IfcRectangleHollowProfileDef"):
        w, h, t = (float(v)*scale for v in (profile.XDim, profile.YDim, profile.WallThickness))
        if not 0 < 2*t < min(w, h):
            raise ValueError("invalid hollow rectangle")
        wi, hi = w-2*t, h-2*t
        wm, hm = w-t, h-t
        properties = (w*h-wi*hi, (w*h**3-wi*hi**3)/12, (h*w**3-hi*wi**3)/12,
                      2*t*(wm*hm)**2/(wm+hm))
    else:
        raise ValueError(f"unsupported profile {profile.is_a()}")
    basis = placement.get_local_placement(entity.ObjectPlacement)
    for offset in (solid.Position, profile.Position):
        if offset:
            basis = basis @ placement.get_axis2placement(offset)
    length = float(solid.Depth)*scale
    rotation = basis[:3,:3]
    if (not np.isfinite(basis).all() or not np.allclose(rotation.T @ rotation, np.eye(3))
            or not np.isclose(np.linalg.det(rotation), 1.)):
        raise ValueError("invalid placement")
    if any(not math.isfinite(v) or v <= 0 for v in (*properties, length)):
        raise ValueError("invalid length or section property")
    start = basis[:3,3]*scale
    axes = basis[:3,[2,0,1]]
    if use_gross_section:
        import ifcopenshell.geom as geometry

        settings = geometry.settings()
        settings.set(settings.USE_WORLD_COORDS, True)
        try:
            shape = geometry.create_shape(settings, entity)
        except RuntimeError as error:
            raise ValueError(f"cannot validate the Boolean Body: {error}") from error
        vertices = np.asarray(shape.geometry.verts).reshape(-1, 3)
        if len(vertices) == 0 or not np.isfinite(vertices).all():
            raise ValueError("Boolean Body does not contain finite native geometry")
        axial = (vertices - start) @ axes[:, 0]
        if not np.allclose([axial.min(), axial.max()], [0., length], atol=1e-5, rtol=0):
            raise ValueError("Boolean Body changes the axial span of the approved gross section")
    return start, start+length*axes[:,0], axes, properties


def closest_stations(first, second):
    a, b = first[:2]
    c, d = second[:2]
    u, v = b-a, d-c
    candidates = [(t, np.clip((a+t*u-c)@v/(v@v), 0, 1)) for t in (0., 1.)]
    candidates.extend((np.clip((c+s*v-a)@u/(u@u), 0, 1), s) for s in (0., 1.))
    pair, _, rank, _ = np.linalg.lstsq(np.column_stack((u, -v)), c-a, rcond=None)
    if rank == 2 and np.all((pair >= 0) & (pair <= 1)):
        candidates.append(tuple(pair))
    return min((float(np.linalg.norm(a+t*u-c-s*v)), round(float(t), 9), round(float(s), 9))
               for t, s in candidates)


def local_stiffness(length, properties):
    area, iy, iz, torsion = properties
    stiffness = np.zeros((12, 12))
    pair = np.array([[1., -1.], [-1., 1.]])/length
    for indices, rigidity in (([0, 6], STEEL_E*area), ([3, 9], STEEL_E/2.6*torsion)):
        stiffness[np.ix_(indices, indices)] = rigidity*pair
    l = length
    bending = np.array([[12, 6*l, -12, 6*l], [6*l, 4*l*l, -6*l, 2*l*l],
                        [-12, -6*l, 12, -6*l], [6*l, 2*l*l, -6*l, 4*l*l]])/l**3
    stiffness[np.ix_([1, 5, 7, 11], [1, 5, 7, 11])] = STEEL_E*iz*bending
    signs = np.array([1, -1, 1, -1])
    stiffness[np.ix_([2, 4, 8, 10], [2, 4, 8, 10])] = STEEL_E*iy*bending*np.outer(signs, signs)
    return stiffness


def rigid_offset(offset):
    x, y, z = offset
    transfer = np.eye(6)
    transfer[:3,3:] = [[0, z, -y], [-z, 0, x], [y, -x, 0]]
    return transfer


def solve(members, joints, supports, loads, mesh, restraint_masks=None):
    stations = {guid: {0., 1.} for guid in members}
    for a, b in joints:
        stations[a[0]].add(a[1])
        stations[b[0]].add(b[1])
    coordinates = {}
    for guid, fractions in stations.items():
        start, end = members[guid][:2]
        for a, b in zip(sorted(fractions), sorted(fractions)[1:]):
            pieces = math.ceil((b-a)*np.linalg.norm(end-start)/mesh)
            fractions.update(float(t) for t in np.linspace(a, b, pieces+1)[1:-1])
        coordinates.update({(guid, t): start+t*(end-start) for t in sorted(fractions)})
    parent = dict(zip(coordinates, coordinates))

    def root(key):
        while parent[key] != key:
            parent[key] = parent[parent[key]]
            key = parent[key]
        return key

    for a, b in joints:
        parent[root(b)] = root(a)
    for guid, fractions in stations.items():
        if len({root((guid,t)) for t in fractions}) != len(fractions):
            raise ValueError(f"joint constraints collapse distinct stations on {guid}")
    groups = defaultdict(list)
    for key, xyz in coordinates.items():
        groups[root(key)].append(xyz)
    nodes = {key: i for i, key in enumerate(groups)}
    centers = np.array([np.mean(points, axis=0) for points in groups.values()])
    fixed_nodes = defaultdict(lambda: np.zeros(6, dtype=bool))
    for key in supports:
        index = nodes[root(key)]
        if index in fixed_nodes and not np.allclose(centers[index], coordinates[key], atol=1e-7, rtol=0):
            raise ValueError("One connection group has supports at distinct points")
        centers[index] = coordinates[key]
        fixed_nodes[index] |= restraint_masks[key] if restraint_masks is not None else True
    if not fixed_nodes:
        raise ValueError("no fixed column bases")
    rows, cols, data = [], [], []
    force = np.zeros(6*len(nodes))
    adjacency = defaultdict(set)
    transfers = {}
    for key, xyz in coordinates.items():
        number = nodes[root(key)]
        transfers[key] = (number, rigid_offset(xyz-centers[number]))
    for guid, fractions in stations.items():
        start, end, axes, properties = members[guid]
        length = np.linalg.norm(end-start)
        qx, qy, qz = axes.T @ loads.get(guid, np.zeros(3))
        rotate = np.kron(np.eye(2), axes.T)
        for a, b in zip(sorted(fractions), sorted(fractions)[1:]):
            n1, t1 = transfers[guid, a]
            n2, t2 = transfers[guid, b]
            if n1 == n2:
                raise ValueError(f"connection collapses a member segment: {guid}")
            adjacency[n1].add(n2)
            adjacency[n2].add(n1)
            transfer = np.zeros((12,12))
            transfer[:6,:6], transfer[6:,6:] = rotate @ t1, rotate @ t2
            l = (b-a)*length
            k = transfer.T @ local_stiffness(l, properties) @ transfer
            f = transfer.T @ (l/2*np.array(
                [qx, qy, qz, 0, -qz*l/6, qy*l/6, qx, qy, qz, 0, qz*l/6, -qy*l/6]))
            idx = np.r_[np.arange(6*n1, 6*n1+6), np.arange(6*n2, 6*n2+6)]
            rows.extend(np.repeat(idx,12))
            cols.extend(np.tile(idx,12))
            data.extend(k.ravel())
            np.add.at(force, idx, f)
    reached = set(fixed_nodes)
    frontier = list(reached)
    while frontier:
        neighbors = adjacency[frontier.pop()]-reached
        frontier.extend(neighbors)
        reached.update(neighbors)
    missing = sorted({guid for (guid, t), (n, _) in transfers.items() if n not in reached})
    if missing:
        raise ValueError(f"{len(missing)} members have no path to a fixed base: {', '.join(missing[:12])}")
    k = coo_matrix((data,(rows,cols)), shape=(len(force),len(force))).tocsr()
    fixed = np.zeros((len(nodes), 6), dtype=bool)
    for i, mask in fixed_nodes.items():
        fixed[i] = mask
    free = ~fixed.ravel()
    u = np.zeros(len(force))
    minimum_pivot = None
    if free.any():
        reduced = k[free][:,free]
        diagonal = reduced.diagonal()
        if not np.isfinite(diagonal).all() or np.any(diagonal <= 0):
            raise ValueError("Frame contains a free degree of freedom with no positive stiffness")
        scale_factors = 1 / np.sqrt(diagonal)
        scale_matrix = diags(scale_factors, format="csc")
        scaled = (scale_matrix @ reduced @ scale_matrix).tocsc()
        try:
            factor = splu(scaled)
        except RuntimeError as error:
            raise ValueError("Frame constraints leave a mechanism or singular stiffness") from error
        minimum_pivot = float(np.min(np.abs(factor.U.diagonal())))
        # Unit-diagonal scaling avoids comparing rotational and translational units directly.
        if not math.isfinite(minimum_pivot) or minimum_pivot < 1e-11:
            raise ValueError("Frame constraints leave a mechanism or numerically unresolved stiffness")
        u[free] = scale_factors * factor.solve(scale_factors * force[free])
    r = k@u-force
    scale = max(1., np.linalg.norm(force, ord=1))
    if not np.isfinite(u).all() or np.max(np.abs(r[free]), initial=0) > 1e-7*scale:
        raise ValueError("free frame equilibrium failed")
    reaction = np.where(free, 0., r).reshape(-1,6)
    balance = force.reshape(-1,6)+reaction
    force_error = balance[:,:3].sum(axis=0)
    relative_centers = centers-centers[0]
    moment_error = (balance[:,3:]+np.cross(relative_centers,balance[:,:3])).sum(axis=0)
    if np.linalg.norm(force_error) > 1e-7*scale or np.linalg.norm(moment_error) > 1e-7*scale*max(1.,np.ptp(centers,axis=0).max()):
        raise ValueError("global force or moment balance failed")
    samples = defaultdict(list)
    for (guid,t), (n,transfer) in transfers.items():
        samples[guid].append({"stationFraction":t, "worldPositionM":coordinates[guid,t].tolist(),
                              "translationM": (transfer @ u[6*n:6*n+6])[:3].tolist()})
    return {
        "appliedForceN":force.reshape(-1,6)[:,:3].sum(axis=0).tolist(),
        "forceBalanceErrorN":force_error.tolist(), "momentBalanceErrorNm":moment_error.tolist(),
        "minimumScaledStiffnessPivot":minimum_pivot,
        "columnBaseReactions":[{"node":i, "columnGlobalIds":sorted({key[0] for key in supports
                                                                   if nodes[root(key)] == i}),
                                "worldPositionM":centers[i].tolist(),
                                "restrainedDofs":fixed[i].tolist(),
                                "restrainedMembers":[{"ifcGlobalId":key[0], "stationFraction":key[1]}
                                                     for key in supports if nodes[root(key)] == i],
                                "forceN":reaction[i,:3].tolist(), "momentNm":reaction[i,3:].tolist()}
                               for i in sorted(fixed_nodes)],
        "members":dict(samples),
    }


def engineering_case(path, source_sha):
    data = json.loads(path.read_text())
    required = {"schema", "sourceSha256", "members", "supports", "loads"}
    if (not isinstance(data, dict) or data.keys() - {"grossSectionMembers", "jointStations"} != required
            or data["schema"] != "panai.ifc-building-frame-case.v1" or data["sourceSha256"] != source_sha):
        raise ValueError("Engineering case must identify the source IFC SHA-256 and use schema v1")

    def guid(value):
        if not isinstance(value, str) or len(value) != 22 or any(not (c.isascii() and (c.isalnum() or c in "_$")) for c in value):
            raise ValueError("Expected a 22-character IFC GlobalId")
        return value

    if not isinstance(data["members"], list) or not data["members"]:
        raise ValueError("List the reviewed frame member GlobalIds")
    members = {guid(value) for value in data["members"]}
    if len(members) != len(data["members"]):
        raise ValueError("Repeated frame member GlobalId")
    gross_list = data.get("grossSectionMembers", [])
    if not isinstance(gross_list, list):
        raise ValueError("Gross-section approvals must be a list of selected member GlobalIds")
    gross_sections = {guid(value) for value in gross_list}
    if not gross_sections <= members or len(gross_sections) != len(gross_list):
        raise ValueError("Gross-section approvals must identify unique selected frame members")
    if any(not isinstance(data[key], list) or not data[key] for key in ("supports", "loads")):
        raise ValueError("Engineering case requires nonempty support and load lists")
    restraints, loads = {}, {}
    for support in data["supports"]:
        if not isinstance(support, dict) or support.keys() != {"ifcGlobalId", "stationFraction", "restrainedDofs"}:
            raise ValueError("Expected a support GlobalId, endpoint and six restraint flags")
        member_id, station, mask = guid(support["ifcGlobalId"]), support["stationFraction"], support["restrainedDofs"]
        if (member_id not in members or type(station) not in (int, float) or station not in (0, 1)
                or not isinstance(mask, list) or len(mask) != 6 or any(type(flag) is not bool for flag in mask)
                or not any(mask) or (member_id, station) in restraints):
            raise ValueError("Support must identify a unique selected member endpoint and restrain at least one DOF")
        restraints[member_id, float(station)] = np.asarray(mask)
    for load in data["loads"]:
        if not isinstance(load, dict) or load.keys() != {"ifcGlobalId", "forceNPerM"}:
            raise ValueError("Expected a load GlobalId and a three-component line force")
        member_id, force = guid(load["ifcGlobalId"]), load["forceNPerM"]
        if (member_id not in members or member_id in loads or not isinstance(force, list) or len(force) != 3
                or any(type(value) not in (int, float) or not math.isfinite(value) for value in force)):
            raise ValueError("Load must identify a unique selected member and finite world components")
        loads[member_id] = np.asarray(force, dtype=float)
    if not any(np.any(force) for force in loads.values()):
        raise ValueError("Engineering case must have at least one nonzero load")
    overrides = {}
    stations = data.get("jointStations", [])
    if not isinstance(stations, list):
        raise ValueError("Joint station overrides must be a list")
    for row in stations:
        if not isinstance(row, dict) or row.keys() != {"ifcRelationId", "relatingStation", "relatedStation"}:
            raise ValueError("Expected a relation GlobalId and two station fractions")
        relation_id = guid(row["ifcRelationId"])
        pair = (row["relatingStation"], row["relatedStation"])
        if relation_id in overrides or any(type(t) not in (float, int) or not 0 <= t <= 1 for t in pair):
            raise ValueError("Joint overrides require unique relationships and fractions in [0, 1]")
        overrides[relation_id] = tuple(round(float(t), 9) for t in pair)
    return members, restraints, loads, gross_sections, overrides


def run(args):
    with args.source.open("rb") as source:
        sha = hashlib.file_digest(source, "sha256").hexdigest()
    selected, masks, specified_loads, gross_sections, overrides = (
        engineering_case(args.engineering_case, sha) if args.engineering_case else (None, None, {}, set(), {})
    )
    model = ifcopenshell.open(str(args.source))
    scale = unit.calculate_unit_scale(model)
    members, supports, loads = {}, [], {}
    rejected = []
    level_matches = set()
    for entity in (*model.by_type("IfcBeam"), *model.by_type("IfcColumn"), *model.by_type("IfcMember")):
        guid = entity.GlobalId
        if selected is not None and guid not in selected:
            continue
        try:
            first, second, axes, section = member(entity, scale, use_gross_section=guid in gross_sections)
        except (AttributeError, ValueError) as error:
            rejected.append((guid, str(error)))
            continue
        members[guid] = first, second, axes, section
        if selected is not None:
            continue
        if entity.is_a("IfcColumn"):
            t, lower = min(enumerate((first, second)), key=lambda pair: pair[1][2])
            if abs(lower[2]-args.base_elevation_m) <= args.base_tolerance_m:
                supports.append((guid, float(t)))
        elif not args.load_elevation_m:
            loads[guid] = np.asarray(args.line_load_n_m)
        else:
            for level in args.load_elevation_m:
                if max(abs(first[2]-level),abs(second[2]-level)) <= args.load_elevation_tolerance_m:
                    loads[guid] = np.asarray(args.line_load_n_m)
                    level_matches.add(level)
    if rejected:
        raise ValueError(f"{len(rejected)} unsupported IFC members; first entries: {rejected[:8]}")
    if selected is not None:
        if missing := selected - members.keys():
            raise ValueError(f"{len(missing)} selected IDs are not IFC beams, columns or members: {sorted(missing)[:8]}")
        supports, loads = list(masks), specified_loads
    elif not loads or level_matches != set(args.load_elevation_m):
        raise ValueError("no load-bearing members at one or more selected load elevations")
    joints, matches, distant = [], [], []
    for rel in model.by_type("IfcRelConnectsElements"):
        a, b = rel.RelatingElement.GlobalId, rel.RelatedElement.GlobalId
        if a == b or a not in members or b not in members:
            continue
        reviewed = rel.GlobalId in overrides
        if reviewed:
            t, s = overrides.pop(rel.GlobalId)
            first, last = members[a][:2]
            other_first, other_last = members[b][:2]
            gap = float(np.linalg.norm(first + t*(last-first) - other_first - s*(other_last-other_first)))
        else:
            gap, t, s = closest_stations(members[a], members[b])
        record = {"ifcRelationId":rel.GlobalId, "from":a, "to":b, "axisGapM":gap,
                  "relatingStation":t, "relatedStation":s, "reviewedStations":reviewed}
        if gap <= args.connection_tolerance_m or math.isclose(
            gap, args.connection_tolerance_m, rel_tol=0., abs_tol=1e-8
        ):
            joints.append(((a,t),(b,s)))
            matches.append(record)
        else:
            if reviewed:
                raise ValueError(f"Reviewed joint {rel.GlobalId} exceeds connection tolerance")
            distant.append(record)
    if overrides:
        raise ValueError(f"Joint overrides do not identify selected IFC member connections: {sorted(overrides)[:8]}")
    result = solve(members, joints, supports, loads, args.mesh_m, masks)
    result.update(schema="panai.ifc-building-frame.v1", sourceSha256=sha, model="linear 3D elastic steel frame",
                  lineLoadNPerM=args.line_load_n_m, meshM=args.mesh_m, baseElevationM=args.base_elevation_m,
                  loadElevationsM=args.load_elevation_m, loadElevationToleranceM=args.load_elevation_tolerance_m,
                  loadedMemberGlobalIds=sorted(loads),
                  baseToleranceM=args.base_tolerance_m, connectionToleranceM=args.connection_tolerance_m,
                  acceptedRelations=matches, rejectedDistantRelations=distant)
    if args.engineering_case:
        result["engineeringCaseSha256"] = hashlib.sha256(args.engineering_case.read_bytes()).hexdigest()
        result["grossSectionMembers"] = sorted(gross_sections)
        result["memberLineLoadsNPerM"] = {guid: force.tolist() for guid, force in loads.items()}
        del result["lineLoadNPerM"]
    with args.output.open("x") as output:
        json.dump(result, output, allow_nan=False, indent=2)
        output.write("\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    boundary = parser.add_mutually_exclusive_group(required=True)
    boundary.add_argument("--base-elevation-m", type=float)
    boundary.add_argument("--engineering-case", type=Path)
    parser.add_argument("--base-tolerance-m", type=float, default=0.01)
    parser.add_argument("--connection-tolerance-m", type=float, default=0.30)
    parser.add_argument("--mesh-m", type=float, default=0.50)
    parser.add_argument("--load-elevation-m", type=float, action="append", default=[])
    parser.add_argument("--load-elevation-tolerance-m", type=float, default=0.01)
    parser.add_argument("--line-load-n-m", type=float, nargs=3, default=[0.,0.,-1000.],
                        metavar=("X", "Y", "Z"))
    args = parser.parse_args()
    elevation = [] if args.base_elevation_m is None else [args.base_elevation_m]
    if not all(math.isfinite(v) for v in [*elevation, *args.load_elevation_m, *args.line_load_n_m]):
        parser.error("elevations and line load must be finite")
    if args.engineering_case and (args.load_elevation_m or args.line_load_n_m != [0.,0.,-1000.]):
        parser.error("an engineering case supplies its own member loads")
    if not all(math.isfinite(v) and v > 0 for v in
               (args.mesh_m,args.connection_tolerance_m,args.base_tolerance_m,args.load_elevation_tolerance_m)):
        parser.error("mesh size and tolerances must be positive and finite")
    try:
        run(args)
    except (ValueError, OSError) as error:
        parser.exit(1, f"Frame analysis failed: {error}\n")


if __name__ == "__main__":
    main()
