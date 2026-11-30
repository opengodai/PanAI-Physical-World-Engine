"""Analytical continuum and time-integration checks, through the public dispatcher."""
import csv
import itertools
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile


def block(nx=2, ny=2, nz=2, origin=0., tag=0, tetra=False):
    pts = list(itertools.product(range(nx+1), range(ny+1), range(nz+1)))
    ids = {p: i for i, p in enumerate(pts)}
    xyz = [(origin+x/nx, y/ny, z/nz) for x,y,z in pts]
    faces, cells = [], []
    for x,y,z in itertools.product(range(nx),range(ny),range(nz)):
        nodes = [ids[x+i,y+j,z+k] for i,j,k in
                 [(0,0,0),(1,0,0),(1,1,0),(0,1,0),(0,0,1),(1,0,1),(1,1,1),(0,1,1)]]
        if tetra:
            for a,b in [(1,2),(2,3),(3,7),(7,4),(4,5),(5,1)]:
                cells.append((1,4,[nodes[i] for i in (0,a,b,6)]))
        else:
            cells.append((1,5,nodes))
        for side, (boundary, quad) in enumerate([
            (x==0,(0,4,7,3)),(x==nx-1,(1,2,6,5)),(y==0,(0,1,5,4)),
            (y==ny-1,(3,7,6,2)),(z==0,(0,3,2,1)),(z==nz-1,(4,5,6,7))]):
            if boundary:
                if tetra:
                    for tri in ((quad[0],quad[1],quad[2]),(quad[0],quad[2],quad[3])):
                        faces.append((tag+side+1,2,[nodes[i] for i in tri]))
                else:
                    faces.append((tag+side+1,3,[nodes[i] for i in quad]))
    return xyz,cells,faces


def mesh(path, *pieces):
    xyz, cells, faces = [], [], []
    for points, volumes, boundary in pieces:
        for entries, result in ((volumes,cells),(boundary,faces)):
            result.extend((a,g,[len(xyz)+i for i in ns]) for a,g,ns in entries)
        xyz.extend(points)
    def section(name, records):
        return f"{name}\n{len(records)}\n" + "".join(f"{a} {g} {' '.join(map(str,n))}\n" for a,g,n in records)
    path.write_text("MFEM mesh v1.0\n\ndimension\n3\n"+section("elements",cells)+section("boundary",faces)
                    +f"vertices\n{len(xyz)}\n3\n"+"".join(f"{x:.17g} {y:.17g} {z:.17g}\n" for x,y,z in xyz))


def near(a,b,rel=1e-6,abs_tol=1e-10):
    assert math.isclose(a,b,rel_tol=rel,abs_tol=abs_tol),(a,b)


def check_probes(engine, root):
    points=root/"probes.txt"
    points.write_text("interior .25 .25 .25\ninterface .5 .25 .25\noutside 2 .25 .25\n")
    solids=root/"solids"
    deck=root/"solid.case"
    mesh(root/"unit.mesh", block())
    deck.write_text("PANAI_CAE 1 SI\nmesh unit.mesh\nmaterial 1 1000 0 1\n"
                    "displacement 1 x 0\ndisplacement 1 y 0\ndisplacement 1 z 0\n"
                    "displacement 2 x 0.25\nsubsteps 4\n")
    subprocess.run([engine,"advanced-cae","nonlinear",deck,solids],check=True,capture_output=True,timeout=20)

    def sample(field):
        output=root/field
        proc=subprocess.run([engine,"advanced-cae","field-probe",solids,field,points,output],
                            check=True,capture_output=True,timeout=10)
        summary=json.loads(proc.stdout)
        assert summary==json.loads((output/"result.json").read_bytes())
        with (output/"samples.csv").open() as stream:
            rows=list(csv.DictReader(stream))
        assert summary["requested"]==3 and [row["probeId"] for row in rows]==["interior","interface","outside"]
        assert rows[2]["status"]=="outside" and not rows[2]["value0"]
        return summary,rows

    displacement,rows=sample("displacement")
    assert displacement["unit"]=="m" and displacement["samples"]==2
    for row,exact in zip(rows[:2],(.0625,.125),strict=True):
        assert row["status"]=="sampled"
        near(float(row["value0"]),exact);near(float(row["value1"]),0.);near(float(row["value2"]),0.)
    stress,rows=sample("stress-xx")
    assert stress["unit"]=="Pa" and stress["samples"]==1
    near(float(rows[0]["value0"]),225.)
    assert rows[1]["status"]=="ambiguous" and not rows[1]["value0"]
    points.write_text("duplicate .25 .25 .25\nduplicate .5 .25 .25\n")
    rejected=root/"duplicate"
    proc=subprocess.run([engine,"advanced-cae","field-probe",solids,"displacement",points,rejected],
                        capture_output=True,timeout=10)
    assert proc.returncode==65 and not rejected.exists()
    print(json.dumps({"mode":"field-probe","displacement":displacement,"stress":stress}))


def check_thermal_load(engine,root):
    grid=root/"unit.mesh"
    mesh(grid,block(1,1,1))
    properties=root/"alloy.txt"
    properties.write_text("1000 100 1 500 520 10000\n")
    def cooled(name,kelvin):
        out=root/name
        proc=subprocess.run([engine,"casting-thermal",grid,out,"3",str(kelvin),str(kelvin),"1","0.01",
                             "0.01",properties,"--core-wall",str(kelvin),"1"],
                            capture_output=True,text=True,timeout=12)
        assert proc.returncode==0,proc.stderr
        return out
    source=cooled("cast",400)
    liquid=cooled("liquid",510)
    deck=root/"thermal.case"
    base=("PANAI_CAE 1 SI\nmesh unit.mesh\nmaterial 1 1000 0 1\n"
          "displacement 1 x 0\ndisplacement 3 y 0\ndisplacement 5 z 0\n"
          "reference-K 300\nthermal-expansion 1 .0001\n")
    def load(name,source,records="",expected=0):
        deck.write_text(base+records)
        result=root/name
        proc=subprocess.run([engine,"advanced-cae","thermal-load",deck,result,source],
                            capture_output=True,text=True,timeout=12)
        assert proc.returncode==expected,(proc.returncode,proc.stderr)
        if expected:
            assert not result.exists()
            return proc.stderr
        return json.loads((result/"result.json").read_bytes()),result
    free,_=load("free",source)
    near(free["maxAbsDisplacementM"],.01)
    near(free["maximumCellVonMisesPa"],0.)
    fixed,artifacts=load("fixed",source,"displacement 2 x 0\n")
    near(fixed["maximumCellVonMisesPa"],10.)
    near(fixed["elasticEnergyJ"],.05)
    assert all((artifacts/name).is_file() for name in ("temperature.gf","reaction.gf","stress-xx.gf","von-mises.gf"))
    assert "fully solid" in load("reject-liquid",liquid,expected=65)
    assert "not identical" in load("reject-mesh",source,"metres-per-mesh-unit 0.9\n",expected=65)
    print(json.dumps({"mode":"thermal-load","freeExpansionM":free["maxAbsDisplacementM"],
                      "restrainedVonMisesPa":fixed["maximumCellVonMisesPa"]}))


def run(engine, mode, root):
    if mode=="thermal-load":
        check_thermal_load(engine,root)
        return
    if mode=="field-probe":
        check_probes(engine,root)
        return
    mesh(root/"unit.mesh",block())
    base="PANAI_CAE 1 SI\nmesh unit.mesh\nmaterial 1 1000 0 1\n"
    clamp="".join(f"displacement 1 {axis} 0\n" for axis in "xyz")
    number=0
    def solve(records, model=base, expected=0):
        nonlocal number
        number+=1
        deck=root/f"job{number}.case"
        output=root/f"result{number}"
        deck.write_text(model+records)
        proc=subprocess.run([engine,"advanced-cae",mode,deck,output],capture_output=True,text=True,timeout=50)
        assert proc.returncode==expected,(proc.returncode,proc.stderr,proc.stdout[-500:])
        if expected:
            assert not output.exists()
            return None,None
        result=json.loads(proc.stdout)
        assert result==json.loads((output/"result.json").read_bytes())
        assert result["converged"] and (output/"model.mesh").is_file()
        return result,output
    if mode=="nonlinear":
        for tet in (False,True):
            mesh(root/"unit.mesh",block(tetra=tet))
            r,_=solve(clamp+"traction 2 225 0 0\nsubsteps 4\n")
            near(r["maxAbsDisplacementM"],.25)
            near(r["minJacobian"],1.25)
            near(r["strainEnergyJ"],250*(1.25**2-1)-500*math.log(1.25))
            assert r["relativeResidual"]<1e-8 and r["newtonIterations"]>0
        solve(clamp+"displacement 2 x -2\n",expected=65)
        supports="displacement 1 x 0\ndisplacement 3 y 0\ndisplacement 5 z 0\n"
        plasticity=supports+"plastic 1 10 100\ntraction 2 12 0 0\nsubsteps 4\n"
        plastic,_=solve(plasticity+"step 0 0\nstep 1 1\nstep 2 0\n")
        near(plastic["maxAbsDisplacementM"],.02);near(plastic["maxEquivalentPlasticStrain"],.02)
        near(plastic["plasticDissipationJ"],.2);near(plastic["hardeningEnergyJ"],.02);near(plastic["strainEnergyJ"],0.)
        _,loaded=solve(plasticity)
        restarted,_=solve(plasticity+f"initial-state {loaded.name}\nstep 0 1\nstep 1 0\n")
        near(restarted["maxEquivalentPlasticStrain"],plastic["maxEquivalentPlasticStrain"],1e-9)
        solve(plasticity.replace("10 100","10 200")+f"initial-state {loaded.name}\nstep 0 1\nstep 1 0\n",expected=65)
        solve("displacement 1 x 0\ntraction 2 10 0 0\n",expected=65)
    elif mode=="contact":
        settings=clamp+"plane 2 -1 0 0 -1.05 9000 2000 0.25\nsubsteps 5\n"
        free,_=solve(settings+"traction 2 40 0 0\n")
        near(free["normalForceN"],0);near(free["maxAbsDisplacementM"],.04)
        r,_=solve(settings+"traction 2 100 0 0\n")
        near(r["normalForceN"],45);near(r["maxPenetrationM"],.005)
        slide,_=solve(settings+"displacement 2 x 0.06\ndisplacement 2 y 0.2\n")
        near(slide["normalForceN"],90);near(slide["tangentialForceNormSumN"],22.5)
        friction=settings+"displacement 2 x 0.06\ndisplacement 2 y 0.2\n"
        _,loaded=solve(friction)
        continuous,_=solve(friction+"step 0 0\nstep 1 1\nstep 2 0.96\n")
        restart,_=solve(friction+f"initial-state {loaded.name}\nstep 0 1\nstep 1 0.96\n")
        near(continuous["tangentialForceNormSumN"],restart["tangentialForceNormSumN"],1e-9)
        mesh(root/"unit.mesh", block(), block(2,3,3,origin=1.05,tag=6))
        fixed="".join(f"displacement 8 {axis} 0\n" for axis in "xyz")
        pair,_=solve("displacement 1 x 0.1\ndisplacement 1 y 0\ndisplacement 1 z 0\n"+fixed+
                     "pair 2 7 0.08 10000 1000 0\nsubsteps 5\n")
        # Nonmatching slave/master integration can introduce a small discretization error.
        near(pair["normalForceN"],.05/(.002+.0001),rel=.03)
        solve(fixed+"pair 2 7 0.01 10000 1000 0\n",expected=65)
    elif mode=="structural-dynamics":
        mesh(root/"unit.mesh",block(1,1,1))
        model=base.replace("1000 0 1","12 0 1")
        def step(method, subdivisions, dt=.1, init=""):
            return solve(clamp+f"integrator {method}\ntraction 2 1 0 0\nstep 0 1\nstep {dt} 1\nsubsteps {subdivisions}\n"+init,model)
        for method,omega in (("newmark",6.),("central-difference",math.sqrt(24))):
            coarse,_=step(method,10); fine,_=step(method,40)
            exact=(1-math.cos(omega*.1))/12
            assert abs(fine["maxAbsDisplacementM"]-exact)<abs(coarse["maxAbsDisplacementM"]-exact)/10
            near(fine["maxAbsDisplacementM"],exact,rel=.00005)
        r,original=step("newmark",40)
        near(r["maxEnergyBalanceErrorJ"],0.)
        _,first=step("newmark",20,.05)
        restarted,second=step("newmark",20,.05,f"initial-state {first.name}\n")
        near(restarted["maxAbsDisplacementM"],r["maxAbsDisplacementM"],1e-11)
        equivalent,_=solve(clamp+"integrator generalized-alpha\nspectral-radius 1\ntraction 2 1 0 0\n"
                            "step 0 1\nstep 0.1 1\nsubsteps 40\n",model)
        near(equivalent["maxAbsDisplacementM"],r["maxAbsDisplacementM"],1e-10)
        dissipative,_=solve(clamp+"integrator generalized-alpha\nspectral-radius 0.5\ntraction 2 1 0 0\n"
                            "step 0 1\nstep 0.1 1\nsubsteps 40\n",model)
        near(dissipative["maxAbsDisplacementM"],(1-math.cos(.6))/12,.00015)
        solve(clamp+"integrator central-difference\nstep 0 0\nstep 2 1\n",model,expected=65)
    elif mode=="fracture":
        r,out=solve(clamp+"displacement 2 x 0.1\ntoughness 1 1 0.1\nstep 0 0\nstep 1 1\nstep 2 0\n")
        expected=10*(1-1e-7)/(10+10*(1-1e-7))
        near(r["maxDamage"],expected)
        rows=list(csv.DictReader((out/"fracture.csv").open()))
        near(float(rows[-1]["min_damage"]),expected); near(r["strainEnergyJ"],0.)
        near(r["crackEnergyJ"],.5*expected**2/.1)
        material=clamp+"displacement 2 x 0.1\ntoughness 1 1 0.1\n"
        _,load=solve(material)
        resumed,_=solve(material+f"initial-state {load.name}\nstep 0 1\nstep 1 0\n")
        near(resumed["maxDamage"],expected)
        r,_=solve(clamp+"displacement 2 x 0.04\ntoughness 1 1 0.12\ncrack-boundary 3\nsubsteps 3\n")
        near(r["maxDamage"],1.)
        errors=[]
        for n in (12,24):
            mesh(root/"unit.mesh",block(n,1,1))
            seed,_=solve(clamp+"toughness 1 1 0.2\ncrack-boundary 1\n")
            # Half of a stationary diffuse crack profile, natural condition at x=1.
            expected=.5*math.tanh(1/.2)
            errors.append(abs(seed["crackEnergyJ"]-expected))
        assert errors[1]<errors[0]/3.5 and errors[1]<.002
    elif mode=="multiphysics":
        restraints="".join(f"displacement {attr} {axis} 0\n" for attr,axis in [(3,"y"),(4,"y"),(5,"z"),(6,"z")])
        r,_=solve(clamp+restraints+"displacement 2 x 0.01\nthermal 1 1 100 0.001\nreference-K 300\nsubsteps 4\n")
        near(r["minTemperatureK"],299.97);near(r["maxTemperatureK"],299.97);near(r["strainHeatJ"],3.)
        near(r["maxHeatBalanceErrorJ"],0.)
        coupled=clamp+restraints+"displacement 2 x 0.01\nthermal 1 1 100 0.001\nreference-K 300\nsubsteps 2\n"
        _,half=solve(coupled+"step 0 0\nstep 0.5 0.5\n")
        resumed,_=solve(coupled+f"initial-state {half.name}\nstep 0 0.5\nstep 0.5 1\n")
        near(resumed["minTemperatureK"],r["minTemperatureK"])
        # Uniform adiabatic heating with free expansion on symmetry planes.
        r,_=solve("displacement 1 x 0\ndisplacement 3 y 0\ndisplacement 5 z 0\n"
                  "thermal 1 1 100 0.001\nreference-K 300\nheat-source 1 100.9\n")
        near(r["maxTemperatureK"],301.);near(r["maxAbsDisplacementM"],.001)
        steady,out=solve(clamp+"thermal 1 10 1 0\nreference-K 300\ntemperature 1 300\ntemperature 2 310\n"
                         "step 0 0\nstep 1 1\nstep 11 1\nsubsteps 8\n")
        vals=list(map(float,(out/"temperature.gf").read_text().split("\n\n",1)[1].split()))
        for val,xyz in zip(vals,block()[0],strict=True): near(val,300+10*xyz[0])
    elif mode=="fatigue":
        r,out=solve(clamp+"traction 2 10 0 0\nstress-life 1000 -0.2\nstep 0 -1\nstep 1 1\nstep 2 -1\n")
        near(r["maxCycleCount"],1); near(r["maxMinerDamage"],2*(10/1000)**5,1e-6,1e-22)
        mesh(root/"unit.mesh",block(1,1,1))
        (root/"hist.csv").write_text("time_s,cell_0\n0,0\n1,4\n2,1\n3,3\n4,0\n")
        r,out=solve("history hist.csv\nstress-life 1000 -0.2\ngoodman 100\n")
        near(r["maxCycleCount"],2.)
        near(r["maxMinerDamage"],2*((1/.98/1000)**5+(2/.98/1000)**5),1e-7,1e-25)
        life="history hist.csv\nstress-life 1000 -0.2\ngoodman 100\n"
        (root/"hist.csv").write_text("time_s,cell_0\n0,0\n1,4\n2,1\n")
        _,part=solve(life)
        (root/"hist.csv").write_text("time_s,cell_0\n0,1\n1,3\n2,0\n")
        resumed,_=solve(life+f"initial-state {part.name}\n")
        near(resumed["maxMinerDamage"],r["maxMinerDamage"],1e-12,1e-26)
        amp=1000/200000*1000**(-.1)+.3*1000**(-.5)
        (root/"hist.csv").write_text(f"time_s,cell_0\n0,{-amp}\n1,{amp}\n2,{-amp}\n")
        r,_=solve("history hist.csv\nstrain-life 1000 -0.1 0.3 -0.5 200000\n")
        near(r["maxMinerDamage"],.002)
    print(json.dumps({"mode":mode,"cases":number,"last":r}))


if __name__=="__main__":
    with tempfile.TemporaryDirectory(prefix="advanced-cae-") as root:
        run(Path(sys.argv[1]).resolve(),sys.argv[2],Path(root))
