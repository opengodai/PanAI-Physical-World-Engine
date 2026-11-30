import csv
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile


def run(*args, check=True):
    return subprocess.run(args, check=check, capture_output=True, text=True, timeout=20)


def read_csv(path):
    with path.open(newline="") as stream:
        return list(csv.DictReader(stream))


fixture, drop_cutter, planner, remover, machine = sys.argv[1:]
with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
    root = Path(directory)
    part = root / "block.brep"
    run(fixture, part)
    contacts = root / "contacts.csv"
    run(drop_cutter, part, "2", "10", "2", "0.05", contacts)

    def motion_for(source, name):
        motion = root / f"{name}-motion.csv"
        run(planner, source, machine, "10", "4", "5", "2", motion)
        return motion

    def stock_for(motion, name, dimensions, code=0):
        out = root / name
        result = run(remover, motion, *dimensions, out, check=False)
        assert result.returncode == code, (result.returncode, result.stderr)
        return out, json.loads((out / "result.json").read_text())

    rough_motion = motion_for(contacts, "cad")
    stock, report = stock_for(rough_motion, "cad", ("0", "10", "0", "8", "0", "5", "2", "0.1"))
    profile = read_csv(stock / "stock-height.csv")
    timeline = read_csv(stock / "stock-removal.csv")
    assert report["status"] == "completed" and report["completedMoves"] == len(timeline) == 39
    assert report["initialVolumeMm3"] == 400 and len(profile) == 8000
    heights = [float(row["height_z_mm"]) for row in profile]
    assert all(4 <= height <= 5 for height in heights)
    assert math.isclose(report["remainingVolumeMm3"], math.fsum(heights) * 0.01)
    assert math.isclose(report["removedVolumeMm3"], math.fsum(float(row["removed_mm3"]) for row in timeline))
    assert abs(report["volumeBalanceResidualMm3"]) < 1e-10 and report["interferenceVolumeMm3"] == 0
    assert report["resumed"] is False and report["blankVolumeMm3"] == 400
    before = {path.name: path.read_bytes() for path in stock.iterdir()}
    replayed, replay = stock_for(rough_motion, "replayed", ("--resume", stock, "2"))
    assert replay["resumed"] is True and replay["removedVolumeMm3"] == 0
    assert replay["initialVolumeMm3"] == replay["remainingVolumeMm3"] == report["remainingVolumeMm3"]
    assert replay["totalRemovedVolumeMm3"] == report["totalRemovedVolumeMm3"]
    assert (replayed / "stock-height.csv").read_bytes() == before["stock-height.csv"]

    fine_contacts = root / "fine-contacts.csv"
    run(drop_cutter, part, "2", "10", ".5", "0.05", fine_contacts)
    finished, finish = stock_for(motion_for(fine_contacts, "fine"), "finish", ("--resume", stock, "2"))
    after = [float(row["height_z_mm"]) for row in read_csv(finished / "stock-height.csv")]
    assert all(4 <= new <= old for new, old in zip(after, heights))
    assert finish["initialVolumeMm3"] == report["remainingVolumeMm3"]
    assert finish["removedVolumeMm3"] > 0 and finish["remainingVolumeMm3"] < report["remainingVolumeMm3"]
    assert math.isclose(finish["totalRemovedVolumeMm3"], report["removedVolumeMm3"] + finish["removedVolumeMm3"])
    assert {path.name: path.read_bytes() for path in stock.iterdir()} == before

    # The minimum swept Z lies inside the sloped segment at x = 1 - 1/sqrt(5).
    slope = root / "slope.csv"
    slope.write_text("segment,x_mm,y_mm,z_mm\n1,0,0.5,1\n1,2,0.5,2\n1,0,0.5,1\n")
    out, sloped = stock_for(motion_for(slope, "slope"), "slope", ("0.5", "1.5", "0", "1", "0", "4", "2", "1"))
    expected = 2.5 - math.sqrt(1.25)
    assert math.isclose(float(read_csv(out / "stock-height.csv")[0]["height_z_mm"]), expected)
    assert math.isclose(sloped["removedVolumeMm3"], 4 - expected)
    assert sloped["airFeedMoves"] == 1
    assert [float(row["removed_mm3"]) > 0 for row in read_csv(out / "stock-removal.csv")] == [True, True, False, False]

    hits = root / "interference.csv"
    hits.write_text("segment,x_mm,y_mm,z_mm\n1,-3,0.5,3\n2,3,0.5,3\n")
    interrupted_motion = motion_for(hits, "interference")
    dimensions = ("0", "4", "0", "1", "0", "11", "2", "0.1")
    out, blocked = stock_for(interrupted_motion, "interference", dimensions, code=5)
    assert blocked["status"] == "rapid-interference" and blocked["blockedMove"] == 3
    assert blocked["completedMoves"] == 2 and blocked["inputMoves"] == 5
    assert blocked["removedVolumeMm3"] == 0
    assert math.isclose(blocked["totalRemovedVolumeMm3"], 0, abs_tol=1e-12)
    assert math.isclose(blocked["remainingVolumeMm3"], blocked["initialVolumeMm3"])
    assert blocked["interferenceVolumeMm3"] > 0
    assert read_csv(out / "stock-removal.csv")[-1]["phase"] == "traverse"
    refused = root / "refused"
    result = run(remover, rough_motion, "--resume", out, "2", refused, check=False)
    assert result.returncode == 65 and "completed" in result.stderr and not refused.exists()
    with (replayed / "stock-height.csv").open("a") as stream:
        stream.write("0,0,4\n")
    result = run(remover, rough_motion, "--resume", replayed, "2", refused, check=False)
    assert result.returncode == 65 and "Extra stock grid rows" in result.stderr and not refused.exists()
    _, initial = stock_for(motion_for(contacts, "initial"), "initial",
                           ("0", "10", "0", "8", "0", "11", "2", "0.5"), code=5)
    assert initial["status"] == "initial-interference" and initial["completedThroughSeconds"] == 0
    assert initial["blockedMove"] == 1 and initial["removedVolumeMm3"] == 0
    original = (out / "result.json").read_bytes()
    assert run(remover, interrupted_motion, *dimensions, out, check=False).returncode == 65
    assert (out / "result.json").read_bytes() == original
    with interrupted_motion.open("a") as stream:
        stream.write("bad,row\n")
    invalid = root / "invalid"
    assert run(remover, interrupted_motion, *dimensions, invalid, check=False).returncode == 65
    assert not invalid.exists()
    print(json.dumps({"cad": report, "slope": sloped, "blocked": blocked}))
