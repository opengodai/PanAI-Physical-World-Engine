"""OpenFOAM 13 ALE incompressible case and ASCII interface-field interchange."""
import math
import re
import subprocess

from panai_foam_lists import foam_list

NUMBER = r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?"
VECTOR = rf"\(\s*{NUMBER}\s+{NUMBER}\s+{NUMBER}\s*\)"
ZERO = (0., 0., 0.)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def add(a, b, s=1.):
    return tuple(x+s*y for x,y in zip(a,b,strict=True))


def scale(a, s):
    return tuple(s*x for x in a)


def dot(a, b):
    return sum(x*y for x,y in zip(a,b,strict=True))


def cross(a, b):
    return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])


def vector(text):
    v = tuple(float(x) for x in text.strip()[1:-1].split())
    require(len(v)==3 and all(map(math.isfinite,v)), "Invalid vector field")
    return v


def literal(v):
    return "("+" ".join(format(x,".17g") for x in v)+")"


def write(path, content, kind="dictionary"):
    path.write_text('FoamFile\n{\nformat ascii;\nclass '+kind+';\nobject '+path.name+';\n}\n'+content+'\n',
                    encoding="ascii")


def command(binary, args, case, env):
    path = case/(binary.name+".log")
    with path.open("w") as stream:
        proc=subprocess.run([binary,*args,"-case",case],cwd=case,env=env,stdout=stream,stderr=subprocess.STDOUT,timeout=300)
    log=path.read_text(errors="replace")
    if proc.returncode:
        pos = log.rfind("--> FOAM")
        raise RuntimeError(f"{binary.name} exit {proc.returncode}: "+(log[pos:pos+1400] if pos>=0 else log[-1400:]))
    return log


def plain(path):
    return re.sub(r"/\*.*?\*/|//[^\n]*","",path.read_text(encoding="ascii"),flags=re.S)


def mesh_points(path):
    return [vector(s) for s in foam_list(path,VECTOR)]


class Boundary:
    def __init__(self, poly, kinds):
        self.points=mesh_points(poly/"points")
        faces=[]
        for f in foam_list(poly/"faces",r"\d+\s*\([\d\s]+\)"):
            n,items=f.split("(",1)
            nodes=list(map(int,items[:-1].split()))
            require(int(n)==len(nodes) and len(nodes)>=3 and len(set(nodes))==len(nodes)
                    and all(0<=i<len(self.points) for i in nodes),"Invalid fluid face")
            faces.append(nodes)
        text=plain(poly/"boundary")
        self.faces={}; self.indices={}
        blocks=[]
        for name,body in re.findall(r"([A-Za-z_][\w.-]*)\s*\{([^{}]*)\}",text):
            first=re.search(r"\bstartFace\s+(\d+);",body)
            if not first:
                continue
            count=int(re.search(r"\bnFaces\s+(\d+);",body)[1]); start=int(first[1])
            require(name in kinds and name not in self.faces and count>0,"Unknown or empty fluid patch "+name)
            self.faces[name]=faces[start:start+count]
            require(len(self.faces[name])==count,"Fluid face range is invalid")
            # OpenFOAM PrimitivePatch::meshPoints uses first occurrence in face order.
            self.indices[name]=list(dict.fromkeys(i for face in self.faces[name] for i in face))
            kind="wall" if kinds[name] in ("coupled","wall") else "patch"
            blocks.append(f"{name} {{ type {kind}; nFaces {count}; startFace {start}; }}")
        require(set(kinds)==self.faces.keys(),"Configured boundary names differ from imported mesh")
        write(poly/"boundary",str(len(blocks))+"\n(\n"+"\n".join(blocks)+"\n)","polyBoundaryMesh")


def setup(case, density, viscosity, patches):
    sys=case/"system"; const=case/"constant"
    sys.mkdir(); const.mkdir(); (case/"0").mkdir()
    write(const/"physicalProperties",f"viscosityModel constant;\nnu [0 2 -1 0 0 0 0] {viscosity:.17g};")
    write(const/"momentumTransport","simulationType laminar;")
    write(sys/"fvSchemes","""
ddtSchemes { default Euler; }
gradSchemes { default Gauss linear; }
divSchemes { default none; div(phi,U) Gauss linearUpwind grad(U); div((nuEff*dev2(T(grad(U))))) Gauss linear; }
laplacianSchemes { default Gauss linear corrected; }
interpolationSchemes { default linear; }
snGradSchemes { default corrected; }
fluxRequired { default no; p; pcorr; }
""")
    write(sys/"fvSolution","""
solvers {
    "(p|pFinal|pcorr|pcorrFinal)" { solver PCG; preconditioner DIC; tolerance 1e-12; relTol 0; }
    "(U|UFinal)" { solver PBiCGStab; preconditioner DILU; tolerance 1e-12; relTol 0; }
    "(cellMotionU|cellMotionUFinal)" { solver PCG; preconditioner DIC; tolerance 1e-12; relTol 0; }
}
PIMPLE { correctPhi yes; nOuterCorrectors 4; nCorrectors 3; nNonOrthogonalCorrectors 1; }
""")
    control(case,0.,1.,1.)
    write(sys/"functions","shear { type wallShearStress; libs (\"libfieldFunctionObjects.so\"); "
          "patches ("+next(k for k,v in patches.items() if v["type"]=="coupled")+"); "
          "executeControl timeStep; writeControl writeTime; }")
    u={}; p={}
    for name,bc in patches.items():
        kind=bc["type"]
        u[name]={"pressure":"type pressureInletOutletVelocity; value uniform (0 0 0);",
                 "velocity":"type fixedValue; value uniform "+literal(bc.get("velocity",ZERO))+";",
                 "wall":"type noSlip;","slip":"type slip;",
                 "coupled":"type movingWallVelocity; value uniform (0 0 0);"}[kind]
        p[name]=(f"type fixedValue; value uniform {bc['pressurePa']/density:.17g};" if kind=="pressure"
                 else "type fixedFluxPressure; value uniform 0;")
    field(case/"0/U","volVectorField","[0 1 -1 0 0 0 0]","(0 0 0)",u)
    field(case/"0/p","volScalarField","[0 2 -2 0 0 0 0]","0",p)


def enable_motion(case):
    write(case/"constant/dynamicMeshDict",
          'mover { type motionSolver; libs ("libfvMotionSolvers.so"); motionSolver velocityLaplacian; diffusivity uniform; }')


def field(path, kind, units, zero, patches):
    write(path,"dimensions "+units+";\ninternalField uniform "+zero+";\nboundaryField {\n"
          +"\n".join(k+" { "+v+" }" for k,v in patches.items())+"\n}",kind)


def motion(path,boundary,velocities):
    patches={}
    for name,ids in boundary.indices.items():
        values=[velocities.get(i,ZERO) for i in ids]
        patches[name]=(f"type fixedValue; value nonuniform List<vector> {len(values)}\n(\n"
                       +"\n".join(map(literal,values))+"\n);")
    field(path,"pointVectorField","[0 1 -1 0 0 0 0]","(0 0 0)",patches)


def control(case,start,end,dt):
    write(case/"system/controlDict",f"""
solver incompressibleFluid;
startFrom startTime; startTime {start:.17g}; stopAt endTime; endTime {end:.17g}; deltaT {dt:.17g};
writeControl timeStep; writeInterval 1; writeFormat ascii; writePrecision 16; timePrecision 13;
writeCompression off; runTimeModifiable no; adjustTimeStep no;
""")


def patch_field(path, name, kind, count):
    text=plain(path)
    group=re.search(r"(?<![\w.-])"+re.escape(name)+r"\s*\{([^{}]*)\}",text.split("boundaryField",1)[1],re.S)
    require(group is not None,"Missing field patch "+name)
    data=re.search(r"\bvalue\s+([^;]+);",group[1],re.S)
    require(data is not None,"Missing wall value in "+path.name)
    token=VECTOR if kind=="vector" else NUMBER
    convert=vector if kind=="vector" else float
    uniform=re.fullmatch(r"uniform\s+("+token+")",data[1].strip())
    if uniform:
        return [convert(uniform[1])]*count
    match=re.fullmatch(r"nonuniform\s+List<"+kind+r">\s+(\d+)\s*\((.*)\)",data[1].strip(),re.S)
    require(match is not None and int(match[1])==count,"Invalid nonuniform "+path.name)
    items=re.findall(token,match[2])
    require(len(items)==count and not re.sub(token,"",match[2]).strip(),"Invalid field length")
    return [convert(s) for s in items]
