#!/usr/bin/env python3
"""Package an installed PanAI platform and its SDKs for Linux x86_64."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tarfile
import tempfile


LAUNCHER = """#!/bin/sh
set -eu
pwe_root=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
export PATH="$pwe_root/tools/bin:$PATH"
export LD_LIBRARY_PATH="$pwe_root/lib:$pwe_root/openfoam/lib/dummy:$pwe_root/openfoam/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
if [ -d "$pwe_root/python" ]; then
    export PYTHONHOME="$pwe_root/python"
    export PYTHONPATH="$pwe_root/python/site"
    export PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1
fi
if [ -d "$pwe_root/openfoam" ]; then
    export WM_PROJECT_DIR="$pwe_root/openfoam" WM_PROJECT=OpenFOAM WM_PROJECT_VERSION=13 WM_OPTIONS=linux64GccDPInt32Opt
    export FOAM_ETC="$pwe_root/openfoam/etc" FOAM_LIBBIN="$pwe_root/openfoam/lib" FOAM_APPBIN="$pwe_root/openfoam/bin"
    export PANAI_OPENFOAM_BIN="${PANAI_OPENFOAM_BIN:-$FOAM_APPBIN}"
fi
if [ -x "$pwe_root/tools/bin/IfcConvert" ]; then
    export PANAI_IFCCONVERT="${PANAI_IFCCONVERT:-$pwe_root/tools/bin/IfcConvert}"
fi
if [ -x "$pwe_root/tools/bin/kicad-cli" ]; then
    export PANAI_KICAD_CLI="${PANAI_KICAD_CLI:-$pwe_root/tools/bin/kicad-cli}"
fi
if [ -x "$pwe_root/tools/bin/git" ]; then
    export PANAI_GIT="${PANAI_GIT:-$pwe_root/tools/bin/git}"
fi
if [ -d "$pwe_root/share/panai/usd/pluginfo" ]; then
    export PXR_PLUGINPATH_NAME="$pwe_root/share/panai/usd/pluginfo"
    export OMNISOLID_PLUGIN_PATH="$pwe_root/share/panai/usd/omniSolid/resources"
fi
if [ -d "$pwe_root/share/panai/occt/XSTEPResource" ]; then
    export CSF_STEPDefaults="$pwe_root/share/panai/occt/XSTEPResource"
fi
if [ "${1:-}" = simulate ]; then
    pwe_physx=${PANAI_OVPHYSX_ROOT:-$pwe_root/tools/ovphysx}
    pwe_ovstage=${PANAI_OVSTAGE_ROOT:-$pwe_root/tools/ovstage}
    export PHYSX_USD_SCHEMAS_ROOT="${PHYSX_USD_SCHEMAS_ROOT:-$pwe_root/tools/physx-schemas}"
    if [ ! -r "$pwe_physx/lib/libovphysx.so.0" ] || [ ! -r "$pwe_ovstage/bin/libovstage-dynamic.so" ] ||
       [ ! -f "$PHYSX_USD_SCHEMAS_ROOT/physx_usd_schemas/PhysxSchema/resources/plugInfo.json" ]; then
        echo "simulate requires OVPhysX, OVStage, and PhysX USD schemas. See README." >&2
        exit 69
    fi
    pwe_stage_bin=$pwe_ovstage/bin
    export LD_LIBRARY_PATH="$LD_LIBRARY_PATH:$pwe_physx/lib:$pwe_physx/plugins:$pwe_stage_bin:$pwe_stage_bin/plugins:$pwe_stage_bin/plugins/omni.client.lib:$pwe_stage_bin/plugins/omni.usd_resolver"
fi
exec "$pwe_root/bin/panai-physical-world-engine" "$@"
"""
REQUIRED = {
    "panai-advanced-cae", "panai-fluid-structure", "panai-casting-optimize", "panai-platform",
    "bim-open3d", "bim-openusd", "panai-cad", "panai-casting", "panai-casting-calibrate",
    "panai-casting-feedback", "panai-casting-fill", "panai-casting-mesh", "panai-casting-study",
    "panai-casting-thermal", "panai-drop-cutter", "panai-eda", "panai-elasticity", "panai-fit-plane",
    "panai-hdl", "panai-ifc", "panai-ifc-preview", "panai-mesh-audit", "panai-physical-world-engine",
    "panai-open3d-gaussian", "panai-physx-simulate", "panai-project", "panai-reconstruct", "panai-register",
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


def validate_tree(root):
    for path in root.rglob("*"):
        if path.is_symlink():
            if Path(path.readlink()).is_absolute() or not path.resolve(strict=True).is_relative_to(root):
                raise ValueError(f"Non-portable symlink: {path.relative_to(root)}")
        elif not path.is_dir() and not stat.S_ISREG(path.stat().st_mode):
            raise ValueError(f"Unsupported package entry: {path.relative_to(root)}")


def merge_overlay(source, target):
    validate_tree(source)
    for path in sorted(source.rglob("*")):
        relative = path.relative_to(source)
        output = target / relative
        if not output.parent.resolve().is_relative_to(target):
            raise ValueError(f"Dependency path escapes the install: {relative}")
        if output.is_symlink():
            raise ValueError(f"Dependency conflicts with an installed link: {relative}")
        if path.is_dir() and not path.is_symlink():
            output.mkdir(exist_ok=True)
        elif output.exists():
            raise ValueError(f"Dependency conflicts with an installed file: {relative}")
        elif path.is_symlink():
            output.symlink_to(path.readlink())
        else:
            shutil.copy2(path, output)


def write_checksums(root, target):
    with target.open("x", encoding="utf-8") as checksums:
        for path in sorted(root.rglob("*")):
            if path == target or path.is_symlink() or not path.is_file():
                continue
            with path.open("rb") as entry:
                checksums.write(f"{hashlib.file_digest(entry, 'sha256').hexdigest()}  {path.relative_to(root).as_posix()}\n")


def check_stable_version(label, repo, cpp_sdk, browser_version):
    expected = re.fullmatch(r"v?([0-9]+\.[0-9]+\.[0-9]+)", label)
    if expected is None:
        return
    paths = {
        "CMake project": (repo / "CMakeLists.txt", r"\bproject\(PanAIPhysicalWorldEngine\s+VERSION\s+(\d+\.\d+\.\d+)\b"),
        "C++ header": (cpp_sdk / "include/panai/panai-engine.hpp", r'\bengineVersion\[\]\s*=\s*"([^"]+)"'),
        "C++ CMake package": (cpp_sdk / "lib/cmake/PanAIPhysicalWorldEngine/PanAIPhysicalWorldEngineConfigVersion.cmake",
                              r'(?m)^set\(PACKAGE_VERSION\s+"([^"]+)"\)'),
    }
    versions = {"Browser SDK": browser_version}
    for name, (path, pattern) in paths.items():
        version = re.search(pattern, path.read_text(encoding="utf-8")) if path.is_file() else None
        versions[name] = version[1] if version else None
    for name, actual in versions.items():
        if actual != expected[1]:
            raise ValueError(f"{name} version {actual!r} does not match release version {expected[1]}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("repo", "runtime", "cpp_sdk", "browser_sdk", "output"):
        parser.add_argument(name, type=lambda p: Path(p).resolve())
    parser.add_argument("--label", required=True)
    parser.add_argument("--casting-runtime", type=lambda p: Path(p).resolve())
    parser.add_argument("--runtime-overlay", type=Path)
    parser.add_argument("--sdk-overlay", type=Path)
    parser.add_argument("--dependency-manifest", type=Path)
    parser.add_argument("--browser-build-dependencies", type=lambda p: p.resolve(strict=True), metavar="DIRECTORY")
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", args.label):
        parser.error("Invalid release label")
    offline_inputs = (args.runtime_overlay, args.sdk_overlay, args.dependency_manifest, args.browser_build_dependencies)
    if any(offline_inputs) and not all(offline_inputs):
        parser.error("Provide runtime, C++ and browser dependencies with their provenance manifest")
    dependencies = None
    if args.dependency_manifest:
        dependencies = json.loads(args.dependency_manifest.read_bytes())
        if not isinstance(dependencies.get("components"), list) or not dependencies["components"] or not isinstance(
            dependencies.get("hostRequirements"), list
        ):
            parser.error("The dependency manifest needs components and hostRequirements")
    commit = git(args.repo, "rev-parse", "HEAD")
    if git(args.repo, "status", "--porcelain", "--untracked-files=no"):
        parser.error("Packaging requires a clean tracked source tree")
    missing = sorted(name for name in REQUIRED if not (args.runtime/"bin"/name).is_file())
    if missing:
        parser.error("Incomplete engine installation: " + ", ".join(missing))
    for path in (args.runtime/"lib/panai/libPanaiCastingFoam.so",
                 args.runtime/"share/panai/xr/index.html",
                 args.runtime/"bin/libpanai-thermal-exchange.so",
                 args.runtime/"bin/physical_ai_thermal_network.py",
                 args.runtime/"bin/panai_physical_state_contract.py",
                 args.runtime/"bin/building_wall.py",
                 args.runtime/"bin/building_thermal_bridge.py",
                 args.runtime/"bin/building_energy_model.py",
                 args.runtime/"share/panai/examples/building-energy-example.json",
                 args.cpp_sdk/"include/panai/thermal_exchange.h",
                 args.cpp_sdk/"lib/libpanai-thermal-exchange.so",
                 args.cpp_sdk/"include/panai/casting.hpp", args.browser_sdk):
        if not path.is_file():
            parser.error(f"Missing package input: {path}")
    with tarfile.open(args.browser_sdk) as browser:
        info = json.load(browser.extractfile("package/package.json"))
    if info.get("gitHead") != commit:
        parser.error("Browser SDK gitHead does not match the source commit")
    try:
        check_stable_version(args.label, args.repo, args.cpp_sdk, info.get("version"))
    except ValueError as error:
        parser.error(str(error))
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
        cpp_sdk = scratch/"cpp-sdk"
        shutil.copytree(args.cpp_sdk, cpp_sdk, symlinks=True)
        launcher = platform/"panai"
        launcher.write_text(LAUNCHER)
        launcher.chmod(0o755)
        if dependencies:
            merge_overlay(args.runtime_overlay.resolve(strict=True), platform)
            merge_overlay(args.sdk_overlay.resolve(strict=True), cpp_sdk)
            for root in (platform, cpp_sdk):
                shutil.copyfile(args.dependency_manifest, root/"share/panai/OFFLINE-DEPENDENCIES.json")
                validate_tree(root)
                write_checksums(root, root/"FILES.sha256")
        stage = scratch/"assets"
        stage.mkdir()
        archive(platform, stage/f"{prefix}-platform-linux-x86_64.tar.gz", epoch)
        archive(cpp_sdk, stage/f"{prefix}-cpp-sdk-linux-x86_64.tar.gz", epoch)
        shutil.copy2(args.browser_sdk, stage/args.browser_sdk.name)
        if dependencies:
            validate_tree(args.browser_build_dependencies)
            archive(args.browser_build_dependencies, stage/f"{prefix}-browser-build-deps-linux-x86_64.tar.gz", epoch)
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
                              "Open3D 0.20 Vulkan rendering resources", "USD-BREP plugins", "OpenVDB", "OpenCAMLib",
                              "Manifold 3.5.5 CMake SDK"],
                "simulation": ["OVPhysX", "OVStage", "NVIDIA driver", "CUDA libraries", "MFEM", "Gazebo Sim 10.7 runtime"],
                "manufacturing": ["OpenFOAM Foundation 13 DP/Int32", "Gmsh", "KiCad CLI", "HDL simulator"],
                "reconstruction": ["Python", "pycolmap-cuda12"],
            },
            "platformNeedsHostDependencies": True,
            "artifactNames": sorted(path.name for path in stage.iterdir()),
        }
        if dependencies:
            manifest["hostDependencies"] = dependencies["hostRequirements"]
            manifest["offlineDependencyComponents"] = dependencies["components"]
        (stage/"PLATFORM-MANIFEST.json").write_text(json.dumps(manifest, indent=2)+"\n")
        write_checksums(stage, stage/"SHA256SUMS")
        if args.output.exists():
            parser.error("Output directory already exists")
        stage.rename(args.output)


if __name__ == "__main__":
    main()
