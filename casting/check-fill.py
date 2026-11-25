"""Run the native metal-air solver and compare filling to the imposed inflow."""
import json
import hashlib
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
        assert recorded["mode"] == "coupled-filling-and-independent-post-fill-cooling"
        assert 0 < recorded["filling"]["maximumSolidFraction"] <= 1
        assert math.isclose(recorded["cooling"]["metalVolumeM3"] * 1e9, 1600, rel_tol=.02)
        assert (study / "cooling/first-solidification-s.gf").is_file()
        for name, digest in recorded["sha256"].items():
            assert hashlib.sha256((study / name).read_bytes()).hexdigest() == digest
        saved = (study / "study.json").read_bytes()
        run("casting-study", plan, study, expected=65)
        assert (study / "study.json").read_bytes() == saved
