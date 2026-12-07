#!/usr/bin/env python3
"""Download the exact public Conda artifacts captured in the development lock."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import urllib.request
from urllib.parse import urlparse, unquote

REPO=Path(__file__).resolve().parents[1]
LOCK=json.loads((REPO/"development/runtime-lock.json").read_text())


def fetch(package,output):
    url=package.get("url")
    if not url:raise ValueError(f"No verified public origin for {package['name']}")
    parsed=urlparse(url)
    if parsed.scheme!="https" or parsed.hostname not in ("conda.anaconda.org","repo.anaconda.com","conda.software.inl.gov") or parsed.query or parsed.fragment:
        raise ValueError("Unapproved Conda archive origin")
    name=unquote(Path(parsed.path).name)
    if Path(name).name!=name:raise ValueError("Invalid Conda filename")
    archive=output/name
    checks={k:hashlib.new(k) for k in ("sha256","md5")}
    if archive.exists():
        with archive.open("rb") as stream:
            while block:=stream.read(1024*1024):
                for h in checks.values():h.update(block)
    else:
        partial=archive.with_name(archive.name+".partial")
        with urllib.request.urlopen(url,timeout=60) as response,partial.open("wb") as stream:
            while block:=response.read(1024*1024):
                stream.write(block)
                for h in checks.values():h.update(block)
        for algorithm in checks:
            if package.get(algorithm) and checks[algorithm].hexdigest()!=package[algorithm]:
                raise ValueError(f"Locked Conda digest mismatch: {name}")
        partial.rename(archive)
    for algorithm in checks:
        if package.get(algorithm) and checks[algorithm].hexdigest()!=package[algorithm]:
            raise ValueError(f"Locked Conda digest mismatch: {name}")
    if not any(package.get(k) for k in checks):raise ValueError(f"No locked artifact digest: {name}")
    return name,{"sha256":checks["sha256"].hexdigest(),"source":url,"size":archive.stat().st_size}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile",choices=sorted(LOCK["profiles"]))
    parser.add_argument("output",type=Path)
    parser.add_argument("--jobs",type=int,default=4)
    args=parser.parse_args()
    profile=LOCK["profiles"][args.profile]
    if profile["kind"]!="conda":raise ValueError("Choose a Conda runtime profile")
    args.output.mkdir(parents=True,exist_ok=True)
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        results=dict(pool.map(lambda data:fetch(data,args.output),profile["condaPackages"]))
    (args.output/"ARTIFACTS.json").write_text(json.dumps({"schema":1,"files":{k:v["sha256"] for k,v in results.items()},"origins":results},indent=2)+"\n")
    print("Verified Conda packages",len(results))
if __name__=="__main__":main()
