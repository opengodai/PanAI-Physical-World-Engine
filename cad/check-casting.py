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
