#!/usr/bin/env python3
"""Train a small, reproducible PhysicsNeMo FNO using separate native MODFLOW cases."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import runpy
import subprocess

import numpy as np
import torch


def case(seed):
    generator = np.random.default_rng(seed)
    start_row = int(generator.integers(0, 4))
    start_column = int(generator.integers(1, 8))
    aperture = float(generator.uniform(0.00035, 0.00085))
    return {"schemaVersion": 1, "domainId": "reference-aquifer",
            "grid": {"rows": 8, "columns": 12, "dxM": 10, "dyM": 10, "topM": 0},
            "layers": [{"id": "aquifer", "thicknessM": 4, "kxMS": 2e-5, "kyMS": 2e-5, "kzMS": 2e-5}],
            "fixedHeads": {"west": 11, "east": 10},
            "fractures": [{"id": "zone", "layer": 0, "rowStart": start_row, "rowEnd": start_row + 3,
                           "columnStart": start_column, "columnEnd": start_column + 2, "apertureM": aperture}]}


def solve(engine, directory, seed):
    project = directory / str(seed)
    project.mkdir()
    request = case(seed)
    response = subprocess.run([engine, "physical-ai", "groundwater", "--groundwater-json", json.dumps(request)],
                              cwd=project, capture_output=True, text=True, check=False, timeout=45)
    if response.returncode != 0:
        raise RuntimeError(f"MODFLOW case {seed} failed: {response.stderr[-1200:]}")
    receipt = project / json.loads(response.stdout.splitlines()[-1])["artifact"]
    artifact = receipt.with_name("groundwater-head-reference.json")
    payload = artifact.read_bytes()
    if hashlib.sha256(payload).hexdigest() != json.loads(receipt.read_bytes())["sha256"][artifact.name]:
        raise RuntimeError("Invalid native training artifact digest")
    return json.loads(payload)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", type=lambda value: Path(value).resolve(strict=True))
    parser.add_argument("output", type=lambda value: Path(value).resolve())
    args = parser.parse_args()
    worker = args.engine.with_name("physical_ai_groundwater_fno.py")
    if not worker.is_file():
        worker = args.engine.parent / "physical-ai/physical_ai_groundwater_fno.py"
    fno = runpy.run_path(str(worker))
    args.output.mkdir()
    reference_dir = args.output / "modflow"
    reference_dir.mkdir()
    with ThreadPoolExecutor(max_workers=4) as pool:
        # The five fixed validation seeds are outside the training sequence.
        seeds = [*range(48), *range(1000, 1005)]
        cases = list(pool.map(lambda seed: solve(args.engine, reference_dir, seed), seeds))
    parsed = [fno["native_case"](item) for item in cases]
    training, validation = parsed[:48], parsed[48:]
    trained_on = [item[1] for item in training]
    if len(set(trained_on)) != len(trained_on) or set(trained_on) & {item[1] for item in validation}:
        raise RuntimeError("Duplicate training case or leaked holdout")
    torch.set_num_threads(1)
    torch.manual_seed(19)
    network = fno["model"]()
    x = torch.stack([fno["features"](item[2]) for item in training])
    y = torch.tensor(np.stack([item[3] for item in training]), dtype=torch.float32)
    optimizer = torch.optim.Adam(network.parameters(), lr=0.005)
    for _ in range(280):
        for batch in torch.randperm(len(training)).split(12):
            loss = torch.nn.functional.mse_loss(fno["normalized_prediction"](network, x[batch]), y[batch])
            optimizer.zero_grad(set_to_none=True)
            loss.backward()
            optimizer.step()

    weights = args.output / "groundwater-fno.pt"
    torch.save(network.eval().state_dict(), weights)
    report = []
    with torch.inference_mode():
        for case_id, item in zip(seeds[48:], validation, strict=True):
            _, identity, conductivity, head, west, east = item
            predicted = fno["normalized_prediction"](network, fno["features"](conductivity)[None])[0].numpy()
            error = (predicted - head) * (west - east)
            baseline = (np.linspace(1, 0, head.shape[1]) - head) * (west - east)
            report.append({"seed": case_id, "referenceCaseSha256": identity,
                           "rmseM": float(np.sqrt(np.mean(error ** 2))),
                           "linearBaselineRmseM": float(np.sqrt(np.mean(baseline ** 2))),
                           "maximumAbsoluteErrorM": float(np.abs(error).max())})
    if any(item["rmseM"] > .025 for item in report) or not np.mean(
            [item["rmseM"] for item in report]) < np.mean([item["linearBaselineRmseM"] for item in report]):
        raise RuntimeError(f"The held-out PhysicsNeMo model did not meet its error gate: {report}")
    registry = {"schema": fno["MODEL_SCHEMA"], "modelId": "modflow-confined-demo",
                "geometry": training[0][0], "trainingCases": trained_on,
                "trainingConductivityMS": [min(float(item[2].min()) for item in training),
                                           max(float(item[2].max()) for item in training)],
                "weights": weights.name, "weightsSha256": hashlib.sha256(weights.read_bytes()).hexdigest()}
    for name, contents in (("registry.json", registry), ("validation.json", report)):
        (args.output / name).write_text(json.dumps(contents, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({"model": registry["modelId"], "holdout": report}))


if __name__ == "__main__":
    main()
