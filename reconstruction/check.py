"""Validate sparse and dense file readback on a supplied overlapping photo set."""
import json
import csv
import numpy as np
import pycolmap
from pathlib import Path
import subprocess
import sys
import tempfile

with tempfile.TemporaryDirectory(dir=".") as tmp:
    result = Path(tmp).resolve() / "scene"
    command = [sys.argv[1], sys.argv[2], str(result), "--dense", "--max-image-size", "640"]
    subprocess.run(command, check=True)
    report = json.loads((result / "result.json").read_text())
    if (report["registeredImages"] < 3 or report["sparsePoints"] <= 0 or
            report["densePoints"] <= 0 or report["patchMatch"] != "cuda"):
        raise RuntimeError("Invalid reconstruction report")
    before = (result / "result.json").read_bytes()
    if subprocess.run(command).returncode == 0 or (result / "result.json").read_bytes() != before:
        raise RuntimeError("Existing reconstruction was replaced")
    sparse = result / report["selectedModel"]
    reconstruction = pycolmap.Reconstruction(sparse)
    references = Path(tmp) / "controls.csv"
    rows = []
    for i, image_id in enumerate(sorted(reconstruction.reg_image_ids())):
        image = reconstruction.image(image_id)
        p = image.projection_center().reshape(3)
        target = np.array([1000., -2000., 500.]) + 2.5 * np.array([-p[1],p[0],p[2]])
        rows.append([image.name, *target, "check" if i == 0 else "control"])
    with references.open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["image", "x_m", "y_m", "z_m", "role"])
        writer.writerows(rows)
    aligned = Path(tmp) / "aligned"
    subprocess.run([sys.argv[1], "align", sparse, references, aligned, "--frame", "test-local",
                    "--max-check-error-m", "0.000001"], check=True)
    stats = json.loads((aligned / "alignment.json").read_text())
    if abs(stats["scale"] - 2.5) > 1e-7 or stats["checks"]["count"] != 1:
        raise RuntimeError("Camera similarity transform was not recovered")
    print(report)
