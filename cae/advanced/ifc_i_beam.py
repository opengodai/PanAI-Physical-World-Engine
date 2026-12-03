"""Mesh a straight IFC I-section and run a PanAI solid cantilever test."""

import argparse
import hashlib
import json
import math
from pathlib import Path
import runpy
import subprocess

import ifcopenshell
from ifcopenshell.util import placement, unit
import numpy as np


STEEL_E = 210e9


def member(source, guid):
    model = ifcopenshell.open(str(source))
    return member_from_model(model, model.by_guid(guid), unit.calculate_unit_scale(model))


def member_from_model(model, beam, metres):
    if not beam.is_a("IfcBeam") or not beam.ObjectPlacement or not beam.Representation:
        raise ValueError("Expected a placed IfcBeam with a Body representation")
    items = [item for rep in beam.Representation.Representations
             if rep.RepresentationIdentifier == "Body" for item in rep.Items]
    if len(items) != 1 or not items[0].is_a("IfcExtrudedAreaSolid"):
        raise ValueError("The Body must contain one direct extruded solid")
    solid = items[0]
    profile = solid.SweptArea
    if profile.is_a() != "IfcIShapeProfileDef" or any(
        getattr(profile, attribute, None) for attribute in ("FilletRadius", "FlangeEdgeRadius", "FlangeSlope")
    ):
        raise ValueError("Expected a symmetric I-section with sharp corners and parallel flange faces")
    if not np.allclose(solid.ExtrudedDirection.DirectionRatios, (0, 0, 1)):
        raise ValueError("The extrusion must follow the local section normal")
    w, h, web, flange, length = [float(v) * metres for v in (
        profile.OverallWidth, profile.OverallDepth, profile.WebThickness,
        profile.FlangeThickness, solid.Depth)]
    if not all(math.isfinite(v) and v > 0 for v in (w, h, web, flange, length)) or web >= w or 2 * flange >= h:
        raise ValueError("The IFC dimensions do not form a valid I-section")
    transform = placement.get_local_placement(beam.ObjectPlacement)
    if solid.Position:
        transform = transform @ placement.get_axis2placement(solid.Position)
    if profile.Position:
        transform = transform @ placement.get_axis2placement(profile.Position)
    transform[:3, 3] *= metres
    basis = transform[:3, :3]
    if not np.all(np.isfinite(transform)) or not np.allclose(basis.T @ basis, np.eye(3), atol=1e-8):
        raise ValueError("The IFC placement must be a finite rigid transform")
    return {
        "globalId": beam.GlobalId, "entityId": beam.id(), "name": beam.Name, "ifcSchema": model.schema,
        "sectionName": profile.ProfileName, "widthM": w, "depthM": h, "webM": web,
        "flangeM": flange, "lengthM": length, "worldFromSection": transform.tolist(),
    }


def geometry(section, size):
    w, h, web = [section[key] / 2 for key in ("widthM", "depthM", "webM")]
    f = section["flangeM"]
    points = [(-w, -h), (w, -h), (w, -h+f), (web, -h+f), (web, h-f), (w, h-f),
              (w, h), (-w, h), (-w, h-f), (-web, h-f), (-web, -h+f), (-w, -h+f)]
    geo = [f"Point({i}) = {{{x:.12g}, {y:.12g}, 0, {size:.12g}}};"
           for i, (x, y) in enumerate(points, 1)]
    geo.extend(f"Line({i}) = {{{i}, {i%12+1}}};" for i in range(1, 13))
    edges = ", ".join(map(str, range(1, 13)))
    sides = ", ".join(f"part[{i}]" for i in range(2, 14))
    geo.extend([
        f"Curve Loop(1) = {{{edges}}};",
        "Plane Surface(1) = {1};",
        f"part[] = Extrude {{0, 0, {section['lengthM']:.12g}}} {{ Surface{{1}}; }};",
        'Physical Surface("FIXED", 1) = {1};',
        'Physical Surface("LOADED", 2) = {part[0]};',
        f'Physical Surface("SIDES", 3) = {{{sides}}};',
        'Physical Volume("STEEL", 1) = {part[1]};',
        "Mesh.ElementOrder = 1;",
        "Mesh.MshFileVersion = 2.2;",
    ])
    return "\n".join(geo) + "\n"


def run_tool(argv, directory, log):
    with (directory / log).open("w") as output:
        subprocess.run(argv, cwd=directory, stdout=output, stderr=subprocess.STDOUT,
                       check=True, timeout=100)


def aster_deck(traction):
    fx, fy, fz = map(float, traction)
    return f"""DEBUT()
mesh=LIRE_MAILLAGE(FORMAT='MED', UNITE=20)
model=AFFE_MODELE(MAILLAGE=mesh, AFFE=_F(TOUT='OUI', PHENOMENE='MECANIQUE', MODELISATION='3D'))
steel=DEFI_MATERIAU(ELAS=_F(E={STEEL_E!r}, NU=0.3))
material=AFFE_MATERIAU(MAILLAGE=mesh, AFFE=_F(TOUT='OUI', MATER=steel))
forces=AFFE_CHAR_MECA(MODELE=model, DDL_IMPO=_F(GROUP_MA='FIXED', DX=0., DY=0., DZ=0.),
    FORCE_FACE=_F(GROUP_MA='LOADED', FX={fx!r}, FY={fy!r}, FZ={fz!r}))
result=MECA_STATIQUE(MODELE=model, CHAM_MATER=material, EXCIT=_F(CHARGE=forces), SOLVEUR=_F(METHODE='MUMPS'))
IMPR_RESU(FORMAT='MED', UNITE=80, RESU=_F(RESULTAT=result, NOM_CHAM=('DEPL',), NOM_CHAM_MED=('Bld_DISP',)))
FIN()
"""


def solve(source, guid, gmsh, solver, out, size, force):
    if not all(math.isfinite(x) and x > 0 for x in (size, force)):
        raise ValueError("Mesh size and load magnitude must be positive finite values")
    section = member(source, guid)
    basis = np.array(section["worldFromSection"])[:3, :3]
    load = np.array([0., 0., -force])
    local = basis.T @ load
    w, h, web, f, length = [section[k] for k in ("widthM", "depthM", "webM", "flangeM", "lengthM")]
    area = 2*w*f + web*(h-2*f)
    ix = (w*h**3 - (w-web)*(h-2*f)**3) / 12
    iy = (2*f*w**3 + (h-2*f)*web**3) / 12
    bending = length**3 / (3*STEEL_E) * math.hypot(local[0]/iy, local[1]/ix)
    extension = local[2]*length / (STEEL_E*area)
    reference = math.hypot(bending, extension)
    out.mkdir()
    (out / "member.geo").write_text(geometry(section, size))
    mesh = out / "member.med"
    run_tool([gmsh, "member.geo", "-3", "-format", "med", "-o", mesh, "-v", "2"], out, "gmsh.log")
    location = Path(__file__).resolve()
    adapter = location.parents[2] / "physical-ai/code_aster_structure.py"
    if not adapter.is_file():
        adapter = location.parents[4] / "bin/physical_ai_code_aster_structure.py"
    engine = runpy.run_path(str(adapter))
    deck = aster_deck(local / area)
    engine["restricted_deck"](deck)
    commands = out / "member.comm"
    commands.write_text(deck)
    result = engine["solve_structure"](solver, commands, mesh, out / "displacement.rmed", out / "aster.log")
    if result["nativeDiagnostic"] != "OK" or result["maximumTranslationM"] <= 0:
        raise RuntimeError("Code_Aster did not report a valid nonzero displacement field")
    with source.open("rb") as file:
        source_sha = hashlib.file_digest(file, "sha256").hexdigest()
    report = {
        "section": section, "sourceSha256": source_sha, "endForceWorldN": load.tolist(),
        "sectionAreaM2": area, "meshSizeM": size, "fixity": "fixed section face at local z = 0",
        "material": {"youngPa": STEEL_E, "poisson": .3},
        "eulerBernoulliEndDeflectionM": reference, "nativeResult": result,
    }
    (out / "ifc-analysis.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"{section['name']} {guid}: {result['nodeCount']} solid mesh nodes, "
          f"{result['maximumTranslationM']*1000:.3f} mm peak displacement")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ifc", type=Path)
    parser.add_argument("global_id")
    parser.add_argument("gmsh", type=Path)
    parser.add_argument("solver", type=Path, help="Path to Code_Aster run_aster with MEDCoupling")
    parser.add_argument("output", type=Path, help="New output directory")
    parser.add_argument("--mesh-mm", type=float, default=60.)
    parser.add_argument("--force-n", type=float, default=2000.)
    args = parser.parse_args()
    solve(args.ifc.resolve(), args.global_id, args.gmsh.resolve(), args.solver.resolve(),
          args.output.resolve(), args.mesh_mm/1000., args.force_n)
