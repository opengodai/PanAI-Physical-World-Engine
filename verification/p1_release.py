"""Reopen a published PanAI archive and benchmark isolated Newton rollouts."""

import argparse
import hashlib
import json
import re
import statistics
import subprocess
import tarfile
import time
from pathlib import Path


def verified_packages(bundle):
    files = {}
    for line in (bundle / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split("  ", 1)
        if (
            Path(name).name != name
            or not re.fullmatch(r"[0-9a-f]{64}", digest)
            or name in files
        ):
            raise ValueError("Invalid release checksum entry")
        file = bundle / name
        with file.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                raise ValueError(f"Release digest mismatch: {name}")
        files[name] = file
    return files


def run(argv, directory, environment, deadline=60):
    began = time.perf_counter()
    result = subprocess.run(
        argv,
        cwd=directory,
        env=environment,
        capture_output=True,
        text=True,
        timeout=deadline,
        check=False,
    )
    return result, time.perf_counter() - began


def payload(worlds):
    return {
        "schemaVersion": 1,
        "worlds": worlds,
        "episodes": 2,
        "seed": 47,
        "sampleEverySteps": 20,
        "scene": {
            "schemaVersion": 1,
            "steps": 80,
            "dtSeconds": 0.01,
            "gravityMps2": 0,
            "ground": False,
            "bodies": [
                {
                    "id": name,
                    "shape": "box",
                    "sizeM": [0.2, 0.2, 0.2],
                    "positionM": [x, 0, 1],
                }
                for name, x in (("driver", -0.4), ("target", 0.0))
            ],
        },
        "actionsByWorld": [
            {"world": w, "step": 0, "body": "driver", "setVelocityMps": [1, 0, 0]}
            for w in range(worlds)
            if w != 1
        ],
    }


def read_sample(directory, process, worlds, device):
    if process.returncode:
        raise RuntimeError(process.stderr[-1400:])
    receipt = directory / json.loads(process.stdout.splitlines()[-1])["artifact"]
    entry = json.loads(receipt.read_text())
    native = receipt.with_name("newton-batch.json")
    trace = receipt.with_name("newton-batch-trajectories.jsonl")
    for file in (native, trace):
        assert (
            hashlib.sha256(file.read_bytes()).hexdigest() == entry["sha256"][file.name]
        )
    result = json.loads(native.read_text())
    assert (
        result["worlds"] == worlds
        and result["device"] == device
        and result["environmentSteps"] == worlds * 160
    )
    rows = [json.loads(line) for line in trace.read_text().splitlines()]
    assert len(rows) == 10 and all(len(frame["worlds"]) == worlds for frame in rows)
    for frame in rows:
        assert [lane["world"] for lane in frame["worlds"]] == list(range(worlds))
        for body, x in (("driver", -0.4), ("target", 0.0)):
            assert abs(frame["worlds"][1]["bodies"][body]["positionM"][0] - x) < 1e-6
    for sample in (rows[4], rows[9]):
        assert sample["worlds"][0]["bodies"]["target"]["positionM"][0] > 0.05
    return (
        result["rolloutAndArchiveWallSeconds"],
        trace.stat().st_size,
        entry["sha256"][trace.name],
    )


def benchmark(engine, root, environment, device, worlds):
    elapsed, native, rss, digests, sizes = [], [], [], [], []
    setup = root / f"{device.replace(':', '-')}-{worlds}"
    setup.mkdir()
    args = [
        engine,
        "physical-ai",
        "newton-batch",
        "--device",
        device,
        "--newton-batch-json",
        json.dumps(payload(worlds)),
    ]
    for index in range(4):
        directory = setup / f"run-{index}"
        directory.mkdir()
        memory_file = directory / "rss-kib.txt"
        proc, seconds = run(
            ["/usr/bin/time", "-f", "%M", "-o", memory_file, *args],
            directory,
            environment,
            85,
        )
        inner, size, digest = read_sample(directory, proc, worlds, device)
        if index:
            elapsed.append(seconds)
            native.append(inner)
            rss.append(int(memory_file.read_text()))
            sizes.append(size)
            digests.append(digest)
    assert len(set(digests)) == 1
    return {
        "device": device,
        "worlds": worlds,
        "samples": len(elapsed),
        "workflowMedianSeconds": statistics.median(elapsed),
        "workflowTailMaxSeconds": max(elapsed),
        "rolloutArchiveMedianSeconds": statistics.median(native),
        "rolloutArchiveEnvironmentStepsPerSecond": worlds
        * 160
        / statistics.median(native),
        "maximumHostRssKiB": max(rss),
        "trajectoryBytes": max(sizes),
        "repeatTrajectorySha256": digests[0],
    }


def verify(bundle, python, output, devices):
    packages = verified_packages(bundle)
    metadata = json.loads(packages["PLATFORM-MANIFEST.json"].read_text())
    (name,) = (
        entry for entry in metadata["artifactNames"] if "-platform-linux-" in entry
    )
    output.mkdir()
    install = output / "relocated-release"
    install.mkdir()
    with tarfile.open(packages[name]) as archive:
        archive.extractall(install, filter="data")
    engine = install / "bin/panai-physical-world-engine"
    work = output / "work"
    home = output / "blank-user"
    work.mkdir()
    home.mkdir()
    environment = {
        "PATH": "/usr/bin:/bin",
        "HOME": str(home),
        "LANG": "C.UTF-8",
        "PYTHONDONTWRITEBYTECODE": "1",
        "XDG_CACHE_HOME": str(output / "cache"),
        "WARP_CACHE_PATH": str(output / "warp"),
        "OMP_NUM_THREADS": "1",
        "PANAI_NEWTON_BATCH_PYTHON": str(python),
    }
    inventory, _ = run([engine, "commands"], work, environment, 10)
    assert inventory.returncode == 0
    programs = json.loads(inventory.stdout)
    assert "physical-ai" in programs and "serve" in programs
    host_probe, _ = run(
        [engine, "cad", "box", "20", "10", "8", "host-dependency-probe.step"],
        work,
        environment,
        10,
    )
    results = []
    for device in devices:
        for worlds in (8, 64, 256):
            results.append(benchmark(engine, work, environment, device, worlds))
    report = {
        "sourceCommit": metadata["sourceCommit"],
        "verifiedReleaseFiles": len(packages),
        "commandCount": len(programs),
        "isolatedUserHome": True,
        "inheritedLoaderPaths": False,
        "hostDependencyProbe": {
            "capability": "CAD",
            "exitCode": host_probe.returncode,
            "diagnostic": host_probe.stderr.strip()[-450:],
        },
        "benchmark": results,
    }
    (output / "acceptance.json").write_text(
        json.dumps(report, indent=2, allow_nan=False) + "\n"
    )
    print(json.dumps(report))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release", type=Path)
    parser.add_argument("newton_python", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--device", choices=("cpu", "cuda:0"), action="append")
    args = parser.parse_args()
    verify(
        args.release.resolve(strict=True),
        args.newton_python.absolute(),
        args.output.absolute(),
        args.device or ["cpu", "cuda:0"],
    )
