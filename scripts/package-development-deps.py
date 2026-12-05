#!/usr/bin/env python3
"""Pack the explicitly reviewed permissive source components from the recovery lock."""
import argparse
import hashlib
import json
from pathlib import Path
import tarfile
import subprocess
import tempfile

REPO=Path(__file__).resolve().parents[1]
LOCK=json.loads((REPO/"development/native-lock.json").read_text())
SELECTED={
    "manifold":("LICENSE","Apache License"),
    "nanovdb":("../LICENSE","Apache License"),
    "three":("LICENSE","MIT License"),
    "usd_brep":("LICENSE","Apache License"),
    "cgal":("LICENSE","GNU General Public License"),
    "mfem":("LICENSE","BSD 3-Clause License"),
    "openvdb":("LICENSE","Apache License"),
    "opencamlib":("COPYING","GNU LESSER GENERAL PUBLIC LICENSE"),
}


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream,"sha256").hexdigest()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("bindings",type=Path)
    p.add_argument("output",type=Path)
    args=p.parse_args()
    config=json.loads(args.bindings.read_text())
    bindings=config["components"]
    args.output.mkdir()
    records=[]
    for name,(license_relative,expected) in SELECTED.items():
        root=Path(bindings[name]).resolve()
        source_value=config.get("nativeSourceRoots",{}).get(name)
        source=Path(source_value).resolve() if source_value else None
        license_path=(source or root)/license_relative
        license_text=license_path.read_text()
        policies=("apache-source","mit-package","gpl-lgpl-source","bsd-sdk-with-source","apache-sdk-with-source","lgpl-sdk-with-source")
        if expected not in license_text or LOCK["components"][name]["redistribution"] not in policies:
            raise ValueError(f"Unreviewed license for {name}")
        for path in root.rglob("*"):
            if path.is_symlink() and not path.resolve().is_relative_to(root):
                raise ValueError(f"Out-of-tree dependency link in {name}: {path.relative_to(root)}")
        archive=args.output/(name+".tar.gz")
        def filter_entry(entry):
            if ".git" in Path(entry.name).parts or "__pycache__" in Path(entry.name).parts:return None
            entry.uid=entry.gid=0
            entry.uname=entry.gname=""
            return entry
        source_archive=None
        if source:
            commit=subprocess.check_output(["git","-C",source,"rev-parse","HEAD"],text=True).strip()
            if commit!=LOCK["components"][name]["sourceCommit"]:raise ValueError("SDK source revision mismatch")
            subprocess.run(["git","-C",source,"diff","--quiet","HEAD"],check=True)
            source_archive=args.output/(name+"-upstream-source.tar.gz")
            with source_archive.open("xb") as file:
                subprocess.run(["git","-C",source,"archive","--format=tar.gz",commit],stdout=file,check=True,timeout=90)
        with tarfile.open(archive,"x:gz",compresslevel=3) as stream:
            for item in sorted(root.iterdir()):
                stream.add(item,arcname=item.name,filter=filter_entry)
            if name=="nanovdb" and not (root/"LICENSE").is_file():
                stream.add(license_path,arcname="LICENSE",filter=filter_entry)
            if source:
                stream.add(license_path,arcname="UPSTREAM-LICENSE",filter=filter_entry)
                stream.add(source_archive,arcname="UPSTREAM-SOURCE.tar.gz",filter=filter_entry)
        records.append({"component":name,"file":archive.name,"sha256":sha(archive),
                        "version":LOCK["components"][name]["version"],
                        "upstream":LOCK["components"][name]["upstream"],
                        "licenseSha256":sha(license_path),"license":expected})
        if source_archive:
            records[-1]["sourceArchiveSha256"]=sha(source_archive)
            records[-1]["sourceCommit"]=commit
        print(name,archive.stat().st_size)
    (args.output/"DEVELOPMENT-ASSETS.json").write_text(json.dumps({"schema":1,"components":records},indent=2)+"\n")
if __name__=="__main__":
    main()
