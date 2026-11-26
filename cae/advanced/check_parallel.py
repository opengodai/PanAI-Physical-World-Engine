"""Compare serial and OpenMP sparse products on the same tetrahedral continuum."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from check import block,mesh,near

with tempfile.TemporaryDirectory(prefix="panai-parallel-") as directory:
    root=Path(directory)
    mesh(root/"coupon.mesh",block(12,8,8,tetra=True))
    source=Path(__file__).with_name("tension.case").read_text().replace("../bar.mesh","coupon.mesh").replace("0.001","1")
    results=[]
    for threads in (1,2):
        case=root/f"t{threads}.case"; case.write_text(source+f"\nthreads {threads}\n")
        dest=root/f"r{threads}"
        p=subprocess.run([sys.argv[1],"advanced-cae","nonlinear",case,dest],capture_output=True,text=True,timeout=80)
        assert p.returncode==0,p.stderr
        result=json.loads(p.stdout)
        near(result["maxAbsDisplacementM"],.25)
        assert result["sparseProductThreads"]==threads and result["elements"]==4608
        results.append((dest/"displacement.gf").read_bytes())
    assert results[0]==results[1]
    print(json.dumps(result))
