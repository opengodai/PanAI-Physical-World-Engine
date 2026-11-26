"""Compare two manufactured Y-runner diameters using real filling and cooling jobs."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def run(engine,root):
    subprocess.run([engine,"cad","box","20","10","8",root/"coupon.step"],check=True,capture_output=True,timeout=30)
    study=dict(casting="coupon.step",workOrder=dict(part="coupon",revision="A",lot="optimum"),marginMm=10,splitZMm=4,
               mesh=dict(elementMm=1.4,inlet=["X",-8],vent=["X",20]),
               alloy=dict(density=2300,specificHeat=800,conductivity=30,solidusK=310,liquidusK=320,latentHeat=50000),
               fill=dict(kinematicViscosity=5e-7,surfaceTension=0,velocity=[.5,0,0],gravity=[0,0,0],
                         durationS=.006,stepS=.0001),
               cooling=dict(initialK=330,ambientK=285,heatTransfer=120,durationS=.02,maxStepS=.0001))
    (root/"study.json").write_text(json.dumps(study))
    edges=[{"from":a,"to":b,"group":g,"kind":"gate"} for a,b,g in
           [("left","fork","branch"),("right","fork","branch"),("fork","inlet","trunk")]]
    spec=dict(schema="panai.casting.design-space.v1",study="study.json",castingJunctions=["left","right"],
              junctionsMm={"left":[1,2.5,3.5],"right":[1,7.5,3.5],"fork":[-4,5,3.5],"inlet":[-8,5,3.5]},
              segments=edges,diametersMm={"branch":[2.5,3.5],"trunk":[4]},maxCandidates=2,
              minimize="feedVolumeMm3",upperBounds={"unfilledFraction":1.0})
    case=root/"search.json"; dest=root/"optimum"
    case.write_text(json.dumps(spec))
    cmd=[engine,"casting-optimize",case,dest]
    result=subprocess.run(cmd,capture_output=True,text=True,timeout=200)
    assert result.returncode==0,(result.returncode,result.stderr[-1500:])
    r=json.loads(result.stdout)
    assert r==json.loads((dest/"result.json").read_bytes()) and r["evaluated"]==2
    first,second=r["candidates"]
    assert r["winner"]==first and first["diametersMm"]["branch"]==2.5
    assert first["metrics"]["feedVolumeMm3"]<second["metrics"]["feedVolumeMm3"]
    for candidate in (first,second):
        path=dest/candidate["candidate"]
        assert candidate["feasible"] and 0<candidate["metrics"]["unfilledFraction"]<1
        assert hashlib.sha256((path/"study.json").read_bytes()).hexdigest()==candidate["studySha256"]
        assert len(list((path/"mold").glob("gate-*.step")))==3
        assert (path/"cooling/temperature.gf").is_file()
    spec["maxCandidates"]=1; case.write_text(json.dumps(spec))
    bad=root/"budget"
    assert subprocess.run([engine,"casting-optimize",case,bad],capture_output=True,timeout=10).returncode==65
    assert not bad.exists()
    print(json.dumps({"evaluated":r["evaluated"],"winner":first["metrics"],"second":second["metrics"]}))


if __name__=="__main__":
    with tempfile.TemporaryDirectory(prefix="panai-optimum-") as directory:
        run(Path(sys.argv[1]).resolve(),Path(directory))
