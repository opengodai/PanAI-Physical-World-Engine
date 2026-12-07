#!/usr/bin/env python3
"""Verify the exact GDAL closure and install/test it in a network-isolated Ubuntu container."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

REPO=Path(__file__).resolve().parents[1]
LOCK=json.loads((REPO/"development/runtime-lock.json").read_text())["profiles"]["system-gdal"]
IMAGE=json.loads((REPO/"development/toolchain-lock.json").read_text())["baseImage"]


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("artifacts",type=Path)
    a=p.parse_args()
    root=a.artifacts.resolve()
    records=LOCK["hostDependencyArtifacts"]
    expected={r["file"]:r["sha256"] for r in records}
    actual={x.name for x in root.glob("*.deb")}
    if actual!=set(expected):
        raise ValueError("Missing or extra GDAL Deb archives")
    for name,digest in expected.items():
        if Path(name).name!=name:raise ValueError("Invalid artifact filename")
        with (root/name).open("rb") as stream:
            if hashlib.file_digest(stream,"sha256").hexdigest()!=digest:
                raise ValueError(f"Digest mismatch: {name}")
    installed={r["package"]:r["version"] for r in records}
    probe="""import json,sys,subprocess,numpy
from osgeo import gdal
expected=json.loads(sys.argv[1])
for name,version in expected.items():
    actual=subprocess.check_output(["dpkg-query","-W","-f=${Version}",name],text=True).strip()
    assert actual==version,(name,actual,version)
assert gdal.VersionInfo("RELEASE_NAME")==sys.argv[2]
assert numpy.__version__==sys.argv[3]
assert sys.version.split()[0]==sys.argv[4]
ds=gdal.GetDriverByName("MEM").Create("",3,2,1,gdal.GDT_Float64)
data=numpy.arange(6,dtype=numpy.float64).reshape(2,3)
ds.GetRasterBand(1).WriteArray(data)
assert numpy.array_equal(ds.ReadAsArray(),data)
print(json.dumps({"verifiedDebPackages":len(expected),"gdal":gdal.VersionInfo("RELEASE_NAME"),"numpy":numpy.__version__,"python":sys.version.split()[0],"rasterRoundTrip":True}))
"""
    command='set -eu; apt-get -y --no-install-recommends install /assets/*.deb >/tmp/gdal-install.log 2>&1 || { tail -n 30 /tmp/gdal-install.log; exit 1; }; exec /usr/bin/python3 -B -c "$1" "$2" "$3" "$4" "$5"'
    version=LOCK["observedModuleVersions"]
    subprocess.run(["docker","run","--rm","--network","none","--mount",f"type=bind,source={root},target=/assets,readonly",IMAGE["id"],"sh","-c",command,"gdal-proof",probe,json.dumps(installed),version["osgeo.gdal"],version["numpy"],LOCK["pythonVersion"]],check=True,timeout=600)

if __name__=="__main__":main()
