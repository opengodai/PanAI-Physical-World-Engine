"""Check the frame CLI with a two-storey IFC and independent equilibrium values."""

import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys

import ifcopenshell
from ifcopenshell.guid import new


def fixture(path):
    model = ifcopenshell.file(schema="IFC4")
    make = model.create_entity
    world = make("IfcAxis2Placement3D", make("IfcCartesianPoint", (0., 0., 0.)))
    context = make("IfcGeometricRepresentationContext", None, "Model", 3, 1e-7, world)
    metres = make("IfcSIUnit", UnitType="LENGTHUNIT", Name="METRE")
    make("IfcProject", GlobalId=new(), Name="Two-storey check", RepresentationContexts=[context],
         UnitsInContext=make("IfcUnitAssignment", [metres]))
    profile = make("IfcIShapeProfileDef", ProfileType="AREA", OverallWidth=.2,
                   OverallDepth=.3, WebThickness=.008, FlangeThickness=.012)

    def build(kind, name, z, direction, length):
        origin = make("IfcCartesianPoint", (0., 0., z))
        axis = make("IfcAxis2Placement3D", origin, make("IfcDirection", direction),
                    make("IfcDirection", (0., 1., 0.)))
        solid = make("IfcExtrudedAreaSolid", profile, world, make("IfcDirection", (0., 0., 1.)), length)
        rep = make("IfcShapeRepresentation", context, "Body", "SweptSolid", [solid])
        return make(kind, GlobalId=new(), Name=name, ObjectPlacement=make("IfcLocalPlacement", None, axis),
                    Representation=make("IfcProductDefinitionShape", None, None, [rep]))

    bottom = build("IfcColumn", "Base column", 0., (0., 0., 1.), 3.)
    top = build("IfcColumn", "Upper column", 3., (0., 0., 1.), 3.)
    lower_beam = build("IfcBeam", "Lower beam", 3., (1., 0., 0.), 2.)
    upper_beam = build("IfcBeam", "Upper beam", 6., (1., 0., 0.), 2.)
    for first, second in [(bottom, top), (bottom, lower_beam), (top, upper_beam)]:
        make("IfcRelConnectsElements", GlobalId=new(), RelatingElement=first, RelatedElement=second)
    model.write(str(path))
    return bottom.GlobalId, top.GlobalId, lower_beam.GlobalId, upper_beam.GlobalId


def verify(output):
    output.mkdir()
    source = output/"two-storey.ifc"
    bottom, top, lower_beam, upper_beam = fixture(source)
    cli = Path(__file__).resolve().parents[1]/"cae/advanced/ifc_building_frame.py"
    for name, selected, load, expected in [
        ("top-load", [6], [0, 0, -1000], [0, 0, 2000]),
        ("both-load", [3, 6], [0, 150, -1000], [0, -600, 4000]),
    ]:
        result = output/f"{name}.json"
        command = [sys.executable, "-B", str(cli), str(source), str(result), "--base-elevation-m", "0",
                   "--line-load-n-m", *map(str, load)]
        for elevation in selected:
            command.extend(["--load-elevation-m", str(elevation)])
        subprocess.run(command, check=True, timeout=30)
        receipt = json.loads(result.read_text())
        assert set(receipt["members"]) == {bottom, top, lower_beam, upper_beam}
        assert len(receipt["acceptedRelations"]) == 3 and not receipt["rejectedDistantRelations"]
        assert set(receipt["loadedMemberGlobalIds"]) == (
            {upper_beam} if name == "top-load" else {lower_beam, upper_beam})
        reaction, = receipt["columnBaseReactions"]
        assert reaction["columnGlobalIds"] == [bottom]
        assert all(math.isclose(a, b, abs_tol=1e-6) for a, b in zip(reaction["forceN"], expected))
        assert max(map(abs, receipt["forceBalanceErrorN"]+receipt["momentBalanceErrorNm"])) < 1e-6
        if name == "top-load":
            area = 2*.2*.012 + (.3-2*.012)*.008
            shortening = -2000*6/(210e9*area)
            assert math.isclose(receipt["members"][top][-1]["translationM"][2], shortening, rel_tol=1e-7)
        print(name, reaction["forceN"], receipt["momentBalanceErrorNm"])

    case = output/"explicit-case.json"
    source_model = ifcopenshell.open(str(source))
    top_relation, = [rel for rel in source_model.by_type("IfcRelConnectsElements")
                     if rel.RelatedElement.GlobalId == upper_beam]
    document = {
        "schema": "panai.ifc-building-frame-case.v1",
        "sourceSha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "members": [bottom, top, lower_beam, upper_beam],
        "supports": [
            {"ifcGlobalId": bottom, "stationFraction": 0, "restrainedDofs": [True]*6},
            {"ifcGlobalId": upper_beam, "stationFraction": 1,
             "restrainedDofs": [False, False, True, False, False, False]},
        ],
        "loads": [{"ifcGlobalId": upper_beam, "forceNPerM": [0, 0, -1000]}],
        "jointStations": [{"ifcRelationId": top_relation.GlobalId, "relatingStation": 1, "relatedStation": 0}],
    }
    case.write_text(json.dumps(document))
    explicit = output/"explicit-result.json"
    argv = [sys.executable, "-B", str(cli), str(source), str(explicit), "--engineering-case", str(case)]
    subprocess.run(argv, check=True, timeout=30)
    receipt = json.loads(explicit.read_text())
    reviewed, = [row for row in receipt["acceptedRelations"] if row["reviewedStations"]]
    assert reviewed["ifcRelationId"] == top_relation.GlobalId
    assert reviewed["relatingStation"] == 1 and reviewed["relatedStation"] == 0
    by_member = {row["restrainedMembers"][0]["ifcGlobalId"]: row for row in receipt["columnBaseReactions"]}
    assert by_member.keys() == {bottom, upper_beam}
    anchor, prop = by_member[bottom], by_member[upper_beam]
    assert prop["restrainedMembers"] == [{"ifcGlobalId": upper_beam, "stationFraction": 1.}]
    assert prop["forceN"][0] == prop["forceN"][1] == 0 and prop["momentNm"] == [0., 0., 0.]
    assert 0. < prop["forceN"][2] < 2000.
    assert math.isclose(anchor["forceN"][2] + prop["forceN"][2], 2000., abs_tol=1e-6)
    assert abs(receipt["members"][upper_beam][-1]["translationM"][2]) < 1e-10
    print("explicit-case", anchor["forceN"], prop["forceN"])
    mechanism = output/"mechanism-case.json"
    mechanism_result = output/"mechanism-result.json"
    incomplete = dict(document, supports=[
        {"ifcGlobalId": bottom, "stationFraction": 0,
         "restrainedDofs": [True, True, True, False, False, False]},
    ])
    mechanism.write_text(json.dumps(incomplete))
    rejected = subprocess.run(
        [sys.executable, "-B", str(cli), str(source), str(mechanism_result), "--engineering-case", str(mechanism)],
        capture_output=True, text=True, timeout=30,
    )
    assert rejected.returncode == 1 and "mechanism" in rejected.stderr and not mechanism_result.exists()
    print("Unrestrained frame rotations rejected")
    document["sourceSha256"] = "0"*64
    bad = output/"wrong-source-case.json"
    bad.write_text(json.dumps(document))
    rejected = subprocess.run([*argv[:-1], str(bad)], capture_output=True, text=True, timeout=30)
    assert rejected.returncode == 1 and "source IFC SHA-256" in rejected.stderr

    trimmed = output/"boolean.ifc"
    model = ifcopenshell.open(str(source))
    beam = model.by_guid(upper_beam)
    body, = beam.Representation.Representations
    original, = body.Items
    cutter_origin = model.create_entity("IfcCartesianPoint", (0.04, 0., 1.95))
    cutter_axis = model.create_entity("IfcAxis2Placement3D", cutter_origin)
    cutter_profile = model.create_entity("IfcCircleProfileDef", ProfileType="AREA", Radius=.02)
    cutter = model.create_entity("IfcExtrudedAreaSolid", cutter_profile, cutter_axis,
                                 original.ExtrudedDirection, .10)
    body.Items = [model.create_entity("IfcBooleanResult", "DIFFERENCE", original, cutter)]
    body.RepresentationType = "CSG"
    model.write(str(trimmed))
    document["sourceSha256"] = hashlib.sha256(trimmed.read_bytes()).hexdigest()
    unapproved = output/"boolean-unapproved.json"
    unapproved.write_text(json.dumps(document))
    result = output/"boolean-result.json"
    command = [sys.executable, "-B", str(cli), str(trimmed), str(result), "--engineering-case"]
    rejected = subprocess.run([*command, str(unapproved)], capture_output=True, text=True, timeout=30)
    assert rejected.returncode == 1 and "requires a single extruded Body" in rejected.stderr
    document["grossSectionMembers"] = [upper_beam]
    approved = output/"boolean-approved.json"
    approved.write_text(json.dumps(document))
    subprocess.run([*command, str(approved)], check=True, timeout=30)
    trimmed_result = json.loads(result.read_text())
    assert trimmed_result["grossSectionMembers"] == [upper_beam]
    assert trimmed_result["members"] == receipt["members"]
    print("Boolean Body rejected without gross-section approval and verified with approval")


if __name__ == "__main__":
    verify(Path(sys.argv[1]))
