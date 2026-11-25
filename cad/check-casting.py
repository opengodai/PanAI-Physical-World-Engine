"""Use the unified CLI to export and reopen both mold halves."""
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile

engine = sys.argv[1]
with tempfile.TemporaryDirectory(dir=".") as temporary:
    folder = Path(temporary)

    def run(*args, expected=0):
        result = subprocess.run([engine, *args], text=True, capture_output=True, timeout=20)
        if result.returncode != expected:
            raise RuntimeError(f"{args[0]}: {result.returncode} {result.stderr}")
        return result.stdout

    part = folder / "part.brep"
    run("cad", "box", "20", "10", "8", part)
    source = part.read_bytes()
    cavity_volume = 0
    for half in ("lower", "upper"):
        output = folder / f"{half}.step"
        result = json.loads(run("casting", "mold-half", part, "4", "2", half, output).splitlines()[-1])
        assert result["half"] == half
        assert math.isclose(result["stockVolumeMm3"], 2016)
        assert math.isclose(result["cavityVolumeMm3"], 800)
        cavity_volume += result["cavityVolumeMm3"]
        readback = json.loads(run("cad", "inspect", output))
        assert readback["solids"] == 1 and math.isclose(readback["solidVolumeMm3"], 1216)
        before = output.read_bytes()
        run("casting", "mold-half", part, "4", "2", half, output, expected=65)
        assert output.read_bytes() == before
    assert math.isclose(cavity_volume, 1600)
    assert part.read_bytes() == source
    invalid = folder / "invalid.brep"
    run("casting", "mold-half", part, "100", "2", "upper", invalid, expected=65)
    assert not invalid.exists()

    blank, cutter, core = (folder / f"{name}.brep" for name in ("blank", "cutter", "core"))
    gate, riser = (folder / f"{name}.brep" for name in ("gate", "riser"))
    run("cad", "box", "6", "2", "2", blank)
    run("cad", "box", "4", "2", "2", cutter)
    run("cad", "subtract", blank, cutter, core)
    run("cad", "box", "25", "2", "2", gate)
    run("cad", "box", "2", "2", "13", riser)
    kit = folder / "mold-kit"
    arguments = ("casting", "mold-kit", part, "4", "2", kit, "--core", core, "--gate", gate, "--riser", riser)
    receipt = json.loads(run(*arguments).splitlines()[-1])
    assert receipt == json.loads((kit / "result.json").read_text())
    for field, expected in (("grossCastingVolumeMm3", 1600), ("coreVolumeMm3", 8),
                            ("cavityVolumeMm3", 1616), ("metalVolumeMm3", 1608)):
        assert math.isclose(receipt[field], expected)
    assert receipt["components"] == ["core-1.step", "gate-1.step", "riser-2.step"]
    assert math.isclose(json.loads(run("cad", "inspect", kit / "metal.step"))["solidVolumeMm3"], 1608)
    snapshot = {path.name: path.read_bytes() for path in kit.iterdir()}
    run(*arguments, expected=65)
    assert snapshot == {path.name: path.read_bytes() for path in kit.iterdir()}
    bad = folder / "overlapping-cores"
    run("casting", "mold-kit", part, "4", "2", bad, "--core", core, "--core", core, expected=65)
    assert not bad.exists()
    if "mesh" in sys.argv[2:]:
        mesh = folder / "metal.msh"
        mesh_result = json.loads(run("casting-mesh", kit / "metal.step", "2", "X", "22", mesh,
                                     "--vent", "Z", "10", "--core", kit / "core-1.step"))
        assert mesh_result["unit"] == "m" and mesh_result["tetrahedra"] > 0 and mesh_result["minSICN"] > 0
        msh = mesh.read_text()
        assert "\n2.2 0 8\n" in msh
        assert all(f'"{name}"' in msh for name in ("metal", "inlet", "mold-wall", "vent"))
        assert '"core-wall"' in msh and mesh_result["coreWallFaces"] > 0
        missing = folder / "missing.msh"
        run("casting-mesh", kit / "metal.step", "2", "X", "200", missing, expected=65)
        assert not missing.exists()
