#!/usr/bin/env python3
"""Package an installed PanAI platform and its SDKs for Linux x86_64."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import tempfile


LAUNCHER = """#!/bin/sh
set -eu
pwe_root=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
if [ -n "${PANAI_PLATFORM_ENV:-}" ]; then
    . "$PANAI_PLATFORM_ENV"
fi
export LD_LIBRARY_PATH="$pwe_root/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
exec "$pwe_root/bin/panai-physical-world-engine" "$@"
"""
REQUIRED = {
    "bim-open3d", "bim-openusd", "panai-cad", "panai-casting", "panai-casting-calibrate",
    "panai-casting-feedback", "panai-casting-fill", "panai-casting-mesh", "panai-casting-study",
    "panai-casting-thermal", "panai-drop-cutter", "panai-eda", "panai-elasticity", "panai-fit-plane",
    "panai-hdl", "panai-ifc", "panai-ifc-preview", "panai-mesh-audit", "panai-physical-world-engine",
    "panai-physx-simulate", "panai-project", "panai-reconstruct", "panai-register",
    "panai-usd-assemble", "panai-usd-brep", "panai-vcs", "panai-vdb",
}


def git(repo, *args):
    return subprocess.check_output(["git", "-C", repo, *args], text=True, timeout=30).strip()


def archive(source, target, epoch):
    def normalize(entry):
        entry.uid = entry.gid = 0
        entry.uname = entry.gname = ""
        entry.mtime = epoch
        return entry

    with tarfile.open(target, "x:gz", compresslevel=1) as stream:
        stream.add(source, arcname=".", filter=normalize)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("repo", "runtime", "cpp_sdk", "browser_sdk", "output"):
        parser.add_argument(name, type=lambda p: Path(p).resolve())
    parser.add_argument("--label", required=True)
    parser.add_argument("--casting-runtime", type=lambda p: Path(p).resolve())
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", args.label):
        parser.error("Invalid release label")
    commit = git(args.repo, "rev-parse", "HEAD")
    if git(args.repo, "status", "--porcelain", "--untracked-files=no"):
        parser.error("Packaging requires a clean tracked source tree")
    missing = sorted(name for name in REQUIRED if not (args.runtime/"bin"/name).is_file())
    if missing:
        parser.error("Incomplete engine installation: " + ", ".join(missing))
    for path in (args.runtime/"lib/panai/libPanaiCastingFoam.so",
                 args.runtime/"share/panai/xr/index.html",
                 args.cpp_sdk/"include/panai/casting.hpp", args.browser_sdk):
        if not path.is_file():
            parser.error(f"Missing package input: {path}")
    with tarfile.open(args.browser_sdk) as browser:
        info = json.load(browser.extractfile("package/package.json"))
    if info.get("gitHead") != commit:
        parser.error("Browser SDK gitHead does not match the source commit")
    for component in (args.runtime, args.cpp_sdk):
        identity = component/"share/panai/SOURCE-COMMIT"
        if not identity.is_file() or identity.read_text().strip() != commit:
            parser.error(f"Missing or mismatched install identity: {identity}")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    epoch = int(git(args.repo, "show", "-s", "--format=%ct", commit))
    prefix = f"PanAI-Physical-World-Engine-{args.label}-{commit[:7]}"
    with tempfile.TemporaryDirectory(dir=args.output.parent) as temporary:
        scratch = Path(temporary)
        platform = scratch/"platform"
        shutil.copytree(args.runtime, platform, symlinks=True)
        launcher = platform/"panai"
        launcher.write_text(LAUNCHER)
        launcher.chmod(0o755)
        stage = scratch/"assets"
        stage.mkdir()
        archive(platform, stage/f"{prefix}-platform-linux-x86_64.tar.gz", epoch)
        archive(args.cpp_sdk, stage/f"{prefix}-cpp-sdk-linux-x86_64.tar.gz", epoch)
        shutil.copy2(args.browser_sdk, stage/args.browser_sdk.name)
        if args.casting_runtime:
            with tarfile.open(args.casting_runtime) as casting:
                identity = casting.extractfile("./SOURCE-COMMIT")
                if identity is None or identity.read().decode().strip() != commit:
                    parser.error("Casting runtime does not match the source commit")
            shutil.copy2(args.casting_runtime, stage/args.casting_runtime.name)
        with (stage/f"{prefix}-source.tar.gz").open("xb") as source:
            subprocess.run(["git", "-C", args.repo, "archive", "--format=tar.gz", commit],
                           stdout=source, check=True, timeout=30)
        manifest = {
            "sourceCommit": commit,
            "enabledPrograms": sorted(REQUIRED),
            "hostDependencies": {
                "geometry": ["IfcConvert", "Open CASCADE", "IfcOpenShell", "Open3D", "OpenUSD",
                             "USD-BREP plugins", "OpenVDB", "OpenCAMLib"],
                "simulation": ["OVPhysX", "OVStage", "NVIDIA driver", "CUDA libraries", "MFEM"],
                "manufacturing": ["OpenFOAM Foundation 13 DP/Int32", "Gmsh", "KiCad CLI", "HDL simulator"],
                "reconstruction": ["Python", "pycolmap-cuda12"],
            },
            "platformNeedsHostDependencies": True,
            "artifactNames": sorted(path.name for path in stage.iterdir()),
        }
        (stage/"PLATFORM-MANIFEST.json").write_text(json.dumps(manifest, indent=2)+"\n")
        with (stage/"SHA256SUMS").open("x") as checksums:
            for path in sorted(stage.iterdir()):
                if path.name == "SHA256SUMS":
                    continue
                with path.open("rb") as entry:
                    checksums.write(f"{hashlib.file_digest(entry, 'sha256').hexdigest()}  {path.name}\n")
        if args.output.exists():
            parser.error("Output directory already exists")
        stage.rename(args.output)


if __name__ == "__main__":
    main()
