"""Run the native metal-air solver and compare filling to the imposed inflow."""
import json
import hashlib
import csv
import math
from pathlib import Path
import subprocess
import sys
import tempfile

tool, foam = sys.argv[1:]
with tempfile.TemporaryDirectory(dir=".") as temp:
    directory = Path(temp)
    part, grid, case = (directory / name for name in ("box.step", "box.msh", "fill"))

    def run(*args, expected=0):
        result = subprocess.run([tool, *args], capture_output=True, text=True, timeout=70)
        if result.returncode != expected:
            raise RuntimeError(f"{args[0]}: {result.returncode} {result.stderr} {result.stdout[-1600:]}")
        return result.stdout

    run("cad", "box", "20", "10", "8", part)
    run("casting-mesh", part, "2", "X", "0", grid, "--vent", "X", "20")
    command = ("casting-fill", grid, case, "--foam-bin", foam, "--density", "2300",
               "--viscosity", "5e-7", "--surface-tension", "0", "--velocity", ".5", "0", "0",
               "--gravity", "0", "0", "0", "--duration", ".008", "--step", ".0001")
    result = json.loads(run(*command))
    # Area cancels for a uniform straight duct. No metal reaches the outlet this early.
    expected = .5 * .008 / .020
    assert abs(result["filledFraction"] - expected) < .02, result
    assert result["maximumAlpha"] > .95
    assert (case / "0.008" / "alpha.metal").is_file()
    assert "Mesh OK." in (case / "mesh-check.log").read_text()
    before = (case / "result.json").read_bytes()
    run(*command, expected=65)
    assert (case / "result.json").read_bytes() == before
    print(result)
    alloy = directory / "coupled-alloy.txt"
    alloy.write_text("2300 800 30 310 320 50000\n")
    if "casting-thermal" in json.loads(run("commands")):
        rows = (case/"cell-state.tsv").read_text().splitlines()
        ordered = directory/"reordered.tsv"
        ordered.write_text("\n".join([rows[0], *reversed(rows[1:])])+"\n")
        args = ("3","328","285","100",".01",".001",alloy,"--fill-state",ordered)
        cooled = json.loads(run("casting-thermal",grid,directory/"reordered",*args))
        assert math.isclose(cooled["metalVolumeM3"],result["state"]["metalVolumeM3"],rel_tol=2e-7)
        assert math.isclose(cooled["initialSolidVolumeM3"],0.,abs_tol=1e-16)
        rows[1] = rows[2]
        ordered.write_text("\n".join(rows)+"\n")
        run("casting-thermal",grid,directory/"wrong-cells",*args,expected=65)
        assert not (directory/"wrong-cells").exists()
    coupled_dir = directory / "coupled"
    coupled = json.loads(run("casting-fill", grid, coupled_dir, "--foam-bin", foam, "--density", "2300",
                             "--viscosity", "5e-7", "--surface-tension", "0", "--velocity", ".5", "0", "0",
                             "--gravity", "0", "0", "0", "--duration", ".008", "--step", ".0001",
                             "--phase-change", alloy, "285", "330", "285"))
    assert coupled["solver"] == "OpenFOAM compressibleVoF + VoFSolidificationMelting"
    assert 0 < coupled["filledFraction"] < .4
    assert 0 < coupled["maximumSolidFraction"] <= 1
    assert (coupled_dir / "0.008" / "T").is_file()
    print(coupled)
    if "casting-study" in json.loads(run("commands")):
        plan = directory / "plan.json"
        plan.write_text(json.dumps({
            "casting": part.name, "components": [], "splitZMm": 4, "marginMm": 2,
            "mesh": {"elementMm": 2, "inlet": ["X", 0], "vent": ["X", 20]},
            "alloy": {"density": 2300, "specificHeat": 800, "conductivity": 30,
                      "solidusK": 310, "liquidusK": 320, "latentHeat": 50000},
            "fill": {"foamBin": foam, "kinematicViscosity": 5e-7, "surfaceTension": 0,
                     "velocity": [.5, 0, 0], "gravity": [0, 0, 0], "durationS": .008, "stepS": .0001,
                     "phaseChange": {"initialK": 285, "inletK": 330, "wallK": 285}},
            "cooling": {"initialK": 950, "ambientK": 300, "heatTransfer": 100, "durationS": .05, "maxStepS": .001}
        }))
        study = directory / "study"
        recorded = json.loads(run("casting-study", plan, study))
        assert recorded["mode"] == "thermal-fill-state-transfer"
        assert 0 < recorded["filling"]["maximumSolidFraction"] <= 1
        cooling = recorded["cooling"]
        state = recorded["filling"]["state"]
        assert math.isclose(cooling["meshVolumeM3"] * 1e9, 1600, rel_tol=.02)
        assert math.isclose(cooling["metalVolumeM3"] / cooling["meshVolumeM3"],
                            recorded["filling"]["filledFraction"], rel_tol=2e-6)
        assert math.isclose(cooling["initialSolidVolumeM3"], state["solidVolumeM3"], rel_tol=2e-7)
        with (study / "cooling/cooling.csv").open() as f:
            trace = list(csv.DictReader(f))
        assert 285 < float(trace[0]["mean_K"]) < 330
        assert math.isclose(float(trace[0]["energy_J"]), state["enthalpyJ"], rel_tol=2e-7)
        assert math.isclose(float(trace[-1]["energy_J"])+float(trace[-1]["heat_lost_J"]),
                            state["enthalpyJ"], rel_tol=2e-7)
        assert (study / "cooling/first-solidification-s.gf").is_file()
        for name, digest in recorded["sha256"].items():
            assert hashlib.sha256((study / name).read_bytes()).hexdigest() == digest
        saved = (study / "study.json").read_bytes()
        run("casting-study", plan, study, expected=65)
        assert (study / "study.json").read_bytes() == saved
        with_core = json.loads(plan.read_text())
        with_core["components"] = [{"kind": "core", "cylinder": {
            "diameterMm": 2, "lengthMm": 2, "originMm": [6, 4, 2], "axis": [0, 0, 1]}}]
        with_core["fill"]["phaseChange"]["coreWallK"] = 290
        with_core["cooling"]["coreWall"] = {"ambientK": 290, "heatTransfer": 200}
        with_core["cooling"]["niyama"] = {"evaluationK": 315, "threshold": 1}
        plan.write_text(json.dumps(with_core))
        core_study = directory / "study-core"
        verified = json.loads(run("casting-study", plan, core_study))
        assert verified["mesh"]["coreWallFaces"] > 0 and verified["filling"]["coreWall"] is True
        assert abs(verified["cooling"]["coreHeatLostJ"]) > 0
        assert math.isclose(verified["geometry"]["coreVolumeMm3"], 2*math.pi, rel_tol=1e-6)
        assert math.isclose(verified["cooling"]["meshVolumeM3"] * 1e9, 1600 - 2*math.pi, rel_tol=.02)
        assert "inputs/shape-1.step" in verified["sha256"]
        initial_temperature = (core_study / "fill/0/T").read_text()
        assert "core-wall { type fixedValue; value uniform 290" in initial_temperature
        assert "cooling/niyama.gf" in verified["sha256"]
