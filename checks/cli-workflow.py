"""Exercise the public engine CLI across IFC, CAD, USD and a pinned release baseline."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

engine = sys.argv[1]
with tempfile.TemporaryDirectory(dir=".") as temporary:
    root = Path(temporary).resolve()

    def run(*args):
        result = subprocess.run([engine, *map(str, args)], cwd=root, capture_output=True, text=True, timeout=40)
        if result.returncode:
            raise RuntimeError(f"{args[0]} failed: {result.stderr}")
        return result.stdout.strip()

    available = json.loads(run("commands"))
    required = {"cad", "usd-brep", "usd-assemble", "ifc", "ifc-preview", "project"}
    if not required.issubset(available): raise RuntimeError("Missing configured command")
    guid = run("ifc", "new-column", "column.ifc", "C1", 200, 300, 3000)
    if run("ifc", "get", "column.ifc", guid, "Name") != "C1": raise RuntimeError("Invalid IFC member")
    run("ifc-preview", "opencascade", "column.ifc", "column.glb")
    run("cad", "box", 200, 300, 3000, "part.brep")
    run("usd-brep", "export", "part.brep", "part.usdc")
    run("usd-assemble", "assembly.usda", "part.usdc")
    run("usd-brep", "import", "assembly.usda", "readback.step")
    solid = json.loads(run("cad", "inspect", "readback.step").splitlines()[-1])
    if solid["solids"] != 1 or abs(solid["solidVolumeMm3"] - 180_000_000) > 0.01:
        raise RuntimeError(f"Assembled CAD dimensions changed: {solid}")
    run("project", "init", "archive")
    run("project", "checkin", "archive", "C1", 0, "column.ifc", "IFC member")
    run("project", "checkin", "archive", "CAD1", 0, "part.usdc", "Exact BRep")
    run("project", "checkin", "archive", "Scene", 0, "assembly.usda", "Assembly", "CAD1", 1, 1, "C1", 1, 1)
    baseline = json.loads(run("project", "release", "archive", "R1", "Scene", 1))
    if len(baseline["parts"]) != 3 or len(baseline["bom"]) != 2:
        raise RuntimeError("Incomplete revision baseline")
    run("project", "checkout", "archive", "C1", 1, "released.ifc")
    for name in ("column.ifc", "released.ifc"):
        with (root/name).open("rb") as f:
            digest = hashlib.file_digest(f, "sha256").hexdigest()
        if digest != next(p["sha256"] for p in baseline["parts"] if p["part"]=="C1"):
            raise RuntimeError("Released IFC SHA mismatch")
