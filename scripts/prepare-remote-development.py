#!/usr/bin/env python3
"""Acquire pinned recovery assets from publishers, without a source-machine cache.

Private GitHub artifacts use the recipient's gh login. Ubuntu ESM archives use
the recipient's authorized APT client. This command only provisions files.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
from urllib.parse import urlparse

REPO = Path(__file__).resolve().parents[1]
def read(name):
    return json.loads((REPO / "development" / name).read_text())

REMOTE = read("remote-recovery-lock.json")
LOCK = read("artifact-lock.json")
NATIVE = read("native-lock.json")
TOOLS = read("toolchain-lock.json")
RUNTIMES = read("runtime-lock.json")
OVERRIDES = read("runtime-artifact-overrides.json")
HOSTS = {"files.pythonhosted.org", "conda.anaconda.org", "repo.anaconda.com",
         "conda.software.inl.gov", "download-r2.pytorch.org", "download.pytorch.org",
         "github.com", "gmsh.info"}

def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()

def filename(name):
    if Path(name).name != name or name in ("", ".", ".."):
        raise ValueError("Invalid locked filename")
    return name

def verify(path, expected):
    return path.is_file() and not path.is_symlink() and sha(path) == expected

def copy_exact(source, destination, expected):
    if not verify(source, expected):
        raise ValueError(f"Source checksum mismatch: {source.name}")
    if any(parent.is_symlink() for parent in destination.parents):
        raise ValueError("Destination has a symlinked parent")
    if destination.exists():
        if not verify(destination, expected):
            raise ValueError(f"Conflicting artifact: {destination.name}")
        return
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        destination.hardlink_to(source)
    except OSError:
        shutil.copy2(source, destination)

class Assembly:
    def __init__(self, root, cache, apt_sudo, jobs):
        self.root, self.cache, self.apt_sudo, self.jobs = root, cache, apt_sudo, jobs
        self.downloads = root / ".downloads"
        self.downloads.mkdir(parents=True, exist_ok=True)
        self.reused = {}
        self.failures = []

    def acquire(self, target, expected, *, url=None, release=None):
        filename(target.name)
        if target.exists():
            if not verify(target, expected):
                raise ValueError(f"Conflicting artifact: {target.name}")
            return
        candidate = self.reused.get(expected)
        if candidate is not None:
            copy_exact(candidate, target, expected)
            return
        if self.cache:
            candidate = self.cache / target.relative_to(self.root)
            if verify(candidate, expected):
                copy_exact(candidate, target, expected)
                return
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=self.downloads) as tmp:
            stage = Path(tmp) / target.name
            if release:
                subprocess.run(["gh", "release", "download", release, "-R", REMOTE["repository"],
                                "-p", target.name, "--dir", tmp], check=True, timeout=900)
            else:
                parsed = urlparse(url or "")
                if parsed.scheme != "https" or parsed.hostname not in HOSTS or parsed.username or parsed.password:
                    raise ValueError(f"Unapproved publisher origin: {target.name}")
                subprocess.run(["curl", "--fail", "--location", "--silent", "--show-error",
                                "--proto", "=https", "--proto-redir", "=https",
                                "--connect-timeout", "30", "--max-time", "900",
                                "--output", str(stage), url], check=True, timeout=920)
            if not verify(stage, expected):
                raise ValueError(f"Publisher checksum mismatch: {target.name}")
            stage.rename(target)

    def release_archive(self, spec):
        archive = self.downloads / "release" / filename(spec["file"])
        self.acquire(archive, spec["sha256"], release=REMOTE["release"])
        with tarfile.open(archive, "r:gz") as stream:
            for member in stream.getmembers():
                path = Path(member.name)
                if path.is_absolute() or ".." in path.parts or (not member.isfile() and not member.isdir()):
                    raise ValueError("Unexpected release archive member")
                if member.isdir():
                    (self.root / path).mkdir(parents=True, exist_ok=True)
                    continue
                with tempfile.TemporaryDirectory(dir=self.downloads) as tmp:
                    stage = Path(tmp) / "member"
                    with stream.extractfile(member) as src, stage.open("wb") as dst:
                        shutil.copyfileobj(src, dst)
                    copy_exact(stage, self.root / path, sha(stage))

    def debs(self, folder, records):
        folder.mkdir(parents=True, exist_ok=True)
        missing = []
        for record in records:
            target = folder / filename(record["file"])
            if not target.exists() and self.cache:
                candidate = self.cache / target.relative_to(self.root)
                if candidate.is_file():
                    copy_exact(candidate, target, record["sha256"])
            if target.exists():
                if not verify(target, record["sha256"]):
                    raise ValueError(f"Deb checksum mismatch: {target.name}")
            else:
                missing.append(record)
        for i in range(0, len(missing), 20):
            batch = missing[i:i+20]
            cmd = (["sudo"] if self.apt_sudo else []) + ["apt-get", "download"]
            cmd += [r.get("package", r.get("Package")) + "=" + r.get("version", r.get("Version")) for r in batch]
            subprocess.run(cmd, cwd=folder, check=True, timeout=600)
        for record in records:
            if not verify(folder / record["file"], record["sha256"]):
                raise ValueError(f"Missing exact Deb: {record['file']}")

    def phase(self, label, operation):
        try:
            operation()
        except Exception as error:
            self.failures.append({"phase": label, "error": str(error)[:300]})
            print("BLOCKED", label, str(error)[:300], flush=True)
        else:
            print("READY", label, flush=True)

    def profile(self, name):
        manifest = LOCK["locallyAcquiredRuntimes"][name]
        dest = self.root / "wheelhouses" / name
        dest.mkdir(parents=True, exist_ok=True)
        def fetch(item):
            name, expected = item
            target = dest / filename(name)
            origin = manifest["origins"][name]
            if origin.get("sourceArchive"):
                spec = OVERRIDES["sourceBuiltWheels"]["antlr4-python3-runtime==4.9.3"]
                source = self.root / "source-built-wheels" / spec["file"]
                if not source.exists() and self.cache:
                    source = self.cache / "source-built-wheels" / spec["file"]
                copy_exact(source, target, expected)
            else:
                self.acquire(target, expected, url=origin["source"])
        with ThreadPoolExecutor(max_workers=self.jobs) as pool:
            list(pool.map(fetch, manifest["files"].items()))
        for name, expected in manifest["files"].items():
            self.reused[expected] = dest / name
        if manifest.get("correspondingSource"):
            spec = manifest["correspondingSource"]
            self.acquire(self.root / "corresponding-source" / filename(spec["file"]), spec["sha256"], url=spec["source"])
        actual = {p.name for p in dest.iterdir() if p.is_file() and p.name.endswith((".whl", ".conda", ".tar.bz2"))}
        if actual != set(manifest["files"]):
            raise ValueError("Unexpected wheelhouse files")
        (dest / "ARTIFACTS.json").write_text(json.dumps(manifest, indent=2) + "\n")

    def image(self):
        spec = TOOLS["baseImage"]
        image = self.root / "ubuntu-26.04-image.tar"
        result = subprocess.run(["docker", "image", "inspect", spec["id"], "--format", "{{.Id}}"],
                                capture_output=True, text=True)
        if result.returncode:
            subprocess.run(["docker", "pull", spec["repoDigests"][0]], check=True, timeout=600)
        actual = subprocess.check_output(["docker", "image", "inspect", spec["id"], "--format", "{{.Id}}"], text=True).strip()
        if actual != spec["id"]:
            raise ValueError("Base image ID mismatch")
        # Do not rely on a mutable local tag.
        if not image.exists():
            subprocess.run(["docker", "save", "-o", str(image), spec["id"]], check=True, timeout=300)
        with tarfile.open(image, "r:") as stream:
            manifest = json.load(stream.extractfile("manifest.json"))
            if len(manifest) != 1:
                raise ValueError("Unexpected image archive manifest")
            # Modern Docker uses the OCI index digest as image ID, not the
            # config blob digest. Verify both the pinned index and saved blobs.
            index = json.load(stream.extractfile("index.json"))
            if spec["id"] not in {x["digest"] for x in index["manifests"]}:
                raise ValueError("Offline image archive ID mismatch")
            paths = ["blobs/sha256/" + spec["id"].split(":", 1)[1],
                     manifest[0]["Config"], *manifest[0]["Layers"]]
            for path in paths:
                if not path.startswith("blobs/sha256/") or len(Path(path).name) != 64:
                    raise ValueError("Unexpected image blob path")
                with stream.extractfile(path) as source:
                    if hashlib.file_digest(source, "sha256").hexdigest() != Path(path).name:
                        raise ValueError("Offline image archive blob checksum mismatch")

    def source_bundle(self):
        if subprocess.check_output(["git", "rev-parse", "--is-shallow-repository"], cwd=REPO, text=True).strip() != "false":
            raise ValueError("Use a full clone for the offline source bundle")
        if subprocess.check_output(["git", "status", "--porcelain", "--untracked-files=no"], cwd=REPO, text=True).strip():
            raise ValueError("Commit tracked changes before creating the source bundle")
        commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=REPO, text=True).strip()
        main = subprocess.check_output(["git", "rev-parse", "refs/heads/main"], cwd=REPO, text=True).strip()
        if main != commit:
            raise ValueError("Check out main at the desired recovery commit")
        target = self.root / "source" / f"PanAI-Physical-World-Engine-{commit[:12]}.git.bundle"
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            subprocess.run(["git", "bundle", "create", str(target), "refs/heads/main", "--tags"], cwd=REPO, check=True, timeout=300)
        subprocess.run(["git", "bundle", "verify", str(target)], cwd=REPO, check=True, timeout=60,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        refs = subprocess.check_output(["git", "bundle", "list-heads", str(target)], cwd=REPO, text=True)
        if f"{commit} refs/heads/main" not in refs.splitlines():
            raise ValueError("Source bundle main commit mismatch")
        return target

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--cache", type=Path, help="Optional existing local asset cache, not required")
    parser.add_argument("--apt-sudo", action="store_true", help="Use authorized sudo APT download, never install")
    parser.add_argument("--jobs", type=int, default=6)
    parser.add_argument("--profiles", nargs="+", choices=sorted(LOCK["locallyAcquiredRuntimes"]),
                        help="Limit acquisition to selected profiles for a small test")
    parser.add_argument("--no-image", action="store_true")
    args = parser.parse_args()
    if not 1 <= args.jobs <= 16:
        raise ValueError("jobs must be 1–16")
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=True)
    if args.cache and args.cache.resolve() == root:
        raise ValueError("Cache and output must differ")
    assembly = Assembly(root, args.cache.resolve() if args.cache else None, args.apt_sudo, args.jobs)
    full = args.profiles is None
    if full:
        for spec in REMOTE["releaseArchives"]:
            assembly.phase(spec["file"], lambda s=spec: assembly.release_archive(s))
        for spec in (NATIVE["publishedDependencyArchive"], NATIVE["publishedRuntimeArchive"], TOOLS["nodePreviouslyPublished"]):
            assembly.phase(spec["file"], lambda s=spec: assembly.acquire(root/"published"/filename(s["file"]), s["sha256"], release=s["release"]))
        for component, record in NATIVE["components"].items():
            if "originalArchive" in record:
                spec = record["originalArchive"]
                assembly.phase(component, lambda s=spec: assembly.acquire(root/"original-components"/filename(s["file"]), s["sha256"], url=s["url"]))
        for name, spec in OVERRIDES.get("vendorRuntimeArchives", {}).items():
            assembly.phase(name+" original archive", lambda s=spec: assembly.acquire(root/"vendor-runtime-archives"/filename(s["file"]), s["sha256"], url=s["url"]))
        assembly.phase("toolchain Debs", lambda: assembly.debs(root/"toolchain-debs", TOOLS["ubuntuToolchainDebs"]["packages"]))
        def gdal():
            assembly.debs(root/"system-gdal-debs", RUNTIMES["profiles"]["system-gdal"]["hostDependencyArtifacts"])
            manifest = LOCK["localRuntimeRecoverySupplement"]["systemGdalComplete"]
            (root/"system-gdal-debs/ARTIFACTS.json").write_text(json.dumps(manifest, indent=2)+"\n")
        assembly.phase("System GDAL original Debs", gdal)
        if not args.no_image:
            assembly.phase("locked Ubuntu image", assembly.image)
    else:
        selected = [LOCK["locallyAcquiredRuntimes"][n] for n in args.profiles]
        if any(o.get("sourceArchive") for m in selected for o in m["origins"].values()):
            spec = next(s for s in REMOTE["releaseArchives"] if "source-built-wheels" in s["file"])
            assembly.phase(spec["file"], lambda: assembly.release_archive(spec))
        for name in args.profiles:
            spec = OVERRIDES.get("vendorRuntimeArchives", {}).get(name)
            if spec:
                assembly.phase(name+" original archive", lambda s=spec: assembly.acquire(root/"vendor-runtime-archives"/filename(s["file"]), s["sha256"], url=s["url"]))
    completed = []
    for name in args.profiles or sorted(LOCK["locallyAcquiredRuntimes"]):
        def restore(n=name):
            assembly.profile(n)
            completed.append(n)
        assembly.phase("runtime "+name, restore)
    if full:
        shutil.copy2(REPO/"development/bindings.example.json", root/"bindings.example.json")
        shutil.copy2(REPO/"development/RECOVERY.md", root/"RECOVERY.md")
        assembly.phase("complete source history", assembly.source_bundle)
    report = {"schema": 1, "fullAcquisitionRequested": full, "verifiedProfiles": completed,
              "hostProfileArtifactsAvailable": (root/"system-gdal-debs/ARTIFACTS.json").is_file(),
              "ubuntuImageIncluded": (root/"ubuntu-26.04-image.tar").is_file(),
              "externalVendorComponents": REMOTE["externalVendorComponents"],
              "externalBackends": REMOTE["externalBackends"], "failures": assembly.failures}
    (root/"REMOTE-ASSEMBLY-STATUS.json").write_text(json.dumps(report, indent=2)+"\n")
    if full and not assembly.failures:
        paths = sorted(p for p in root.rglob("*") if p.is_file() and ".downloads" not in p.relative_to(root).parts and p.name != "SHA256SUMS")
        with (root/"SHA256SUMS").open("w") as stream:
            for path in paths:
                stream.write(f"{sha(path)}  {path.relative_to(root).as_posix()}\n")
    print(json.dumps(report, indent=2))
    if assembly.failures:
        raise SystemExit(1)

if __name__ == "__main__":
    main()
