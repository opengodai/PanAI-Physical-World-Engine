#!/usr/bin/env python3
"""Build the reviewed recovery companion archives from explicit verified inputs."""
import argparse
import hashlib
import json
from pathlib import Path
import tarfile

REPO=Path(__file__).resolve().parents[1]
NATIVE=json.loads((REPO/"development/native-lock.json").read_text())
TOOLCHAIN=json.loads((REPO/"development/toolchain-lock.json").read_text())
PROFILES=("flight-runtime-env","newton-env","marine-runtime-env","orbit-runtime-env","exchanger-runtime-env")


def digest(path):
    with path.open("rb") as stream:return hashlib.file_digest(stream,"sha256").hexdigest()


def expect(path,sha):
    if not path.is_file() or digest(path)!=sha:raise ValueError(f"Artifact mismatch: {path.name}")


def create_archive(target,entries):
    with tarfile.open(target,"x:gz",compresslevel=1) as stream:
        for path,name in entries:
            if path.is_dir():raise ValueError("Package entries must be explicitly enumerated")
            stream.add(path,arcname=name)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("prepared",type=Path)
    p.add_argument("output",type=Path)
    a=p.parse_args()
    base=a.prepared.resolve();output=a.output.resolve()
    output.mkdir()
    native=base/"redistributable-v3"
    manifest=json.loads((native/"DEVELOPMENT-ASSETS.json").read_text())
    entries=[(native/"DEVELOPMENT-ASSETS.json","native-assets/DEVELOPMENT-ASSETS.json")]
    for r in manifest["components"]:
        path=native/r["file"];expect(path,r["sha256"])
        entries.append((path,"native-assets/"+path.name))
        if r.get("sourceArchiveSha256"):
            source=native/(r["component"]+"-upstream-source.tar.gz")
            expect(source,r["sourceArchiveSha256"])
            entries.append((source,"native-assets/"+source.name))
    for component in ("openfoam","tbb"):
        for r in NATIVE["components"][component]["observedOriginalArtifacts"]:
            path=base/"native-debs"/component/r["filename"];expect(path,r["sha256"])
            entries.append((path,f"native-debs/{component}/{path.name}"))
    source=NATIVE["components"]["openfoam"]["correspondingSourceArchive"]
    path=base/"native-debs/openfoam"/source["file"];expect(path,source["sha256"])
    entries.append((path,"native-debs/openfoam/"+path.name))
    create_archive(output/"PanAI-Development-Recovery-native-assets.tar.gz",entries)

    entries=[]
    for r in TOOLCHAIN["portableTools"]:
        path=base/"toolchain-artifacts"/r["file"];expect(path,r["sha256"])
        entries.append((path,"toolchain-artifacts/"+path.name))
    for name in ("uv-LICENSE-MIT","uv-LICENSE-APACHE"):
        path=base/"toolchain-artifacts/licenses"/name
        if not path.is_file() or path.stat().st_size<100:raise ValueError("Missing uv license text")
        entries.append((path,"toolchain-artifacts/licenses/"+name))
    ts=base/"browser-build-deps/typescript-6.0.3.tgz"
    import base64
    lock=json.loads((REPO/"sdk/browser/package-lock.json").read_text())
    with ts.open("rb") as f:
        integrity="sha512-"+base64.b64encode(hashlib.file_digest(f,"sha512").digest()).decode()
    if integrity!=lock["packages"]["node_modules/typescript"]["integrity"]:raise ValueError("TypeScript integrity mismatch")
    entries.append((ts,"browser-build-deps/"+ts.name))
    create_archive(output/"PanAI-Development-Recovery-toolchain-assets.tar.gz",entries)

    entries=[]
    for profile in PROFILES:
        root=base/"wheelhouses"/profile
        record=json.loads((root/"ARTIFACTS.json").read_text())
        entries.append((root/"ARTIFACTS.json",f"wheelhouses/{profile}/ARTIFACTS.json"))
        for name,sha in record["files"].items():
            path=root/name;expect(path,sha)
            entries.append((path,f"wheelhouses/{profile}/{name}"))
        if record.get("correspondingSource"):
            source=record["correspondingSource"];path=base/source["file"];expect(path,source["sha256"])
            entries.append((path,"corresponding-source/"+path.name))
    create_archive(output/"PanAI-Development-Recovery-python-wheels.tar.gz",entries)
    # Original vendor SDKs and Linux toolchain Debs are deliberately external.
    manifest={"schema":1,"engineVersion":"0.8.4","nativeComponents":len(NATIVE["components"]),
              "nativeSourceSdkArchives":len(json.loads((native/"DEVELOPMENT-ASSETS.json").read_text())["components"]),
              "publishedWheelProfiles":list(PROFILES),
              "files":[{"file":p.name,"size":p.stat().st_size,"sha256":digest(p)} for p in sorted(output.iterdir())]}
    (output/"RECOVERY-MANIFEST.json").write_text(json.dumps(manifest,indent=2)+"\n")
    print(json.dumps(manifest,indent=2))


if __name__=="__main__":main()
