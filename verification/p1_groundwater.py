"""Measure provisional FNO prediction, independent MODFLOW error and timing."""

import argparse
import hashlib
import json
import os
import runpy
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import torch
from platform_paths import physical_ai

ROOT = Path(__file__).resolve().parents[1]
SOURCE = physical_ai("groundwater_fno.py")


def duration_stats(seconds):
    return {
        "count": len(seconds),
        "medianSeconds": statistics.median(seconds),
        "p95Seconds": float(np.quantile(seconds, 0.95)),
    }


def command(argv, cwd, env, timeout=35):
    begin = time.perf_counter()
    process = subprocess.run(
        argv,
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    elapsed = time.perf_counter() - begin
    if process.returncode:
        raise RuntimeError(f"{argv[0]} failed: {process.stderr[-1200:]}")
    return process.stdout, elapsed


def verify_reference_selection(engine, output, reference):
    worker_dir = output / "reference-selection"
    worker_dir.mkdir()
    for name in ("physical_ai_world.py", "physical_ai_field_admission.py"):
        shutil.copyfile(engine.parent / name, worker_dir / name)
    worker_path = worker_dir / SOURCE.name
    shutil.copyfile(SOURCE, worker_path)
    worker = runpy.run_path(str(worker_path))["run_job"]
    request = {
        "schemaVersion": 1,
        "modelId": "modflow-confined-demo",
        "domainId": reference["domainId"],
        "maximumRmseM": 0.025,
        "reference": reference,
    }
    previous = Path.cwd()
    try:
        for mode in ("surrogate", "reject", "native"):
            directory = worker_dir / mode
            directory.mkdir()
            os.chdir(directory)
            if mode == "reject":
                request["maximumRmseM"] = 1e-6
            if mode == "native":
                request["fallback"] = "native"
            job = Path("request.json")
            job.write_text(json.dumps(request) + "\n")
            try:
                worker(None, "cpu", job)
            except ValueError as error:
                if mode != "reject" or getattr(error, "reason", None) != "rmse-limit":
                    raise
                assert not Path("groundwater-head-selection.json").exists()
                continue
            selected = json.loads(Path("groundwater-head-selection.json").read_text())
            assert selected["source"] == mode
            if mode == "native":
                assert selected["reason"] == "rmse-limit"
                assert selected["rmseM"] > request["maximumRmseM"]
                assert selected["headM"] == reference["headM"]
    finally:
        os.chdir(previous)
    return {
        "surrogateAccepted": True,
        "overToleranceRejected": True,
        "nativeFieldRestored": True,
    }


def test(engine, registry_path, output):
    groundwater = runpy.run_path(str(SOURCE))
    make_case = runpy.run_path(str(ROOT / "scripts/train-groundwater-fno.py"))["case"]
    os.environ["PANAI_PHYSICSNEMO_GROUNDWATER_REGISTRY"] = str(registry_path)
    torch.set_num_threads(1)
    model_id = "modflow-confined-demo"
    registry, registration = groundwater["read_registration"](model_id)
    started = time.perf_counter()
    network, digest = groundwater["load_network"](registry, registration)
    load_seconds = time.perf_counter() - started
    output.mkdir()
    environment = {
        key: value for key, value in os.environ.items() if key != "PYTHONPATH"
    }
    scenarios, native_times, inputs = [], [], []
    selection_reference = None
    for seed in range(1005, 1017):
        case_directory = output / f"case-{seed}"
        case_directory.mkdir()
        stdout, wall = command(
            [
                engine,
                "physical-ai",
                "groundwater",
                "--groundwater-json",
                json.dumps(make_case(seed)),
            ],
            case_directory,
            environment,
        )
        receipt = case_directory / json.loads(stdout.splitlines()[-1])["artifact"]
        reference = receipt.with_name("groundwater-head-reference.json")
        payload = reference.read_bytes()
        assert (
            hashlib.sha256(payload).hexdigest()
            == json.loads(receipt.read_text())["sha256"][reference.name]
        )
        original = json.loads(payload)
        _, identity, _, normalized, west, east = groundwater["native_case"](original)
        prediction_input = {
            "schemaVersion": 1,
            "domainId": original["domainId"],
            "modelId": model_id,
            **{key: original[key] for key in ("grid", "fixedHeads", "conductivityMS")},
        }
        path = case_directory / "prediction-input.json"
        path.write_text(json.dumps(prediction_input) + "\n")
        observed = east + normalized * (west - east)
        native_times.append(wall)
        try:
            prediction_id, estimate = groundwater["predict_head"](
                network, registration, prediction_input
            )
        except groundwater["PredictionRejected"] as error:
            scenarios.append(
                {"seed": seed, "caseSha256": identity, "rejected": error.reason}
            )
            continue
        assert (
            prediction_id == identity and identity not in registration["trainingCases"]
        )
        assert np.all(estimate[:, 0] == west) and np.all(estimate[:, -1] == east)
        if selection_reference is None:
            selection_reference = original
        errors = estimate - observed
        linear = np.linspace(west, east, observed.shape[1])
        scenarios.append(
            {
                "seed": seed,
                "caseSha256": identity,
                "rmseM": float(np.sqrt(np.mean(errors**2))),
                "linearBaselineRmseM": float(
                    np.sqrt(np.mean((linear - observed) ** 2))
                ),
                "maximumAbsoluteErrorM": float(np.max(np.abs(errors))),
            }
        )
        inputs.append(prediction_input)
    passed = [item for item in scenarios if "rmseM" in item]
    assert len(passed) >= 9
    assert len({item["caseSha256"] for item in scenarios}) == len(scenarios)
    worst = max(item["rmseM"] for item in passed)
    mean = statistics.mean(item["rmseM"] for item in passed)
    baseline = statistics.mean(item["linearBaselineRmseM"] for item in passed)
    assert worst <= 0.025 and mean < baseline

    prepared = []
    for _ in range(8):
        for case in inputs:
            tick = time.perf_counter()
            groundwater["predict_head"](network, registration, case)
            prepared.append(time.perf_counter() - tick)
    cold = []
    valid_file = output / "prediction-input.json"
    valid_file.write_text(json.dumps(inputs[0]) + "\n")
    for index in range(3):
        target = output / f"prediction-cold-{index}.json"
        _, elapsed = command(
            [sys.executable, "-B", SOURCE, valid_file, target],
            output,
            os.environ.copy(),
        )
        prediction = json.loads(target.read_text())
        assert prediction["schema"] == "panai.groundwater-provisional-head.v1"
        assert (
            prediction["verification"] == "domain-and-boundaries"
            and prediction["modelSha256"] == digest
        )
        assert "rmseM" not in prediction and "referenceSolverVersion" not in prediction
        cold.append(elapsed)

    rejected = dict(inputs[0], conductivityMS=np.full((2, 8, 12), 0.08).tolist())
    try:
        groundwater["predict_head"](network, registration, rejected)
    except groundwater["PredictionRejected"] as error:
        assert error.reason == "model-domain"
    else:
        raise AssertionError(
            "Prediction-only input outside the trained domain was accepted"
        )
    selection = verify_reference_selection(engine, output, selection_reference)
    name = next(item["seed"] for item in passed)
    result = {
        "device": "cpu",
        "torchVersion": torch.__version__,
        "modelSha256": digest,
        "referenceSolver": "PanAI / MODFLOW 6",
        "firstAcceptedSeed": name,
        "holdoutCases": scenarios,
        "acceptedHoldoutCount": len(passed),
        "maxHoldoutRmseM": worst,
        "meanHoldoutRmseM": mean,
        "meanLinearBaselineRmseM": baseline,
        "rejectedOutOfDomain": True,
        "modelConstructionSeconds": load_seconds,
        "referenceSelection": selection,
        "residentInference": duration_stats(prepared),
        "freshPredictionProcess": duration_stats(cold),
        "nativeWorkflowProcess": duration_stats(native_times),
    }
    (output / "acceptance.json").write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n"
    )
    print(
        json.dumps(
            {key: value for key, value in result.items() if key != "holdoutCases"}
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", type=Path)
    parser.add_argument("registry", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    test(
        args.engine.resolve(strict=True),
        args.registry.resolve(strict=True),
        args.output.absolute(),
    )
