"""Validate independent training and check splits on a synthetic linear field."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

tool, template = sys.argv[1:]
with tempfile.TemporaryDirectory(dir=".") as folder:
    root = Path(folder)
    mesh, field, observations, report = (root / name for name in ("bar.mesh", "known.gf", "points.csv", "calibration.json"))
    prefix, vertices = Path(template).read_text().split("vertices\n", 1)
    lines = vertices.strip().splitlines()
    points = [tuple(float(value)/1000 for value in row.split()) for row in lines[2:]]
    mesh.write_text(prefix + "vertices\n8\n3\n" + "\n".join(" ".join(map(str, xyz)) for xyz in points) + "\n")
    field.write_text("FiniteElementSpace\nFiniteElementCollection: H1_3D_P1\nVDim: 1\nOrdering: 0\n\n" +
                     "\n".join(str(x*100) for x, _, _ in points) + "\n")
    header = "x_m,y_m,z_m,defect,split\n"
    rows = "0.01,0.004,0.004,1,train\n0.08,0.004,0.004,0,train\n"
    observations.write_text(header + rows + "0.02,0.004,0.004,1,check\n0.07,0.004,0.004,0,check\n")
    command = [tool, mesh, field, observations, report]
    result = subprocess.run(command, text=True, capture_output=True, timeout=20)
    if result.returncode:
        raise RuntimeError(result.stderr + result.stdout)
    calibration = json.loads(report.read_text())
    assert abs(calibration["thresholdSqrtKsPerM"]-4.5) < 1e-9
    for split in ("train", "check"):
        assert calibration[split] == {"tp": 1, "fp": 0, "tn": 1, "fn": 0, "balancedAccuracy": 1}
    assert subprocess.run(command, capture_output=True, timeout=20).returncode == 65
    observations.write_text(header + rows + "4,0.004,0.004,1,check\n0.07,0.004,0.004,0,check\n")
    bad = root / "bad.json"
    assert subprocess.run(command[:-1] + [bad], capture_output=True, timeout=20).returncode == 65
    assert not bad.exists()
