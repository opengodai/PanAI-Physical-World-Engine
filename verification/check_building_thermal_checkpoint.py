"""Civil building thermal acceptance: full/split day, steady reference, restart guards."""
import argparse
import copy
import json
import math
import os
import resource
import runpy
import tempfile
import time
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("module_dir", type=Path)
    parser.add_argument("--evidence", type=Path)
    args = parser.parse_args()
    module_dir = args.module_dir.resolve()
    evidence = args.evidence.resolve() if args.evidence else None
    worker = runpy.run_path(str(module_dir / "physical_ai_thermal_network.py"))
    run = worker["run_job"]
    ids = [f"room-{i:03d}" for i in range(128)]
    job = {
        "schemaVersion": 1, "networkId": "civil-building-heating",
        "physicalState": {"schemaVersion": 1, "clock": {
            "originUtc": "2026-01-01T00:00:00Z", "elapsedSeconds": 0},
            "materials": [], "geometry": [],
            "objects": [{"id": name, "state": [
                {"quantity": "temperature", "unit": "K", "value": 305.}
            ]} for name in ids]},
        "stepSeconds": 900,
        "nodes": [{"id": name, "capacityJPerK": 50000., "ambientK": 290.,
                   "ambientWPerK": 10.} for name in ids],
        "edges": [{"sourceId": a, "targetId": b, "conductanceWPerK": 20.}
                  for a, b in zip(ids, ids[1:])],
        # Uniform temperatures give a closed-form implicit transient reference.
        "forcingW": [{name: 100. for name in ids} for _ in range(96)],
    }
    cwd = Path.cwd()
    rejected = 0
    try:
        with tempfile.TemporaryDirectory(dir=module_dir) as folder:
            os.chdir(folder)
            request = Path("request.json")
            def execute(value):
                request.write_text(json.dumps(value, allow_nan=False))
                return run("thermal-network", "cpu", request)
            start = time.perf_counter()
            full = execute(job)
            elapsed = time.perf_counter() - start
            first = copy.deepcopy(job)
            first["forcingW"] = first["forcingW"][:48]
            a = execute(first)
            second = copy.deepcopy(job)
            second["physicalState"] = a["physicalState"]
            second["resumeCheckpoint"] = a["checkpoint"]
            second["forcingW"] = second["forcingW"][48:]
            b = execute(second)
            assert a["windows"] + b["windows"] == full["windows"]
            assert b["physicalState"] == full["physicalState"]
            assert b["checkpoint"] == full["checkpoint"]
            temperatures = [field["value"] for obj in full["physicalState"]["objects"]
                            for field in obj["state"] if field["quantity"] == "temperature"]
            reference = 300. + 5. * (1. / (1. + 900. * 10. / 50000.)) ** 96
            error = max(abs(t-reference) for t in temperatures)
            residual = max(abs(w["energyResidualJ"]) for w in full["windows"])
            assert error < 1e-9 and residual < 1e-5
            for mutate in (
                lambda v: v["nodes"][0].update(ambientWPerK=11.),
                lambda v: v["physicalState"]["clock"].update(elapsedSeconds=1),
                lambda v: v["resumeCheckpoint"].update(solverSha256="0"*64),
            ):
                bad = copy.deepcopy(second)
                mutate(bad)
                try:
                    execute(bad)
                except ValueError:
                    rejected += 1
                else:
                    raise AssertionError("Incompatible checkpoint was accepted")
            assert rejected == 3
    finally:
        os.chdir(cwd)
    result = {"scope":"uniform civil building heat network; analytic implicit transient reference",
              "nodes":128, "windows":96, "simulatedHours":24,
              "elapsedSeconds":elapsed,
              "processPeakRSSKiB":resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
              "maximumTemperatureErrorK":error,"maximumEnergyResidualJ":residual,
              "splitContinuationExact":True,"checkpointRejections":rejected}
    if evidence:
        evidence.write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
