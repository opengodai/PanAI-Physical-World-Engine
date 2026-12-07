#!/usr/bin/env python3
"""Populate an offline recovery asset directory from the explicit development locks."""
import argparse
import hashlib
import email
import re
import zipfile
import json
from pathlib import Path
import subprocess
import shutil
import sys
import urllib.request
from urllib.parse import urlparse, unquote

REPO=Path(__file__).resolve().parents[1]
NATIVE=json.loads((REPO/"development/native-lock.json").read_text())
RUNTIMES=json.loads((REPO/"development/runtime-lock.json").read_text())
TOOLS=json.loads((REPO/"development/toolchain-lock.json").read_text())
OVERRIDES=json.loads((REPO/"development/runtime-artifact-overrides.json").read_text())


def sha(path):
    with path.open("rb") as stream:return hashlib.file_digest(stream,"sha256").hexdigest()


def complete_profile_manifest(profile,destination,files):
    if not all(Path(f).name==f and (destination/f).is_file() and not (destination/f).is_symlink() and sha(destination/f)==h for f,h in files.items()):
        return False
    if profile["kind"]=="conda":
        expected={unquote(Path(urlparse(p["url"]).path).name) for p in profile["condaPackages"]}
        return expected==set(files)
    def canon(name):return re.sub(r"[-_.]+","-",name).lower()
    expected={(canon(p["name"]),p["version"]) for p in profile["packages"]}
    observed=set()
    for filename in files:
        if not filename.endswith(".whl"):return False
        with zipfile.ZipFile(destination/filename) as wheel:
            metadata,=[n for n in wheel.namelist() if n.endswith(".dist-info/METADATA") and len(Path(n).parts)==2]
            msg=email.message_from_bytes(wheel.read(metadata))
            observed.add((canon(msg["Name"]),msg["Version"]))
    return expected==observed and len(files)==len(expected)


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
        vendor=OVERRIDES.get("vendorRuntimeArchives",{}).get(name)
        if vendor:
            try:public_archive(vendor,root/"vendor-runtime-archives")
            except Exception as error:
                blocked.append({"profile":name,"error":"Vendor archive: "+str(error)[:300]})
        destination=root/"wheelhouses"/name
        if (destination/"ARTIFACTS.json").is_file():
            files=json.loads((destination/"ARTIFACTS.json").read_text())["files"]
            if complete_profile_manifest(profile,destination,files):continue
            blocked.append({"profile":name,"error":"Existing artifact manifest mismatch"});continue
        if profile["kind"]=="host-python":
            directory=root/"system-gdal-debs"
            manifest=directory/"ARTIFACTS.json"
            expected={r["file"]:r["sha256"] for r in profile.get("hostDependencyArtifacts",[])}
            if manifest.is_file() and expected:
                record=json.loads(manifest.read_text())
                if record.get("files")==expected and all((directory/f).is_file() and sha(directory/f)==h for f,h in expected.items()):
                    continue
            blocked.append({"profile":name,"error":"Exact host Deb archive closure required; see recovery guide"});continue
        if profile.get("unresolvedDependencyMetadata"):
            blocked.append({"profile":name,"error":"Unresolved metadata: "+", ".join(profile["unresolvedDependencyMetadata"])});continue
        # Exact local wheels built from locked original source are portable artifacts.
        if profile["kind"]=="venv":
            destination.mkdir(parents=True,exist_ok=True)
            for package in profile["packages"]:
                key=package["name"].lower().replace("_","-")+"=="+package["version"]
                entry=OVERRIDES.get("sourceBuiltWheels",{}).get(key)
                if not entry:continue
                source=root/"source-built-wheels"/entry["file"]
                target=destination/entry["file"]
                if not target.exists() and source.is_file():
                    if sha(source)!=entry["sha256"]:raise ValueError("Source-built artifact checksum mismatch")
                    shutil.copy2(source,target)
        script="fetch-development-conda.py" if profile["kind"]=="conda" else "fetch-development-wheels.py"
        destination.parent.mkdir(parents=True,exist_ok=True)
        try:
            subprocess.run([sys.executable,"-B",REPO/"scripts"/script,name,destination],check=True,timeout=900)
        except Exception as error:blocked.append({"profile":name,"error":str(error)[:400]})
    print(json.dumps({"status":"partial" if blocked else "requested-artifacts-prepared","blocked":blocked},indent=2))
    if blocked:raise SystemExit(1)


if __name__=="__main__":main()
