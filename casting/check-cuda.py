"""Compare CPU and CUDA through casting-study on both gate revisions, cell by cell."""
import argparse
import csv
import hashlib
import json
import math
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from casting_artifacts import cuda_devices, validate_cuda_partitions
from foam_state import scalars


def command(engine, folder, *args, expected=0, timeout=1800):
    proc = subprocess.run([engine, *map(str, args)], cwd=folder, capture_output=True, text=True, timeout=timeout)
    if proc.returncode != expected:
        raise RuntimeError(f"{args[0]} exited {proc.returncode}: {proc.stderr[-1600:]}")


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def field(path):
    return [float(x) for x in path.read_text().split("\n\n", 1)[1].split()]


def difference(lhs, rhs, limit, name):
    if len(lhs) != len(rhs) or not lhs or not all(map(math.isfinite, lhs)) or not all(map(math.isfinite, rhs)):
        raise ValueError(f"Invalid {name} field")
    error = max(abs(a-b) for a, b in zip(lhs, rhs, strict=True))
    if error > limit:
        raise ValueError(f"{name}: maximum error {error} exceeds {limit}")
    return error


def qualify(work, args, revision, duration):
    base = json.loads((Path(__file__).resolve().parent / "design-study.json").read_bytes())
    base["workOrder"].update(revision=revision, lot="test-001" if revision == "A" else "test-002")
    base["processDesign"]["targetFillS"] = .2 if revision == "A" else .25
    base["fill"].update(durationS=duration, foamBin=str(args.foam))
    base["cooling"].update(niyama={"evaluationK": 315, "threshold": 1}, porosityCurve="test-curve.csv")

    def solve(backend):
        plan = {**base, "cudaDevices": args.devices} if backend == "cuda" else base
        directory = work / f"{revision}-{backend}"
        specification = directory.with_suffix(".json")
        specification.write_text(json.dumps(plan))
        command(args.engine, work, "casting-study", specification, directory)
        receipt = json.loads((directory/"study.json").read_bytes())
        for name, digest in receipt["sha256"].items():
            if sha(directory/name) != digest:
                raise ValueError(f"Hash mismatch for {revision}/{backend}/{name}")
        return directory, receipt

    with ThreadPoolExecutor(max_workers=2) as workers:
        cpu_job = workers.submit(solve, "cpu")
        cuda_job = workers.submit(solve, "cuda")
        cpu_dir, cpu = cpu_job.result()
        gpu_dir, gpu = cuda_job.result()
    fill, cool = gpu["filling"], gpu["cooling"]
    if (gpu["cudaDevices"] != args.devices or fill["backend"] != "cuda-hybrid" or cool["backend"] != "cuda"
            or cpu["filling"]["backend"] != "cpu" or cpu["cooling"]["backend"] != "cpu"):
        raise ValueError("Unexpected backend")
    if gpu["sha256"]["metal.msh"] != cpu["sha256"]["metal.msh"]:
        raise ValueError("Cannot compare fields on different meshes")
    cells = fill["state"]["cells"]
    linear = fill["linearSolve"]
    temp = field(gpu_dir/"cooling/temperature.gf")
    if (sum(c["rows"] for c in linear["devices"]) != cells or linear["fields"]["p_rgh"]["matrixProducts"] <= 0
            or linear["fields"]["T"]["symmetricSweeps"] <= 0 or sum(c["rows"] for c in cool["gpuPartitions"]) != len(temp)):
        raise ValueError("Incomplete partition or missing pressure/temperature calculation")
    for cards, counter in ((linear["devices"], "matrixProducts"), (cool["gpuPartitions"], "enthalpySteps")):
        if ([c["device"] for c in cards] != args.devices or len({c["pciBus"] for c in cards}) != len(cards)
                or any(c["rows"] <= 0 or c[counter] <= 0 or c["kernelMs"] <= 0 for c in cards)
                or (len(cards) > 1 and any(c["haloValues"] <= 0 for c in cards))):
            raise ValueError("Missing physical GPU work or shared boundary values")
    validate_cuda_partitions(cool["gpuPartitions"], args.devices, cool["degreesOfFreedom"], "enthalpySteps", steps=cool["steps"])
    for changed in ({"firstRow": 1}, {"enthalpySteps": 0}, {"kernelMs": 0}, {"pciBus": ""}):
        invalid = [dict(item) for item in cool["gpuPartitions"]]
        invalid[0].update(changed)
        try:
            validate_cuda_partitions(invalid, args.devices, len(temp), "enthalpySteps", steps=cool["steps"])
        except ValueError:
            continue
        raise AssertionError(f"Invalid receipt accepted: {changed}")
    if any(c["enthalpySteps"] != cool["steps"] for c in cool["gpuPartitions"]):
        raise ValueError("Wrong number of enthalpy steps")
    errors = {}
    end = f"{duration:.12g}"
    for name, tol in (("alpha.metal", 1e-4), ("T.metal", 2e-3), ("p", 5.), ("alpha.metal.solid", 1e-4)):
        errors[name] = difference(scalars(gpu_dir/"fill"/end/name, cells), scalars(cpu_dir/"fill"/end/name, cells), tol, name)
    # Evolve the exact GPU-produced fill state independently on the CPU as well.
    replay = work / f"{revision}-thermal-replay"
    command(args.engine, work, "casting-thermal", gpu_dir/"metal.msh", replay, 3,
            base["fill"]["phaseChange"]["initialK"], base["cooling"]["ambientK"],
            base["cooling"]["heatTransfer"], base["cooling"]["durationS"], base["cooling"]["maxStepS"],
            gpu_dir/"inputs/material.txt", "--fill-state", gpu_dir/"fill/cell-state.tsv")
    shared_state_errors = {}
    for name, tol in (("temperature.gf", 2e-4), ("liquid-fraction.gf", 1e-6), ("first-solidification-s.gf", 2e-3)):
        actual = temp if name == "temperature.gf" else field(gpu_dir/"cooling"/name)
        errors[name] = difference(actual, field(cpu_dir/"cooling"/name), tol, name)
        shared_state_errors[name] = difference(actual, field(replay/name), tol, name)
    initial = fill["state"]["enthalpyJ"]
    if not math.isclose(initial, cool["initialEnthalpyJ"], rel_tol=2e-7):
        raise ValueError("OpenFOAM and MFEM disagree at transfer")
    with (gpu_dir/"cooling/cooling.csv").open() as stream:
        final = None
        for final in csv.DictReader(stream):
            pass
    if final is None:
        raise ValueError("Empty cooling history")
    residual = float(final["energy_J"]) + float(final["heat_lost_J"]) - initial
    if not math.isfinite(residual) or abs(residual) > 2e-7 * max(1., abs(initial)):
        raise ValueError(f"Coupled heat balance failed: {residual} J")
    if duration >= 1.3 and (fill["filledFraction"] < .9 or cool["liquidFraction"] > 1e-8):
        raise ValueError("Long work order did not meet the fill and solidification targets")
    return {"order": gpu["workOrder"], "fillDurationS": duration, "fillFraction": fill["filledFraction"],
            "finalLiquidFraction": cool["liquidFraction"], "fieldMaxAbsError": errors, "energyResidualJ": residual,
            "linear": linear, "thermal": cool["gpuPartitions"], "studySha256": sha(gpu_dir/"study.json"),
            "sharedStateCpuMaxAbsError": shared_state_errors, "fillStateSha256": sha(gpu_dir/"fill/cell-state.tsv")}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", type=lambda p: Path(p).resolve(strict=True))
    parser.add_argument("foam", type=lambda p: Path(p).resolve(strict=True))
    parser.add_argument("devices", type=cuda_devices)
    parser.add_argument("--long", action="store_true", help="run the full 1.3-second filling work orders")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(dir=".") as temp:
        workspace = Path(temp).resolve()
        command(args.engine, workspace, "cad", "box", 20, 10, 8, "coupon.step")
        (workspace/"test-curve.csv").write_text("niyama_sqrt_Ks_per_m,porosity_fraction\n0,0.01\n1e12,0.01\n")
        results = [qualify(workspace, args, revision, 1.3 if args.long else .16) for revision in ("A", "B")]
        for devices in ([], [-1], [args.devices[0], args.devices[0]], [True]):
            invalid = workspace/"bad.json"
            invalid.write_text(json.dumps({"cudaDevices": devices}))
            command(args.engine, workspace, "casting-study", invalid, workspace/"invalid", expected=65, timeout=15)
            if (workspace/"invalid").exists():
                raise ValueError("Rejected device list created a result")
        print(json.dumps({"devices": args.devices, "lots": results}, allow_nan=False))


if __name__ == "__main__":
    main()
