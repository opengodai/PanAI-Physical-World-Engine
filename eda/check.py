"""Exercise the native KiCad command line through the engine adapter."""
import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

tool, fixtures, *engine = sys.argv[1:]
fixtures = Path(fixtures)
with tempfile.TemporaryDirectory(dir=".") as folder:
    output = Path(folder)
    board = fixtures / "board.kicad_pcb"
    schematic = fixtures / "logic.kicad_sch"

    def invoke(action, source, name, statuses=(0,)):
        target = output / name
        command = [*engine, "eda"] if engine else [tool]
        result = subprocess.run([*command, action, source, target], capture_output=True, text=True, timeout=25)
        if result.returncode not in statuses:
            raise RuntimeError(f"{action} ({result.returncode}): {result.stderr}")
        return result, target

    for action, source, name in (("pcb-drc", board, "drc.json"), ("sch-erc", schematic, "erc.json")):
        result, path = invoke(action, source, name)
        assert json.loads(result.stdout)["ruleViolations"] is False
        assert isinstance(json.loads(path.read_text()), dict)
    _, step = invoke("pcb-step", board, "board.step")
    content = step.read_bytes()
    assert content.startswith(b"ISO-10303-21;") and b"MANIFOLD_SOLID_BREP" in content
    invoke("pcb-step", board, "board.step", (65,))
    assert step.read_bytes() == content
    _, bom = invoke("sch-bom", schematic, "bom.csv")
    with bom.open(newline="") as stream:
        rows = list(csv.reader(stream))
        assert {row[0] for row in rows[1:]} == {"R1","R2"}
    _, netlist = invoke("sch-netlist", schematic, "connections.xml")
    nodes = ET.parse(netlist).findall(".//net[@name='/SENSE']/node")
    assert {(n.get("ref"), n.get("pin")) for n in nodes} == {("R1","2"),("R2","1")}

    invalid = output / "invalid.kicad_pcb"
    invalid.write_text("Invalid KiCad file")
    invoke("pcb-step", invalid, "invalid.step", (65,))
    assert not (output / "invalid.step").exists()
    open_board = output / "no-outline.kicad_pcb"
    open_board.write_text(board.read_text().split("  (gr_rect", 1)[0] + ")\n")
    violation, report = invoke("pcb-drc", open_board, "no-outline.json", (5,))
    assert json.loads(violation.stdout)["ruleViolations"] is True
    assert json.loads(report.read_text())["violations"]

    if engine:
        archive = output / "pdm"

        def project(action, *args):
            result = subprocess.run([*engine, "project", action, archive, *args],
                                    check=True, capture_output=True, text=True, timeout=15)
            return json.loads(result.stdout)

        project("init")
        project("checkin", "PCB", "0", board, "Original KiCad board")
        project("checkin", "PCB-envelope", "0", step, "Derived STEP", "PCB", "1", "1")
        manifest = project("release", "board-design", "PCB-envelope", "1")
        assert len(manifest["parts"]) == 2
        assert project("where-used", "PCB", "1")["references"][0]["part"] == "PCB-envelope"
