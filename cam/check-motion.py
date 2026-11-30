import csv
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile


def run(*args, check=True):
    return subprocess.run(args, check=check, text=True, capture_output=True, timeout=20)


drop_cutter, fixture, planner, machine = sys.argv[1:]
with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
    root = Path(directory)
    part, contacts, motion = (root / name for name in ("block.brep", "contacts.csv", "motion.csv"))
    run(fixture, part)
    run(drop_cutter, part, "2", "10", "2", "0.05", contacts)
    arguments = (planner, contacts, machine, "10", "4", "5", "2", motion)
    report = json.loads(run(*arguments).stdout)
    with motion.open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert report["schema"] == "panai.mill-motion.v1"
    assert (report["contactPoints"], report["segments"], report["moves"]) == (30, 5, 39)
    assert math.isclose(report["cutDistanceMm"], 50)
    assert math.isclose(report["totalDistanceMm"], 118)
    expected = 25 * (2 / 5 + 5 / 100) + 5 * (6 / 2 + 2 / 40 + 6 / 10 + 10 / 40) + 8 * math.sqrt(2 / 60)
    assert math.isclose(report["modeledSeconds"], expected)
    limit_speed, limit_acceleration = (20, 15, 10), (100, 60, 40)
    previous, previous_end = (0, 0, 10), 0
    for row in rows:
        start = tuple(float(row[f"from_{axis}_mm"]) for axis in "xyz")
        end = tuple(float(row[f"to_{axis}_mm"]) for axis in "xyz")
        phase = row["phase"]
        assert start == previous and float(row["start_s"]) == previous_end
        duration = float(row["end_s"]) - previous_end
        peak, acceleration, ramp, cruise = (float(row[key]) for key in ("peak_mm_s", "accel_mm_s2", "ramp_s", "cruise_s"))
        distance = math.dist(start, end)
        assert math.isclose(distance, peak * (ramp + cruise))
        assert math.isclose(duration, 2 * ramp + cruise)
        assert math.isclose(peak, ramp * acceleration)
        for i, (left, right) in enumerate(zip(start, end)):
            direction = abs(left - right) / distance
            assert peak * direction <= limit_speed[i] + 1e-9
            assert acceleration * direction <= limit_acceleration[i] + 1e-9
        if phase == "traverse":
            assert start[2] == end[2] == 10
        elif phase in {"plunge", "retract"}:
            assert start[:2] == end[:2]
        else:
            assert phase == "cut" and math.isclose(start[2], 4) and math.isclose(end[2], 4)
        previous, previous_end = end, float(row["end_s"])
    assert rows[-1]["phase"] == "retract" and previous[2] == 10
    assert math.isclose(previous_end, expected)

    original = motion.read_bytes()
    assert run(*arguments, check=False).returncode == 65
    assert motion.read_bytes() == original
    invalid = root / "invalid.csv"
    with contacts.open() as stream:
        valid = stream.read()
    denied = root / "denied.csv"
    for row, reason in (("5,30,8,4", "exceeds X travel"), ("7,1,1,4", "consecutive"),
                        ("5,1,1,10", "below the clearance plane"), ("5,1,1,4,", "unquoted CSV")):
        invalid.write_text(valid + row + "\n")
        outcome = run(planner, invalid, machine, "10", "4", "5", "2", denied, check=False)
        assert outcome.returncode == 65 and reason in outcome.stderr and not denied.exists()
    outcome = run(planner, contacts, machine, "10", "10", "5", "2", denied, check=False)
    assert outcome.returncode == 65 and "declared obstacle" in outcome.stderr and not denied.exists()

    diagonal = root / "diagonal.csv"
    diagonal.write_text("segment,x_mm,y_mm,z_mm\n1,0,0,1\n1,3,4,13\n")
    diagonal_motion = root / "diagonal-motion.csv"
    run(planner, diagonal, machine, "18", "13", "50", "2", diagonal_motion)
    with diagonal_motion.open(newline="") as stream:
        cut = next(row for row in csv.DictReader(stream) if row["phase"] == "cut")
    assert math.isclose(float(cut["peak_mm_s"]), 10 * 13 / 12)
    assert math.isclose(float(cut["accel_mm_s2"]), 40 * 13 / 12)
    print(json.dumps(report))
