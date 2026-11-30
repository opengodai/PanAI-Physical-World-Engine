import csv
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile


def run(*args, check=True):
    return subprocess.run(args, check=check, capture_output=True, text=True, timeout=20)


cad, planner, checker, machine_example = sys.argv[1:]
with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
    root = Path(directory)
    fixture = root / "fixture.step"
    run(cad, "box", "1", "1", "1", fixture)
    machine = root / "machine.csv"
    machine.write_text(Path(machine_example).read_text().replace("Z,0,20", "Z,-20,20"))

    def trajectory(name, z, y):
        source = root / f"{name}-contacts.csv"
        source.write_text(f"segment,x_mm,y_mm,z_mm\n1,-4,{y},{z}\n1,4,{y},{z}\n")
        path = root / f"{name}-motion.csv"
        run(planner, source, machine, "10", "1", "5", "2", path)
        return path

    def inspect(name, motion, clearance, code):
        report = root / f"{name}.json"
        result = run(checker, motion, fixture, "2", "4", "4.2", "3", clearance, "0.002", report, check=False)
        assert result.returncode == code, (result.returncode, result.stdout, result.stderr)
        return json.loads(report.read_text())

    safe = inspect("safe", trajectory("safe", -4, 4), "0", 0)
    assert safe["status"] == "completed" and safe["clearedMoves"] == safe["inputMoves"] == 3
    assert safe["broadClearMoves"] == 3 and safe["issue"] is None
    corner = root / "corner.csv"
    corner.write_text("segment,x_mm,y_mm,z_mm\n1,-1.5,-1.5,-4\n")
    corner_motion = root / "corner-motion.csv"
    run(planner, corner, machine, "10", "1", "5", "2", corner_motion)
    near = inspect("round-holder-corner", corner_motion, "0.1", 0)
    assert near["status"] == "completed" and near["distanceQueries"] > 0
    unresolved = inspect("sub-resolution-corner", corner_motion, "0.1213", 5)
    assert unresolved["status"] == "clearance-unresolved" and unresolved["issue"]["violationSample"] is None

    holder_path = trajectory("holder", -4, 0.5)
    holder = inspect("holder", holder_path, "0", 5)
    assert holder["status"] == "clearance-violation" and holder["clearedMoves"] == 1
    issue = holder["issue"]
    witness = issue["violationSample"]
    assert issue["move"] == 2 and issue["phase"] == "cut" and witness["component"] == "holder"
    assert math.isclose(witness["tipMm"][0], -2, abs_tol=0.002) and witness["distanceMm"] <= 1e-6
    with holder_path.open(newline="") as stream:
        cut = list(csv.DictReader(stream))[1]
    assert math.isclose(witness["timeSeconds"], float(cut["start_s"]) + 0.025 + 2 / 5, abs_tol=0.001)
    lo, hi = issue["uncheckedPathFraction"]
    assert lo <= 0.25 <= hi and 8 * (hi - lo) <= 0.002

    ball = inspect("ball", trajectory("ball", 0.5, 0.5), "0", 5)
    witness = ball["issue"]["violationSample"]
    assert witness["component"] == "ball"
    assert math.isclose(witness["tipMm"][0], -math.sqrt(0.75), abs_tol=0.002)

    warning = inspect("margin", holder_path, "0.25", 5)
    witness = warning["issue"]["violationSample"]
    assert witness["component"] == "holder" and 0 < witness["distanceMm"] <= 0.250001
    assert math.isclose(witness["tipMm"][0], -2.25, abs_tol=0.002)

    original = (root / "holder.json").read_bytes()
    failure = run(checker, holder_path, fixture, "2", "4", "4.2", "3", "0", "0.002",
                  root / "holder.json", check=False)
    assert failure.returncode == 65 and (root / "holder.json").read_bytes() == original
    with holder_path.open("a") as stream:
        stream.write("bad,row\n")
    malformed = run(checker, holder_path, fixture, "2", "4", "4.2", "3", "0", "0.002",
                    root / "malformed.json", check=False)
    assert malformed.returncode == 65 and not (root / "malformed.json").exists()
    print(json.dumps({"holder": holder, "ball": ball, "margin": warning}))
