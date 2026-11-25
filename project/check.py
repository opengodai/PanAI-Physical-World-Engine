from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
import tempfile

with tempfile.TemporaryDirectory(dir=".") as scratch:
    path = Path(scratch).resolve()
    root = path / "catalog"
    source = path / "part"
    source.write_bytes(b"Part A\x00\xff")
    other = path / "new"
    other.write_text("New revision", encoding="utf-8")

    def call(action, *args, success=True):
        p = subprocess.run([sys.argv[1], action, str(root), *map(str, args)], capture_output=True, text=True)
        if success and p.returncode:
            raise RuntimeError(p.stderr)
        return json.loads(p.stdout) if success else p.returncode

    call("init")
    child = call("checkin", "螺栓", 0, source, "original")
    assert call("checkin", "螺栓", 0, source, "original") == child
    assert call("checkin", "missingAssembly", 0, source, "", "missing", 1, 2, success=False) != 0
    call("checkin", "Assembly", 0, source, "assembly", "螺栓", 1, 4)
    baseline = call("release", "R1", "Assembly", 1)
    assert baseline["bom"][0]["quantity"] == 4 and len(baseline["parts"]) == 2
    with ThreadPoolExecutor(max_workers=2) as pool:
        codes = list(pool.map(lambda note: call("checkin", "螺栓", 1, other, note, success=False), ["B", "C"]))
    assert sorted(codes) == [0, 1]
    call("checkin", "Product", 0, other, "", "Assembly", 1, 1)
    assert call("where-used", "螺栓", 1)["references"] == [
        {"part": "Assembly", "revision": 1, "quantity": 4}
    ]
    assert call("where-used", "螺栓", 1, "--recursive")["references"] == [
        {"part": "Assembly", "revision": 1}, {"part": "Product", "revision": 1}
    ]
    assert call("where-used", "螺栓", 2)["references"] == []
    assert [item["revision"] for item in call("history", "螺栓")["revisions"]] == [1, 2]
    assert call("verify", "螺栓", 1)["sha256"] == child["sha256"]
    assert call("manifest", "R1") == baseline
    assert call("release", "R1", "螺栓", 2, success=False) != 0
    checkout = path / "readback"
    call("checkout", "螺栓", 1, checkout)
    assert checkout.read_bytes() == source.read_bytes()
    assert call("checkout", "螺栓", 2, checkout, success=False) != 0
    (root / "objects" / child["sha256"]).write_text("corrupt")
    assert call("verify", "螺栓", 1, success=False) != 0
    assert call("checkout", "螺栓", 1, path / "should-not-exist", success=False) != 0
    assert not (path / "should-not-exist").exists()
