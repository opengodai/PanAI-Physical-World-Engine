#!/usr/bin/env python3
"""Download original, pinned PyPI wheels for a selected developer runtime.

Run with a Python whose ABI matches the profile. No packages are installed.
"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys
import urllib.request
from urllib.parse import quote, urlparse
import zipfile
try:
    from packaging.tags import sys_tags, cpython_tags, compatible_tags, platform_tags
    from packaging.utils import parse_wheel_filename, canonicalize_name
    from packaging.version import Version
except ImportError:
    from pip._vendor.packaging.tags import sys_tags, cpython_tags, compatible_tags, platform_tags
    from pip._vendor.packaging.utils import parse_wheel_filename, canonicalize_name
    from pip._vendor.packaging.version import Version

REPO=Path(__file__).resolve().parents[1]
LOCK=json.loads((REPO/"development/runtime-lock.json").read_text())
OVERRIDES=json.loads((REPO/"development/runtime-artifact-overrides.json").read_text())


def request(url):
    parsed=urlparse(url)
    if parsed.scheme!="https" or parsed.hostname not in ("pypi.org","files.pythonhosted.org","github.com","download-r2.pytorch.org"):
        raise ValueError("Only official public PyPI artifact URLs are supported")
    return urllib.request.urlopen(url,timeout=60)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("profile",choices=sorted(LOCK["profiles"]))
    p.add_argument("output",type=Path)
    args=p.parse_args()
    profile=LOCK["profiles"][args.profile]
    if profile["kind"]!="venv":raise ValueError("Use the Conda explicit package lock for this profile")
    if profile.get("unresolvedDependencyMetadata"):raise ValueError("Resolve the recorded dependency metadata gaps before producing a complete wheelhouse")
    version=f"{sys.version_info.major}.{sys.version_info.minor}"
    target=tuple(map(int,profile["pythonMajorMinor"].split(".")))
    if not sys.platform.startswith("linux"):
        raise ValueError("This lock targets Linux x86_64")
    args.output.mkdir(parents=True,exist_ok=True)
    if version==profile["pythonMajorMinor"]:
        tags=list(sys_tags())
    else:
        abi=f"cp{target[0]}{target[1]}"
        platforms=list(platform_tags())
        tags=list(cpython_tags(target,[abi],platforms))+list(compatible_tags(target,abi,platforms))
    ranking={tag:i for i,tag in enumerate(tags)}
    artifacts={}
    for package in profile["packages"]:
        name,release=package["name"],package["version"]
        built=OVERRIDES["sourceBuiltWheels"].get(f"{canonicalize_name(name)}=={release}")
        if built:
            target=args.output/built["file"]
            if not target.is_file():raise ValueError(f"Provide the locked source-built wheel: {built['file']}")
            with target.open("rb") as stream:actual=hashlib.file_digest(stream,"sha256").hexdigest()
            if actual!=built["sha256"] or package["metadataSha256"]!=built["metadataSha256"]:raise ValueError("Source-built wheel differs from lock")
            artifacts[target.name]={"sha256":actual,"source":built["source"]["url"],"sourceArchive":built["source"],"license":package.get("license")}
            print(target.name,target.stat().st_size,flush=True)
            continue
        locked=package.get("originalArtifact") or OVERRIDES["originalWheels"].get(args.profile,{}).get(canonicalize_name(name))
        if locked:
            candidates_source=[{"filename":locked["file"],"url":locked["url"],
                "digests":{"sha256":locked["sha256"]},"packagetype":"bdist_wheel"}]
        else:
            with request(f"https://pypi.org/pypi/{quote(name)}/{quote(release)}/json") as response:
                candidates_source=json.load(response)["urls"]
        candidates=[]
        for item in candidates_source:
            if item["packagetype"]!="bdist_wheel":continue
            normalized,wheel_version,_,tags=parse_wheel_filename(item["filename"])
            supported=[ranking[tag] for tag in tags if tag in ranking]
            if supported and normalized==canonicalize_name(name) and wheel_version==Version(release):
                candidates.append((min(supported),item["filename"],item))
        if not candidates:raise ValueError(f"No compatible public wheel for {name}=={release}")
        candidates.sort(key=lambda item:(item[0],item[1]))
        if len(candidates)>1:
            # Multiple build tags may share a version but encode different metadata.
            # Select the original observed metadata rather than the lexical first wheel.
            matching=[]
            for candidate in candidates:
                item=candidate[2]
                if urlparse(item["url"]).hostname!="files.pythonhosted.org":continue
                try:
                    with request(item["url"]+".metadata") as response:
                        h=hashlib.sha256(response.read().replace(b"\r\n",b"\n")).hexdigest()
                except OSError:continue
                if h==package["metadataSha256"]:matching.append(candidate)
            if matching:candidates=matching
        _,filename,artifact=candidates[0]
        target=args.output/filename
        sha=hashlib.sha256()
        reused=False
        if target.exists():
            with target.open("rb") as stream:
                valid=hashlib.file_digest(stream,"sha256").hexdigest()==artifact["digests"]["sha256"]
            if valid:
                with target.open("rb") as stream:
                    while block:=stream.read(1024*1024):sha.update(block)
                reused=True
            else:
                raise ValueError(f"Existing incomplete artifact; move it aside before resuming: {filename}")
        for candidate in args.output.parent.glob("*/"+filename):
            if reused:break
            if candidate==target or not candidate.is_file() or candidate.is_symlink():continue
            with candidate.open("rb") as stream:
                if hashlib.file_digest(stream,"sha256").hexdigest()!=artifact["digests"]["sha256"]:
                    continue
            shutil.copy2(candidate,target)
            with target.open("rb") as stream:
                while block:=stream.read(1024*1024):sha.update(block)
            reused=True
            break
        if not reused:
            partial=target.with_name(target.name+".partial")
            with request(artifact["url"]) as response,partial.open("wb") as stream:
                while block:=response.read(1024*1024):
                    stream.write(block)
                    sha.update(block)
            if sha.hexdigest()!=artifact["digests"]["sha256"]:raise ValueError(f"PyPI digest mismatch: {filename}")
            partial.rename(target)
        if sha.hexdigest()!=artifact["digests"]["sha256"]:raise ValueError(f"PyPI digest mismatch: {filename}")
        with zipfile.ZipFile(target) as wheel:
            metadata_file,= [i for i in wheel.namelist()
                             if i.endswith(".dist-info/METADATA") and len(Path(i).parts)==2]
            installed_digest=hashlib.sha256(wheel.read(metadata_file).replace(b"\r\n",b"\n")).hexdigest()
            if installed_digest!=package["metadataSha256"]:
                raise ValueError(f"Wheel metadata differs from the captured installation: {filename}")
        artifacts[filename]={"sha256":sha.hexdigest(),"source":artifact["url"],"license":package.get("license")}
        print(filename,target.stat().st_size,flush=True)
    (args.output/"ARTIFACTS.json").write_text(json.dumps({"schema":1,"files":{k:v["sha256"] for k,v in artifacts.items()},"origins":artifacts},indent=2)+"\n")
if __name__=="__main__":main()
