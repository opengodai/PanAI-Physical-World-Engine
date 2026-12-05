#!/usr/bin/env python3
"""Populate an offline recovery asset directory from the explicit development locks."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import urllib.request
from urllib.parse import urlparse

REPO=Path(__file__).resolve().parents[1]
NATIVE=json.loads((REPO/"development/native-lock.json").read_text())
RUNTIMES=json.loads((REPO/"development/runtime-lock.json").read_text())
TOOLS=json.loads((REPO/"development/toolchain-lock.json").read_text())


def sha(path):
    with path.open("rb") as stream:return hashlib.file_digest(stream,"sha256").hexdigest()


def public_archive(spec,output):
    filename=spec["file"]
    if Path(filename).name!=filename:raise ValueError("Invalid locked artifact filename")
    output.mkdir(parents=True,exist_ok=True)
    target=output/filename
    if target.is_file():
        if sha(target)!=spec["sha256"]:raise ValueError(f"Incorrect existing archive: {filename}")
        return
    url=spec["url"]
    parsed=urlparse(url)
    if parsed.scheme!="https" or parsed.hostname not in ("github.com","files.pythonhosted.org","gmsh.info","conda.anaconda.org"):
        raise ValueError(f"Unexpected public archive origin for {filename}")
    partial=target.with_name(target.name+".partial")
    with urllib.request.urlopen(url,timeout=60) as response,partial.open("xb") as stream:
        while block:=response.read(1024*1024):stream.write(block)
    if sha(partial)!=spec["sha256"]:raise ValueError(f"Archive digest mismatch: {filename}")
    partial.rename(target)
    print("Verified",filename,flush=True)


def published_archive(spec,output):
    output.mkdir(parents=True,exist_ok=True)
    target=output/spec["file"]
    if not target.exists():
        subprocess.run(["gh","release","download",spec["release"],"-R","opengodai/PanAI-Physical-World-Engine",
                        "-p",spec["file"],"--dir",output],check=True,timeout=600)
    if sha(target)!=spec["sha256"]:raise ValueError("Published dependency archive mismatch")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("--native",action="store_true")
    parser.add_argument("--toolchain",action="store_true")
    parser.add_argument("--profiles",nargs="+",choices=sorted(RUNTIMES["profiles"]))
    parser.add_argument("--all-runtimes",action="store_true")
    args=parser.parse_args()
    root=args.output.resolve();root.mkdir(parents=True,exist_ok=True)
    blocked=[]
    for label,spec,folder in (
       [("toolchain",p,root/"toolchain-artifacts") for p in TOOLS["portableTools"]] if args.toolchain else []
    )+([("native",c["originalArchive"],root/"original-components") for c in NATIVE["components"].values() if c.get("originalArchive")] if args.native else []):
        try:public_archive(spec,folder)
        except Exception as error:blocked.append({"artifact":spec["file"],"error":str(error)[:400]})
    if args.native:
        for spec in (NATIVE["publishedDependencyArchive"],NATIVE["publishedRuntimeArchive"],TOOLS["nodePreviouslyPublished"]):
            try:published_archive(spec,root/"published")
            except Exception as error:blocked.append({"artifact":spec["file"],"error":str(error)[:400]})
    profiles=RUNTIMES.get("requiredProfiles",sorted(RUNTIMES["profiles"])) if args.all_runtimes else (args.profiles or [])
    if args.all_runtimes:
        blocked.extend({"backend":k,"error":"External runtime not observed"} for k,v in RUNTIMES["backends"].items() if not v.get("profile"))
    for name in profiles:
        profile=RUNTIMES["profiles"][name]
        destination=root/"wheelhouses"/name
        if (destination/"ARTIFACTS.json").is_file():
            files=json.loads((destination/"ARTIFACTS.json").read_text())["files"]
            if all((destination/f).is_file() and sha(destination/f)==h for f,h in files.items()):continue
            blocked.append({"profile":name,"error":"Existing artifact manifest mismatch"});continue
        if profile["kind"]=="host-python":
            blocked.append({"profile":name,"error":"Host package provisioning required"});continue
        if profile.get("unresolvedDependencyMetadata"):
            blocked.append({"profile":name,"error":"Unresolved metadata: "+", ".join(profile["unresolvedDependencyMetadata"])});continue
        script="fetch-development-conda.py" if profile["kind"]=="conda" else "fetch-development-wheels.py"
        destination.parent.mkdir(parents=True,exist_ok=True)
        try:
            subprocess.run([sys.executable,"-B",REPO/"scripts"/script,name,destination],check=True,timeout=900)
        except Exception as error:blocked.append({"profile":name,"error":str(error)[:400]})
    print(json.dumps({"status":"partial" if blocked else "requested-artifacts-prepared","blocked":blocked},indent=2))
    if blocked:raise SystemExit(1)


if __name__=="__main__":main()
