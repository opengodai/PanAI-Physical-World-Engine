import hashlib
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


engine, machine = sys.argv[1:]


def run(command, *args, expected=0):
    result = subprocess.run([engine, command, *args], capture_output=True, text=True, timeout=20)
    assert result.returncode == expected, (command, result.returncode, result.stderr[-1000:])
    return result


with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
    root = Path(directory)
    design, fixture, clamp = (root / name for name in ("part.step", "fixture.brep", "clamp.brep"))
    run("cad", "box", "10", "8", "4", design)
    run("cad", "box", "1", "1", "1", fixture)
    run("cad", "box", "1", "1", "24", clamp)
    shutil.copyfile(machine, root / "machine.csv")
    contacts, motion, rough = (root / name for name in ("rough.csv", "motion.csv", "rough-stock"))
    run("drop-cutter", design, "2", "10", "2", "0.05", contacts)
    run("mill-motion", contacts, machine, "10", "5", "5", "2", motion)
    run("mill-stock", motion, "0", "10", "0", "8", "0", "5", "2", "0.1", rough)

    case = root / "case.json"
    spec = {
        "schema": "panai.mill-design-space.v1", "design": design.name, "fixture": fixture.name,
        "machine": "machine.csv", "stock": rough.name, "gridStepsMm": [2, .25, .75, .5],
        "tool": {"ballDiameterMm": 2, "lengthMm": 10, "holderDiameterMm": 4, "holderOffsetMm": 10, "holderLengthMm": 3},
        "process": {"clearanceZMm": 10, "obstacleTopMm": 5, "cutMmS": 5, "plungeMmS": 2, "chordErrorMm": .05,
                    "fixtureClearanceMm": .1, "localizationMm": .01, "excessToleranceMm": .05, "missingToleranceMm": .05},
    }
    case.write_text(json.dumps(spec))
    output = root / "results"
    run("mill-optimize", case, output)
    raw = (output / "result.json").read_bytes()
    result = json.loads(raw)
    candidates = result["candidates"]
    assert result["status"] == "selected" and result["selected"]["gridStepMm"] == .5
    assert [value["gridStepMm"] for value in candidates if value["accepted"]] == [.25, .5]
    assert result["qualifiedOrder"] == [candidates[1]["id"], candidates[0]["id"]]
    assert candidates[1]["modeledSeconds"] < candidates[0]["modeledSeconds"]
    previous = json.loads((rough / "result.json").read_bytes())
    for candidate in candidates:
        folder = output / candidate["id"]
        stock = json.loads((folder / "stock/result.json").read_bytes())
        inspection = json.loads((folder / "inspection/result.json").read_bytes())
        assert stock["resumed"] is True and stock["initialVolumeMm3"] == previous["remainingVolumeMm3"]
        assert candidate["status"] == inspection["status"]
        assert math.isclose(candidate["excessVolumeMm3"], inspection["excessVolumeMm3"])
    for name, digest in result["inputSha256"].items():
        assert hashlib.sha256((output / name).read_bytes()).hexdigest() == digest
    assert result["inputSha256"]["inputs/stock/stock-height.csv"] == hashlib.sha256(
        (rough / "stock-height.csv").read_bytes()).hexdigest()
    for name, digest in result["selectedSha256"].items():
        assert hashlib.sha256((output / name).read_bytes()).hexdigest() == digest
    winner = output / result["selected"]["id"]
    assert (winner / "stock/stock-height.csv").read_bytes() == (output / "selected-stock/stock-height.csv").read_bytes()
    run("mill-inspect", design, output / "selected-stock", ".05", ".05", root / "recheck")
    run("mill-optimize", case, output, expected=65)
    assert (output / "result.json").read_bytes() == raw

    blocked = root / "blocked"
    case.write_text(json.dumps({**spec, "fixture": clamp.name, "gridStepsMm": [.5]}))
    run("mill-optimize", case, blocked, expected=5)
    failure = json.loads((blocked / "result.json").read_bytes())
    assert failure["status"] == "no-feasible-candidate" and failure["selected"] is None
    assert failure["candidates"][0]["status"] == "clearance-violation"
    assert not (blocked / "candidate-01/stock").exists()
    assert failure["selectedSha256"] == {} and not (blocked / "selected-stock").exists()

    invalid = root / "invalid"
    case.write_text(json.dumps({**spec, "gridStepsMm": [.5, .5]}))
    run("mill-optimize", case, invalid, expected=65)
    assert not invalid.exists()
    print(json.dumps({"candidates": candidates, "selected": result["selected"]}))
