#!/usr/bin/env python3
"""Acquire exact Ubuntu toolchain Debs for offline container provisioning."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

LOCK=json.loads((Path(__file__).resolve().parents[1]/"development/toolchain-lock.json").read_text())
def sha(path):
    with path.open("rb") as stream:return hashlib.file_digest(stream,"sha256").hexdigest()
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("output",type=Path);a=p.parse_args()
    a.output.mkdir(parents=True,exist_ok=True)
    for record in LOCK["ubuntuToolchainDebs"]["packages"]:
        target=a.output/record["file"]
        if not target.exists():
            subprocess.run(["apt-get","download",record["Package"]+"="+record["Version"]],cwd=a.output,check=True,timeout=90)
        if not target.is_file() or sha(target)!=record["sha256"]:
            raise ValueError(f"Exact original Deb not available: {record['file']}")
    print("Verified",len(LOCK["ubuntuToolchainDebs"]["packages"]),"Ubuntu Deb artifacts")
