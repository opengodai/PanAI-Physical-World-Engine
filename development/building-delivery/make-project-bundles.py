"""Create independently cloneable snapshots of the two civil building projects.

Only previously verified civil source archives are accepted, and every source
member must match the current committed upstream tree. No upstream Git history
is copied and no remote repository is created.
"""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import subprocess
import sys
import tarfile


REPO = Path(__file__).resolve().parents[2]
NOTICES = {"LICENSE.md", "THIRD_PARTY_NOTICES.md"}
SDK_FIXTURES = {"include/panai/staged-file.hpp", "formats/fixtures/baseplate.ifc"}
APP_FIXTURES = {
    "physical-ai/" + name for name in (
        "building-wall-example.json", "building-thermal-bridge-example.json",
        "building-energy-example.json", "building-thermal-example.ifc",
        "building-window-example.ifc", "building-thermal-registry.json",
        "building-thermal-example.json", "building-window-example.json",
        "building-operations-example.json", "building-heat-pump-example.json",
        "building-annual-example.json",
    )
}
PROJECTS = (
    ("PanAI-BuildingSDK", "native/building-sdk", ("native/building-sdk/", "native/thermal/", "ifc/"), SDK_FIXTURES),
    ("PanAI-CivilBuildingPlatform", "platform/building-civil",
     ("platform/building-civil/", "platform/building-model-tools/", "platform/building-hvac/", "platform/building-energy/"),
     APP_FIXTURES),
)


def call(*args, cwd=None, timeout=120):
    subprocess.run(args, cwd=cwd, check=True, timeout=timeout)


def read(*args, cwd=None, timeout=30):
    return subprocess.check_output(args, cwd=cwd, timeout=timeout)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def verified_source(archive, project, prefixes, fixtures, source_repo, origin):
    members = {}
    total = 0
    with tarfile.open(archive, "r:gz") as stream:
        for member in stream:
            path = PurePosixPath(member.name)
            name = path.as_posix()
            if (not member.isfile() or path.is_absolute() or ".." in path.parts or
                    name != member.name or name in members or
                    not (name in NOTICES | fixtures or name.startswith(prefixes))):
                raise ValueError(f"Unexpected {project} source member: {member.name}")
            # The SDK snapshot is the existing CPU building delivery.
            if name.endswith(".cu") or member.size > 2 * 1024 * 1024:
                raise ValueError(f"Unexpected source type/size: {name}")
            total += member.size
            if total > 16 * 1024 * 1024:
                raise ValueError("Source snapshot exceeds expected building package size")
            payload = stream.extractfile(member).read()
            original = read("git", "-C", str(source_repo), "show", f"{origin}:{name}")
            if payload != original:
                raise ValueError(f"Archive member differs from committed source: {name}")
            members[name] = payload
    if not (NOTICES | fixtures) <= members.keys():
        raise ValueError(f"Required {project} sources or fixtures are missing")
    return members


def create_project(project, entry, prefixes, fixtures, args, expected_hash, source_repo, origin):
    archive = args.release_dir / f"{project}-0.8.7-source.tar.gz"
    archive_hash = sha256(archive.read_bytes())
    if archive_hash != expected_hash:
        raise ValueError(f"Source archive checksum mismatch: {project}")
    files = verified_source(archive, project, prefixes, fixtures, source_repo, origin)
    if f"{entry}/CMakeLists.txt" not in files:
        raise ValueError(f"Standalone entry is absent: {project}")

    directory = args.output_dir / project
    directory.mkdir()
    for name, data in files.items():
        target = directory / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    provenance = {
        "upstream_repository": (
            "opengodai/PanAI-Physical-World-Engine" if source_repo == REPO
            else "opengodai/PanAI-Physical-World-Platform"
        ),
        "upstream_commit": origin,
        "release_version": "0.8.7",
        "source_archive_sha256": archive_hash,
        "scope": "independent civil building subset",
        "upstream_history_included": False,
    }
    (directory / "SOURCE-ORIGIN.json").write_text(json.dumps(provenance, indent=2) + "\n", encoding="utf-8")
    (directory / "README.md").write_text(
        f"# {project}\n\n"
        "**v0.8.7 — independent civil building release.**\n\n"
        "Independent civil building source snapshot. Original history remains in the upstream project.\n\n"
        f"See [{entry}/README.md]({entry}/README.md) for dependencies, build, and acceptance.\n"
        "Upstream revision and source provenance are in SOURCE-ORIGIN.json.\n", encoding="utf-8")
    call("git", "init", "--initial-branch=main", str(directory))
    call("git", "add", "--", *sorted(files), "SOURCE-ORIGIN.json", "README.md", cwd=directory)
    call("git", "-c", "user.name=PanAI Snapshot Builder", "-c", "user.email=snapshot@panai.invalid",
         "commit", "-m", f"Snapshot civil building sources from {origin[:12]}", cwd=directory)
    head = read("git", "rev-parse", "HEAD", cwd=directory).decode().strip()
    call("git", "-c", "user.name=PanAI Snapshot Builder", "-c", "user.email=snapshot@panai.invalid",
         "tag", "-a", "v0.8.7", "-m", f"{project} v0.8.7", cwd=directory)
    bundle = args.output_dir / f"{project}-0.8.7.git.bundle"
    call("git", "bundle", "create", str(bundle), "refs/heads/main", "refs/tags/v0.8.7", cwd=directory)
    call("git", "bundle", "verify", str(bundle), cwd=directory)
    clone = args.output_dir / "clones" / project
    call("git", "clone", "--branch", "main", "--single-branch", str(bundle), str(clone))
    if read("git", "rev-parse", "HEAD", cwd=clone).decode().strip() != head:
        raise AssertionError("Cloned snapshot revision did not match")
    if read("git", "rev-parse", "v0.8.7^{commit}", cwd=clone).decode().strip() != head:
        raise AssertionError("Cloned release tag does not match the snapshot")
    if read("git", "status", "--porcelain", cwd=clone):
        raise AssertionError("Snapshot clone is not clean")
    for name, payload in files.items():
        if (clone / name).read_bytes() != payload:
            raise AssertionError(f"Restored source differs: {name}")
    return clone, {
        "project": project,
        "snapshot_commit": head,
        "tag": "v0.8.7",
        "source_upstream_commit": origin,
        "verified_upstream_source_files": len(files),
        "source_archive_sha256": archive_hash,
        "bundle": bundle.name,
        "bundle_sha256": sha256(bundle.read_bytes()),
        "clone_verified": True,
    }


def verify_clones(args, sdk, app):
    sdk_build = args.output_dir / "sdk-build"
    sdk_install = args.output_dir / "sdk-install"
    call("cmake", "-S", str(sdk / "native/building-sdk"), "-B", str(sdk_build),
         "-DCMAKE_BUILD_TYPE=Release", f"-DCMAKE_PREFIX_PATH={args.ifc_deps}")
    call("cmake", "--build", str(sdk_build), "--parallel", "4")
    call("ctest", "--test-dir", str(sdk_build), "--output-on-failure")
    call("cmake", "--install", str(sdk_build), "--prefix", str(sdk_install), "--component", "EngineSDK")
    consumer = args.output_dir / "sdk-consumer"
    call("cmake", "-S", str(sdk / "native/building-sdk/tests/consumer"), "-B", str(consumer),
         f"-DCMAKE_PREFIX_PATH={sdk_install};{args.ifc_deps}",
         f"-DIFC_FIXTURE={sdk / 'formats/fixtures/baseplate.ifc'}")
    call("cmake", "--build", str(consumer), "--parallel", "4")
    call("ctest", "--test-dir", str(consumer), "--output-on-failure")
    app_build = args.output_dir / "app-build"
    app_install = args.output_dir / "app-install"
    call("cmake", "-S", str(app / "platform/building-civil"), "-B", str(app_build),
         f"-DPython3_EXECUTABLE={sys.executable}")
    call("ctest", "--test-dir", str(app_build), "--output-on-failure")
    call("cmake", "--install", str(app_build), "--prefix", str(app_install))
    examples = app_install / "share/panai/examples"
    platform = app / "platform"
    call(sys.executable, "-I", "-S", "-B", str(platform / "building-model-tools/tests/check.py"),
         str(app_install / "bin"), str(examples))
    call(sys.executable, "-I", "-S", "-B", str(platform / "building-hvac/tests/check.py"),
         str(app_install / "bin/physical_ai_building_heat_pump.py"), str(examples / "building-heat-pump-example.json"),
         str(platform / "building-hvac/tests/legacy-reference.json"))
    call(sys.executable, "-I", "-B", str(platform / "building-energy/tests/check.py"),
         str(app_install / "bin/physical_ai_building_thermal.py"), str(examples),
         str(platform / "building-energy/tests/legacy-reference.json"))
    if args.energyplus:
        return json.loads(read(
            sys.executable, "-I", "-B", str(platform / "building-energy/tests/check-native-energyplus.py"),
            str(app_install / "bin/physical_ai_building_thermal.py"), str(examples),
            str(args.energyplus), "--weather", str(args.weather), timeout=240))
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--ifc-deps", required=True)
    parser.add_argument("--energyplus", type=Path)
    parser.add_argument("--weather", type=Path)
    parser.add_argument("--platform-source-dir", type=Path,
                        default=REPO.parent / "PanAI-Physical-World-Platform")
    args = parser.parse_args()
    if not args.release_dir.is_absolute() or not args.output_dir.is_absolute() or args.output_dir.exists():
        parser.error("Use absolute paths and a new output directory")
    if bool(args.energyplus) != bool(args.weather):
        parser.error("Supply both the existing EnergyPlus executable and the annual weather fixture")
    if args.energyplus:
        args.energyplus = args.energyplus.resolve(strict=True)
        args.weather = args.weather.resolve(strict=True)
    if read("git", "status", "--porcelain", cwd=REPO):
        raise RuntimeError("Commit the upstream source snapshot before creating project bundles")
    origin = read("git", "rev-parse", "HEAD", cwd=REPO).decode().strip()
    platform_repo = args.platform_source_dir.resolve(strict=True)
    if read("git", "status", "--porcelain", cwd=platform_repo):
        raise RuntimeError("Commit the Platform source snapshot before creating project bundles")
    platform_origin = read("git", "rev-parse", "HEAD", cwd=platform_repo).decode().strip()
    manifest = {}
    for line in (args.release_dir / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
        digest, name = line.split(maxsplit=1)
        manifest[name.strip()] = digest
    args.output_dir.mkdir()
    (args.output_dir / "clones").mkdir()
    clones = []
    records = []
    for project, entry, prefixes, fixtures in PROJECTS:
        name = f"{project}-0.8.7-source.tar.gz"
        source_repo = REPO if project == "PanAI-BuildingSDK" else platform_repo
        source_origin = origin if source_repo == REPO else platform_origin
        clone, record = create_project(project, entry, prefixes, fixtures, args,
                                       manifest[name], source_repo, source_origin)
        clones.append(clone)
        records.append(record)
    native = verify_clones(args, *clones)
    report = {
        "upstream_commit": origin,
        "platform_upstream_commit": platform_origin,
        "projects": records,
        "independent_clone_build_and_installed_consumer": "passed",
        "external_energyplus_execution": native if native else "not_run",
        "second_machine": "excluded_from_acceptance",
        "new_remote_repository_created": False,
    }
    (args.output_dir / "PROJECT-SNAPSHOTS.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    sums = "".join(f"{r['bundle_sha256']}  {r['bundle']}\n" for r in records)
    (args.output_dir / "SHA256SUMS").write_text(sums, encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
