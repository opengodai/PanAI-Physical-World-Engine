"""Build a native finite-element cantilever from an explicit IFC beam axis."""

import json
import math
import os
from pathlib import Path
import re
import runpy
import subprocess
import tempfile


WRITE_MED = """
import json, sys
import medcoupling as med

data = json.loads(sys.argv[1])
points = data["nodesM"]
mesh = med.MEDCouplingUMesh.New("IFC_BEAM", 1)
coords = med.DataArrayDouble([item for p in points for item in p], len(points), 3)
mesh.setCoords(coords)
mesh.allocateCells(len(points) - 1)
for index in range(len(points) - 1):
    mesh.insertNextCell(med.NORM_SEG2, [index, index + 1])
mesh.finishInsertingCells()
model = med.MEDFileUMesh.New()
model.setMeshAtLevel(0, mesh)
segments = med.DataArrayInt(list(range(len(points) - 1)))
segments.setName("BEAM")
model.setGroupsAtLevel(0, [segments])
groups = []
for name, node in (("FIXED", 0), ("TIP", len(points) - 1)):
    group = med.DataArrayInt([node])
    group.setName(name)
    groups.append(group)
model.setGroupsAtLevel(1, groups)
model.write(sys.argv[2], 2)
"""


def axis_points(model, guid):
    import numpy as np
    from ifcopenshell.util.placement import get_local_placement
    from ifcopenshell.util.unit import calculate_unit_scale

    beam = model.by_guid(guid)
    if not beam or not beam.is_a("IfcBeam") or beam.Representation is None:
        raise ValueError("Select an IFC beam with an explicit Axis representation")
    axes = [rep for rep in beam.Representation.Representations if rep.RepresentationIdentifier == "Axis"]
    if len(axes) != 1 or len(axes[0].Items) != 1:
        raise ValueError("Select one unambiguous straight IFC beam axis")
    axis = axes[0].Items[0]
    if axis.is_a("IfcPolyline"):
        points = [point.Coordinates for point in axis.Points]
    elif axis.is_a("IfcIndexedPolyCurve") and not axis.Segments:
        points = axis.Points.CoordList
    else:
        raise ValueError("Expected a straight IfcPolyline or IfcIndexedPolyCurve axis")
    if len(points) != 2 or any(len(point) not in (2, 3) for point in points):
        raise ValueError("The beam axis must have exactly two endpoints")
    scale = calculate_unit_scale(model)
    transformed = get_local_placement(beam.ObjectPlacement)
    local = [np.array([*point, *([0.] if len(point) == 2 else []), 1.]) for point in points]
    endpoints = np.array([(transformed @ point)[:3] * scale for point in local])
    if not np.isfinite(endpoints).all() or not math.isfinite(scale) or scale <= 0 or np.max(np.abs(endpoints)) > 1e7:
        raise ValueError("The IFC beam placement or unit scale is invalid")
    delta = endpoints[1] - endpoints[0]
    length = float(np.linalg.norm(delta))
    if not .001 <= length <= 10000:
        raise ValueError("The physical beam axis length must be between 1 mm and 10 km")
    return endpoints, delta / length, length, scale


def aster_deck(young, poisson, width, height, orientation, force):
    return f"""DEBUT()
mesh=LIRE_MAILLAGE(FORMAT='MED', UNITE=20)
model=AFFE_MODELE(MAILLAGE=mesh, AFFE=_F(TOUT='OUI', PHENOMENE='MECANIQUE', MODELISATION='POU_D_E'))
mat=DEFI_MATERIAU(ELAS=_F(E={young!r}, NU={poisson!r}))
props=AFFE_MATERIAU(MAILLAGE=mesh, AFFE=_F(TOUT='OUI', MATER=mat))
section=AFFE_CARA_ELEM(MODELE=model,
    POUTRE=_F(GROUP_MA='BEAM', SECTION='RECTANGLE', CARA=('HY','HZ'), VALE=({width!r},{height!r})),
    ORIENTATION=_F(GROUP_MA='BEAM', CARA='VECT_Y', VALE={orientation!r}))
loads=AFFE_CHAR_MECA(MODELE=model,
    DDL_IMPO=_F(GROUP_NO='FIXED', DX=0., DY=0., DZ=0., DRX=0., DRY=0., DRZ=0.),
    FORCE_NODALE=_F(GROUP_NO='TIP', FX={force[0]!r}, FY={force[1]!r}, FZ={force[2]!r}))
result=MECA_STATIQUE(MODELE=model, CHAM_MATER=props, CARA_ELEM=section, EXCIT=_F(CHARGE=loads))
IMPR_RESU(FORMAT='MED', UNITE=80, RESU=_F(RESULTAT=result, NOM_CHAM=('DEPL',), NOM_CHAM_MED=('Bld_DISP',)))
FIN()
"""


def run_job(_backend, _device, request):
    import ifcopenshell
    import numpy as np

    package = Path(__file__).parent
    world = runpy.run_path(str(package / "physical_ai_world.py"))
    case = json.loads(request.read_bytes(), object_pairs_hook=world["unique_object"])
    world["record"](case, ("schemaVersion", "assetId", "modelId", "frameId", "sourceFile", "sourceSha256",
                           "beamGlobalId", "elements", "youngPa", "poisson", "widthM", "heightM", "tipForceN"))
    if type(case["schemaVersion"]) is not int or case["schemaVersion"] != 1:
        raise ValueError("Expected IFC beam input version 1")
    name, guid, checksum = (case[key] for key in ("sourceFile", "beamGlobalId", "sourceSha256"))
    if (not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}\.ifc", name)
            or not isinstance(guid, str) or not re.fullmatch(r"[0-3][A-Za-z0-9_$]{21}", guid)
            or not isinstance(checksum, str) or not re.fullmatch(r"[0-9a-f]{64}", checksum)):
        raise ValueError("Expected an IFC basename, native beam GlobalId and source SHA-256")
    elements = case["elements"]
    if type(elements) is not int or not 1 <= elements <= 96:
        raise ValueError("Provide 1 to 96 beam elements")
    scalar = world["scalar"]
    young = scalar(case["youngPa"], 1e6, 1e13)
    poisson = scalar(case["poisson"], -.9, .49)
    width, height = (scalar(case[key], .001, 10.) for key in ("widthM", "heightM"))
    force = world["vector"](case["tipForceN"], -1e8, 1e8)
    if not any(force):
        raise ValueError("The end force must be nonzero")
    snapshot = runpy.run_path(str(package / "physical_ai_lidar_map.py"))["snapshot"]
    aster = runpy.run_path(str(package / "physical_ai_code_aster_structure.py"))
    executable = Path(os.environ.get("PANAI_CODE_ASTER_EXECUTABLE") or package / "run_aster")
    source = Path(os.environ["PANAI_PHYSICAL_AI_PROJECT_ROOT"]) / "aster-inputs"
    log = "aster-ifc-beam.log"
    with tempfile.TemporaryDirectory(prefix=".ifc-beam-", dir=".") as folder:
        temp = Path(folder).resolve()
        original, deck, mesh, result = (temp / filename for filename in
            ("source.ifc", "beam.comm", "beam.med", "displacement.rmed"))
        snapshot(source, name, original, checksum, 64 * 1024 * 1024)
        model = ifcopenshell.open(str(original))
        endpoints, direction, length, scale = axis_points(model, guid)
        basis = np.eye(3)[int(np.argmin(np.abs(direction)))]
        orientation = basis - direction * np.dot(basis, direction)
        orientation /= np.linalg.norm(orientation)
        nodes = np.linspace(endpoints[0], endpoints[1], elements + 1).tolist()
        info = {"schema": "panai.ifc-aster-beam.v1", "assetId": case["assetId"],
                "modelId": case["modelId"], "frameId": case["frameId"], "beamGlobalId": guid,
                "sourceSha256": checksum, "ifcSchema": model.schema, "ifcLengthScaleM": scale,
                "endpointsM": endpoints.tolist(), "lengthM": length, "elements": elements}
        subprocess.run([executable.with_name("python"), "-I", "-B", "-c", WRITE_MED,
                        json.dumps({"nodesM": nodes}, allow_nan=False), mesh], timeout=30, check=True)
        text = aster_deck(young, poisson, width, height, tuple(map(float, orientation)), force)
        aster["restricted_deck"](text)
        deck.write_text(text, encoding="utf-8")
        metrics = aster["solve_structure"](executable, deck, mesh, result, log)
        if metrics["nodeCount"] != elements + 1:
            raise ValueError("The Code_Aster result does not preserve the generated beam mesh")
        for path in (original, deck, mesh, result):
            path.rename(path.name)
    info.update(metrics, meshFile=mesh.name, displacementFile=result.name, fixedNode=0, tipNode=elements)
    report = "ifc-beam-analysis.json"
    Path(report).write_text(json.dumps(info, allow_nan=False), encoding="utf-8")
    return {**info, "files": [request.name, original.name, deck.name, mesh.name, result.name, log, report]}
