"""A pressure-driven fluid column and a deformable, inertia-carrying end wall."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import subprocess
import tempfile

from check import block,mesh,near


def gmsh(path, axial_cells=4):
    pts,cells,faces=block(axial_cells,2,2,origin=-1)
    names=["inlet","wallFSI","sideA","sideB","sideC","sideD"]
    elements=[(3,tag,ns) for tag,_,ns in faces]+[(5,7,ns) for _,_,ns in cells]
    path.write_text("$MeshFormat\n2.2 0 8\n$EndMeshFormat\n$PhysicalNames\n7\n"+
                    "".join(f'2 {i+1} "{n}"\n' for i,n in enumerate(names))+'3 7 "fluid"\n$EndPhysicalNames\n'+
                    f"$Nodes\n{len(pts)}\n"+"".join(f"{i+1} {x} {y} {z}\n" for i,(x,y,z) in enumerate(pts))+
                    f"$EndNodes\n$Elements\n{len(elements)}\n"+
                    "".join(f"{i+1} {t} 2 {tag} {tag} "+" ".join(str(n+1) for n in ns)+"\n"
                            for i,(t,tag,ns) in enumerate(elements))+"$EndElements\n")
    return names


def run(engine,root,method):
    names=gmsh(root/"fluid.msh"); mesh(root/"solid.mesh",block(1,1,1))
    patches={name:{"type":"slip"} for name in names}
    patches.update(inlet={"type":"pressure","pressurePa":100.},wallFSI={"type":"coupled"})
    plan=dict(schema="panai.fsi.si.v1",fluidMesh="fluid.msh",solidMesh="solid.mesh",materials={
        "1":{"youngPa":1000,"poisson":0,"density":100}},supports=[[2,"xyz"]],solidBoundary=1,
        boundaries=patches,fluidDensity=50,kinematicViscosity=1e-6,dt=.01,steps=1,
        relativeTolerance=1e-6,displacementToleranceM=1e-11)
    if method=="precice":
        plan["couplingMethod"]=method
    def execute(name,expected=0):
        case=root/(name+".json"); case.write_text(json.dumps(plan))
        dest=root/name
        p=subprocess.run([engine,"fluid-structure",case,dest],capture_output=True,text=True,timeout=160)
        assert p.returncode==expected,(p.returncode,p.stdout[-300:],p.stderr[-1600:])
        if expected:
            assert not dest.exists()
            return None
        receipt=json.loads((dest/"result.json").read_bytes())
        assert json.loads(p.stdout)==receipt
        if method=="precice":
            assert receipt["couplingMethod"]=="precice" and receipt["preciceVersion"].startswith("3.5.")
            assert all("preCICE" in (dest/"precice"/(part+".log")).read_text()
                       for part in ("Fluid","Solid"))
        for path,sha in receipt["restartFiles"].items():
            assert hashlib.sha256((dest/path).read_bytes()).hexdigest()==sha
        return json.loads((dest/"coupling.json").read_bytes())
    one=execute("first")[0]
    # On the first Euler/Newmark step: p_wall = p_in - rho_fluid*L*du/dt²,
    # and p_wall*A = (K + 4*M/dt²)*du for a consistent-mass single hex in axial strain.
    expected_u=100/(1000+(4*100/3+50)/.01**2)
    expected_p=100-50*expected_u/.01**2
    near(one["displacementM"],expected_u,.035); near(one["meanPressurePa"],expected_p,.035)
    assert one["iterations"]>1 and one["workErrorJ"]<1e-12 and one["forceErrorN"]<1e-10
    plan["steps"]=2
    two=execute("both")
    plan.update(steps=1,restart="first")
    restart=execute("restart")[0]
    tolerance=5e-5 if method=="precice" else 1e-8
    near(two[1]["displacementM"],restart["displacementM"],tolerance)
    near(two[1]["meanPressurePa"],restart["meanPressurePa"],tolerance)
    del plan["restart"]
    if method=="precice":
        assert [record["timeS"] for record in two]==[.01,.02]
        assert all(record["rollbackCount"]==record["iterations"]-1>0 for record in two)
        assert all(record["workErrorJ"]<1e-12 and record["forceErrorN"]<1e-10 for record in two)
        baseline=(root/"first"/"result.json").read_bytes()
        plan["maxIterations"]=2
        # Start from the original model with two iterations, without accepting a window.
        execute("unconverged",65)
        assert (root/"first"/"result.json").read_bytes()==baseline
        print(json.dumps(dict(windows=two,restarted=restart)))
        return
    gmsh(root/"fluid.msh",16)
    fine=execute("refined")[0]
    assert abs(fine["displacementM"]-expected_u)<.35*abs(one["displacementM"]-expected_u)
    assert abs(fine["meanPressurePa"]-expected_p)<.35*abs(one["meanPressurePa"]-expected_p)
    near(fine["meanPressurePa"],expected_p,.011)
    plan["maxIterations"]=1
    execute("unconverged",65)
    print(json.dumps(dict(first=one,refined=fine,analyticDisplacementM=expected_u,analyticPressurePa=expected_p,restarted=restart)))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine",type=lambda value: Path(value).resolve())
    parser.add_argument("output",nargs="?",type=Path)
    parser.add_argument("--precice",action="store_true")
    args=parser.parse_args()
    method="precice" if args.precice else "aitken"
    if args.output: # Keep a user-specified benchmark workspace for diagnosis.
        args.output.mkdir()
        run(args.engine,args.output,method)
    else:
        with tempfile.TemporaryDirectory(prefix="panai-fsi-check-") as folder:
            run(args.engine,Path(folder),method)
