"""Read a real non-SI Y-up USD asset and verify its native rigid-box batch conversion."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys

from pxr import Gf, Usd, UsdGeom, UsdPhysics, UsdShade

SOURCE=Path(__file__).resolve().parents[1]/"physical-ai"
sys.path.insert(0,str(SOURCE))
from usd_physics import rigid_box_scene


def fixture(path, articulated=False):
    stage=Usd.Stage.CreateNew(str(path))
    UsdGeom.SetStageUpAxis(stage,UsdGeom.Tokens.y)
    UsdGeom.SetStageMetersPerUnit(stage,.01)
    UsdPhysics.SetStageKilogramsPerUnit(stage,1.)
    scene=UsdPhysics.Scene.Define(stage,"/Physics")
    scene.CreateGravityDirectionAttr(Gf.Vec3f(0,-1,0))
    scene.CreateGravityMagnitudeAttr(981.)
    material=UsdShade.Material.Define(stage,"/Contact")
    props=UsdPhysics.MaterialAPI.Apply(material.GetPrim())
    props.CreateStaticFrictionAttr(.5)
    props.CreateDynamicFrictionAttr(.5)
    props.CreateRestitutionAttr(0.)
    for name,y in (("Lower",10.),("Upper",30.)):
        cube=UsdGeom.Cube.Define(stage,"/"+name)
        cube.CreateSizeAttr(2.)
        position = (50.,80.,0.) if articulated and name=="Upper" else (0.,y,0.)
        cube.AddTranslateOp().Set(Gf.Vec3d(*position))
        cube.AddScaleOp().Set(Gf.Vec3f(20,10,20))
        prim=cube.GetPrim()
        UsdPhysics.RigidBodyAPI.Apply(prim)
        UsdPhysics.CollisionAPI.Apply(prim)
        UsdPhysics.MassAPI.Apply(prim).CreateMassAttr(16.)
        UsdShade.MaterialBindingAPI.Apply(prim).Bind(material,materialPurpose="physics")
    if articulated:
        fixed = UsdPhysics.FixedJoint.Define(stage,"/Fixed")
        fixed.CreateBody1Rel().SetTargets(["/Lower"])
        fixed.CreateLocalPos0Attr(Gf.Vec3f(0,10,0))
        fixed.CreateLocalPos1Attr(Gf.Vec3f(0,0,0))
        hinge = UsdPhysics.RevoluteJoint.Define(stage,"/Hinge")
        hinge.CreateBody0Rel().SetTargets(["/Lower"])
        hinge.CreateBody1Rel().SetTargets(["/Upper"])
        hinge.CreateLocalPos0Attr(Gf.Vec3f(0,70,0))
        hinge.CreateLocalPos1Attr(Gf.Vec3f(-50,0,0))
        hinge.CreateAxisAttr("Z")
        hinge.CreateLowerLimitAttr(-30.)
        hinge.CreateUpperLimitAttr(30.)
    stage.GetRootLayer().Save()


def run(output, chrono, drake):
    output.mkdir()
    source=output/"boxes.usda"
    fixture(source)
    binding={"/Lower":"asset-lower","/Upper":"asset-upper"}
    scene, provenance=rigid_box_scene(source,binding,.002,600)
    assert provenance["sourceSha256"]==hashlib.sha256(source.read_bytes()).hexdigest()
    assert scene["gravityMps2"]==-9.81 and scene["frictionCoefficient"]==.5
    expected={"asset-lower":[0.,0.,.1],"asset-upper":[0.,0.,.3]}
    for box in scene["bodies"]:
        assert box["positionM"]==expected[box["id"]]
        assert box["sizeM"]==[.4,.4,.2]
    request=output/"scene.json"
    request.write_text(json.dumps(scene))
    report={"source":provenance,"sceneSha256":hashlib.sha256(request.read_bytes()).hexdigest(),
            "native":{}}
    worker='from world import run_job;from pathlib import Path;import json,sys;print(json.dumps(run_job(sys.argv[1],"cpu",Path(sys.argv[2]))))'
    for backend, python in (("chrono",chrono),("drake",drake)):
        case=output/backend
        case.mkdir()
        result=subprocess.run([python,"-B","-c",f"import sys;sys.path.insert(0,{str(SOURCE)!r});"+worker,
                               backend,str(request)],cwd=case,capture_output=True,text=True,timeout=30,check=True)
        receipt=json.loads(result.stdout.splitlines()[-1])
        initial=json.loads((case/"world-state.jsonl").read_text().splitlines()[0])
        for identity,pos in expected.items():
            assert initial["bodies"][identity]["positionM"]==pos
            native=receipt["nativeBodies"][identity]
            assert math.isclose(native["massKg"],16,rel_tol=1e-10)
            assert all(math.isclose(a,b,rel_tol=1e-9) for a,b in zip(native["sizeM"],[.4,.4,.2],strict=True))
            for a,b in zip(native["inertiaKgM2"],[16*(.4**2+.2**2)/12,16*(.4**2+.2**2)/12,16*(.4**2+.4**2)/12],strict=True):
                assert math.isclose(a,b,rel_tol=1e-9)
            assert native["staticFriction"]==native["dynamicFriction"]==.5
        report["native"][backend]={"initial":initial["bodies"],"model":receipt["nativeBodies"],
                                  "traceSha256":hashlib.sha256((case/"world-state.jsonl").read_bytes()).hexdigest()}
    # A mismatched friction pair cannot be represented faithfully by the batch adapter.
    stage=Usd.Stage.Open(str(source))
    UsdPhysics.MaterialAPI(stage.GetPrimAtPath("/Contact")).GetDynamicFrictionAttr().Set(.4)
    stage.GetRootLayer().Export(str(output/"mixed.usda"))
    try:
        rigid_box_scene(output/"mixed.usda",binding,.002,600)
    except ValueError:
        report["mixedFrictionRejected"]=True
    else:
        raise AssertionError("mixed static/dynamic friction was silently imported")
    articulated=output/"articulated.usda"
    fixture(articulated,articulated=True)
    passive, source_info = rigid_box_scene(articulated,binding,.002,150)
    passive_path=output/"articulated-scene.json"
    passive_path.write_text(json.dumps(passive))
    report["articulatedSource"]=source_info
    report["articulated"]={}
    for backend,python in (("chrono",chrono),("drake",drake)):
        case=output/(backend+"-joints")
        case.mkdir()
        result=subprocess.run([python,"-B","-c",f"import sys;sys.path.insert(0,{str(SOURCE)!r});"+worker,
                               backend,str(passive_path)],cwd=case,capture_output=True,text=True,timeout=30)
        if result.returncode:
            raise RuntimeError(f"{backend} articulated job failed: {result.stderr[-1200:]}")
        receipt=json.loads(result.stdout.splitlines()[-1])
        initial=json.loads((case/"world-state.jsonl").read_text().splitlines()[0])["bodies"]
        native=receipt["nativeJoints"]
        assert native["/Fixed"]["type"]=="fixed"
        hinge=native["/Hinge"]
        assert hinge["type"]=="revolute"
        assert math.dist(hinge["axis"],[0.,-1.,0.])<1e-9
        for key,expected_limit in (("lowerRad",-math.pi/6),("upperRad",math.pi/6)):
            assert math.isclose(hinge[key],expected_limit,rel_tol=1e-9)
        assert math.dist(initial["asset-upper"]["positionM"],[.5,0,.8])<1e-9
        final=receipt["finalBodies"]
        assert math.dist(final["asset-lower"]["positionM"],[0.,0.,.1])<.001
        x,y,z=final["asset-upper"]["positionM"]
        assert z<.8 and abs(y)<.001
        assert abs(math.hypot(x,z-.8)-.5)<.005
        qx,qy,qz,qw=final["asset-upper"]["orientationXyzw"]
        angle=-2*math.atan2(qy,qw)
        assert abs(qx)<1e-6 and abs(qz)<1e-6
        assert abs(angle+math.pi/6)<.001
        report["articulated"][backend]={"nativeJoints":native,"initial":initial,"final":final,
                                        "signedHingeAngleRad":angle}
    drive_stage=Usd.Stage.Open(str(articulated))
    drive=UsdPhysics.DriveAPI.Apply(drive_stage.GetPrimAtPath("/Hinge"),"angular")
    drive.CreateTypeAttr("force")
    drive.CreateMaxForceAttr(10.)
    drive.CreateTargetPositionAttr(10.)
    drive_stage.GetRootLayer().Export(str(output/"driven.usda"))
    try:
        rigid_box_scene(output/"driven.usda",binding,.002,150)
    except ValueError:
        report["unimplementedDriveRejected"]=True
    else:
        raise AssertionError("unsupported drive was silently imported")
    (output/"report.json").write_text(json.dumps(report,indent=2))
    print(json.dumps(report))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("output",type=Path)
    p.add_argument("chrono")
    p.add_argument("drake")
    a=p.parse_args()
    run(a.output.resolve(),a.chrono,a.drake)
