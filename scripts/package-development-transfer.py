#!/usr/bin/env python3
"""Assemble a self-contained local transfer directory from acquired recovery assets.

Local-transfer contents are intentionally distinct from the redistributable release.
Vendor SDKs and unavailable runtimes remain explicit external requirements.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil

REPO=Path(__file__).resolve().parents[1]
NATIVE=json.loads((REPO/"development/native-lock.json").read_text())
RUNTIMES=json.loads((REPO/"development/runtime-lock.json").read_text())
TOOLS=json.loads((REPO/"development/toolchain-lock.json").read_text())


def sha(path):
    with path.open("rb") as stream:return hashlib.file_digest(stream,"sha256").hexdigest()


def copy(path,destination,expected=None):
    if expected and sha(path)!=expected:raise ValueError(f"Incorrect source artifact: {path.name}")
    destination.parent.mkdir(parents=True,exist_ok=True)
    if destination.exists():
        if sha(destination)!=sha(path):raise ValueError(f"Transfer already contains conflicting {destination.name}")
        return
    try:os.link(path,destination)
    except OSError:shutil.copy2(path,destination)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("prepared",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--git-bundle",type=Path)
    args=p.parse_args()
    base=args.prepared.resolve();out=args.output.resolve()
    out.mkdir(parents=True,exist_ok=True)
    records=[]
    for folder in ("redistributable-v3","local-colmap-site"):
        manifest=json.loads((base/folder/"DEVELOPMENT-ASSETS.json").read_text())
        for r in manifest["components"]:
            copy(base/folder/r["file"],out/"native-assets"/r["file"],r["sha256"])
            records.append(r)
            if r.get("sourceArchiveSha256"):
                name=r["component"]+"-upstream-source.tar.gz"
                copy(base/folder/name,out/"native-assets"/name,r["sourceArchiveSha256"])
    (out/"native-assets/DEVELOPMENT-ASSETS.json").write_text(json.dumps({"schema":1,"components":records},indent=2)+"\n")
    for spec in (NATIVE["publishedDependencyArchive"],NATIVE["publishedRuntimeArchive"],TOOLS["nodePreviouslyPublished"]):
        copy(base/"published"/spec["file"],out/"published"/spec["file"],spec["sha256"])
    for r in TOOLS["portableTools"]:
        copy(base/"toolchain-artifacts"/r["file"],out/"toolchain-artifacts"/r["file"],r["sha256"])
    for name in ("uv-LICENSE-MIT","uv-LICENSE-APACHE"):
        copy(base/"toolchain-artifacts/licenses"/name,out/"toolchain-artifacts/licenses"/name)
    for r in TOOLS["ubuntuToolchainDebs"]["packages"]:
        copy(base/"toolchain-debs"/r["file"],out/"toolchain-debs"/r["file"],r["sha256"])
    for component in ("tbb","openfoam"):
        for spec in NATIVE["components"][component]["observedOriginalArtifacts"]:
            copy(base/"native-debs"/component/spec["filename"],out/"native-debs"/component/spec["filename"],spec["sha256"])
    source=NATIVE["components"]["openfoam"]["correspondingSourceArchive"]
    copy(base/"native-debs/openfoam"/source["file"],out/"native-debs/openfoam"/source["file"],source["sha256"])
    for c,spec in NATIVE["components"].items():
        record=spec.get("originalArchive")
        if record and (base/"original-components"/record["file"]).is_file():
            copy(base/"original-components"/record["file"],out/"original-components"/record["file"],record["sha256"])
    copy(base/"browser-build-deps/typescript-6.0.3.tgz",out/"browser-build-deps/typescript-6.0.3.tgz")
    wheelhouses={p.name:p for p in (base/"wheelhouses").iterdir() if (p/"ARTIFACTS.json").is_file()}
    if (base/"chrono-wheelhouse/ARTIFACTS.json").is_file():wheelhouses["chrono"]=base/"chrono-wheelhouse"
    for name,p in wheelhouses.items():
        record=json.loads((p/"ARTIFACTS.json").read_text())
        copy(p/"ARTIFACTS.json",out/"wheelhouses"/name/"ARTIFACTS.json")
        for filename,sha_value in record["files"].items():
            if Path(filename).name!=filename:raise ValueError("Invalid wheelhouse filename")
            copy(p/filename,out/"wheelhouses"/name/filename,sha_value)
        if record.get("correspondingSource"):
            source=record["correspondingSource"]
            copy(base/source["file"],out/"corresponding-source"/source["file"],source["sha256"])
    partial_profiles=[]
    for p in sorted((base/"wheelhouses").iterdir()):
        manifest=p/"PARTIAL-ARTIFACTS.json"
        if p.name in wheelhouses or not manifest.is_file():continue
        record=json.loads(manifest.read_text())
        copy(manifest,out/"wheelhouses"/p.name/manifest.name)
        for filename,sha_value in record["files"].items():
            if Path(filename).name!=filename:raise ValueError("Invalid partial artifact filename")
            copy(p/filename,out/"wheelhouses"/p.name/filename,sha_value)
        partial_profiles.append(p.name)
    host_folder=base/"system-gdal-debs"
    host_manifest=host_folder/"ARTIFACTS.json"
    host_complete=[]
    if host_manifest.is_file():
        record=json.loads(host_manifest.read_text())
        expected={r["file"]:r["sha256"] for r in RUNTIMES["profiles"]["system-gdal"]["hostDependencyArtifacts"]}
        if record["files"]!=expected or record.get("offlineContainerVerified") is not True:
            raise ValueError("Incomplete GDAL host artifact manifest")
        host_complete.append("system-gdal")
    else:
        host_manifest=host_folder/"PARTIAL-ARTIFACTS.json"
    if host_manifest.is_file():
        record=json.loads(host_manifest.read_text())
        copy(host_manifest,out/"system-gdal-debs"/host_manifest.name)
        for filename,expected in record["files"].items():
            if Path(filename).name!=filename:raise ValueError("Invalid host artifact filename")
            copy(host_folder/filename,out/"system-gdal-debs"/filename,expected)
    # Source-built wheels retain their corresponding original source and exact wheel.
    overrides_path=REPO/"development/runtime-artifact-overrides.json"
    if overrides_path.is_file():
        overrides=json.loads(overrides_path.read_text())
        for entry in overrides.get("vendorRuntimeArchives",{}).values():
            source=base/"vendor-runtime-archives"/entry["file"]
            if source.is_file():copy(source,out/"vendor-runtime-archives"/entry["file"],entry["sha256"])
        for entry in overrides.get("sourceBuiltWheels",{}).values():
            source=entry["source"]
            source_dir=base/"source-built-wheels"
            if (source_dir/source["file"]).is_file():
                copy(source_dir/source["file"],out/"source-built-wheels"/source["file"],source["sha256"])
            if (source_dir/entry["file"]).is_file():
                copy(source_dir/entry["file"],out/"source-built-wheels"/entry["file"],entry["sha256"])
    if (base/"ubuntu-26.04-image.tar").is_file():copy(base/"ubuntu-26.04-image.tar",out/"ubuntu-26.04-image.tar")
    if args.git_bundle:copy(args.git_bundle,out/"source"/args.git_bundle.name)
    copy(REPO/"development/bindings.example.json",out/"bindings.example.json")
    copy(REPO/"development/RECOVERY.md",out/"RECOVERY.md")
    missing=sorted(set(RUNTIMES.get("requiredProfiles",RUNTIMES["profiles"]))-set(wheelhouses)-set(host_complete))
    status={"scope":"local transfer; redistribution rights differ by component",
            "nativeRecoveredComponentCount":21,"vendorComponents":["ovphysx","ovstage","physx_schemas","cuda13"],
            "artifactProfiles":sorted(set(wheelhouses)|set(host_complete)),"containerHostProfiles":host_complete,"partialArtifactProfiles":partial_profiles,"missingRequiredProfiles":missing,
            "unmappedBackends":[k for k,v in RUNTIMES["backends"].items() if not v.get("profile")]}
    (out/"RECOVERY-STATUS.json").write_text(json.dumps(status,indent=2)+"\n")
    paths=sorted(p for p in out.rglob("*") if p.is_file() and p.name!="SHA256SUMS")
    with (out/"SHA256SUMS").open("w") as stream:
        for path in paths:stream.write(f"{sha(path)}  {path.relative_to(out).as_posix()}\n")
    print(json.dumps(status,indent=2))


if __name__=="__main__":main()
