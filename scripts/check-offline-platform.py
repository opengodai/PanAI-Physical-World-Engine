#!/usr/bin/env python3
"""Check a relocated PanAI install without inheriting development environment settings."""
import argparse
import errno
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile


DISPATCHED_COMMANDS = {
    "advanced-cae", "fluid-structure", "casting-optimize", "serve",
    "cad", "casting", "casting-mesh", "casting-fill", "casting-study", "casting-feedback",
    "vdb", "project", "eda", "vcs", "hdl", "drop-cutter", "elasticity", "casting-thermal",
    "casting-calibrate", "fit-plane", "ifc", "ifc-preview", "mesh", "point-preview",
    "register", "usd-preview", "usd-assemble", "usd-brep", "simulate", "reconstruct",
}


def network_is_blocked():
    # An address from TEST-NET is used only to probe the sandbox policy.
    try:
        with socket.socket() as probe:
            probe.settimeout(1)
            probe.connect(("192.0.2.1", 443))
    except OSError as error:
        return error.errno in (errno.EACCES, errno.EPERM, errno.ENETUNREACH)
    return False


def verify_files(root):
    manifest = root / "FILES.sha256"
    if not manifest.is_file():
        return 0
    files = set()
    for row in manifest.read_text().splitlines():
        digest, name = row.split("  ", 1)
        path = root / name
        if not path.resolve(strict=True).is_relative_to(root) or path.is_symlink() or name in files:
            raise ValueError(f"Invalid manifest entry: {name}")
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                raise ValueError(f"Dependency checksum mismatch: {name}")
        files.add(name)
    return len(files)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runtime", type=lambda p: Path(p).resolve(strict=True))
    parser.add_argument("source", type=lambda p: Path(p).resolve(strict=True))
    parser.add_argument("--require-offline", action="store_true")
    args = parser.parse_args()
    offline = network_is_blocked()
    if args.require_offline and not offline:
        parser.error("Run in a network-disabled sandbox")
    launcher = args.runtime / "panai"
    outcomes = {}
    with tempfile.TemporaryDirectory(prefix="panai-offline-") as tmp:
        root = Path(tmp)
        home = root / "home"
        home.mkdir()
        env = {"HOME": str(home), "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8",
               "GIT_AUTHOR_NAME": "PanAI", "GIT_COMMITTER_NAME": "PanAI",
               "GIT_AUTHOR_EMAIL": "offline@example.invalid",
               "GIT_COMMITTER_EMAIL": "offline@example.invalid"}

        def invoke(label, *command, timeout=40):
            try:
                result = subprocess.run([launcher, *command], cwd=root, env=env, capture_output=True,
                                        text=True, timeout=timeout)
            except (OSError, subprocess.TimeoutExpired) as error:
                outcomes[label] = {"status": type(error).__name__}
                return ""
            outcomes[label] = {"exit": result.returncode}
            if result.returncode:
                outcomes[label]["diagnostic"] = (result.stderr or result.stdout)[-500:]
                return ""
            return result.stdout

        commands = invoke("command inventory", "commands")
        if commands:
            installed = json.loads(commands)
            outcomes["command inventory"]["commands"] = installed
            if set(installed) != DISPATCHED_COMMANDS or len(installed) != len(DISPATCHED_COMMANDS):
                outcomes["command inventory"]["exit"] = 1
        invoke("CAD", "cad", "box", "20", "10", "8", "part.step")
        invoke("point cloud", "point-preview", str(args.source / "formats/fixtures/sample.pcd"), "point.glb")
        invoke("USD", "usd-preview", str(args.source / "formats/fixtures/sample.usda"), "usd.glb")
        invoke("IFC preview", "ifc-preview", "opencascade", str(args.source / "formats/fixtures/baseplate.ifc"), "ifc.glb")
        invoke("PDM", "project", "init", "archive")
        (root / "git-test").mkdir()
        invoke("Git", "vcs", "init", "git-test")
        invoke("KiCad", "eda", "pcb-step", str(args.source / "eda/board.kicad_pcb"), "board.step")
        invoke("COLMAP import", "reconstruct", "--help")
        invoke("elasticity", "elasticity", str(args.source / "cae/bar.mesh"), "1", "2", "1000", "0",
               "10", "0", "0", "bar.gf", "cpu")
        invoke("mesh audit", "mesh", "inspect", str(args.source / "mesh/box.off"))
        invoke("CAM", "drop-cutter", "part.step", "2", "20", "10", "2", "paths.csv")
        invoke("volume", "vdb", "sphere", "5", "1", "sphere", "sphere.vdb")
        invoke("USD-BREP export", "usd-brep", "export", "part.step", "solid.usdc")
        invoke("USD assembly", "usd-assemble", "assembly.usda", "solid.usdc")
        invoke("USD-BREP import", "usd-brep", "import", "assembly.usda", "roundtrip.step")
        invoke("registration", "register", str(args.source / "formats/fixtures/translated.pcd"),
               str(args.source / "formats/fixtures/sample.pcd"), "1", "--device", "cpu")
        invoke("IFC authoring", "ifc", "new-column", "column.ifc", "sample", "200", "300", "3000")
        plan = json.loads((args.source / "casting/design-study.json").read_text())
        plan["casting"] = "part.step"
        plan["fill"]["durationS"] = 0.05
        plan["fill"].pop("foamBin", None)
        (root / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
        invoke("casting study", "casting-study", "plan.json", "cast", timeout=125)
        invoke("casting inspection", "casting-feedback", "reference",
               str(args.source / "casting/reference/production-ct.json"), "inspection")
        (root / "test.sv").write_text('module tb; initial begin $display("offline HDL"); $finish; end endmodule\n',
                                      encoding="utf-8")
        invoke("HDL", "hdl", "verilator", str(args.runtime / "tools/bin/verilator"),
               "tb", "hdl", "test.sv")
        for filename in ("part.step", "point.glb", "usd.glb", "ifc.glb", "board.step", "bar.gf",
                         "paths.csv", "sphere.vdb", "solid.usdc", "roundtrip.step", "column.ifc"):
            artifact = root / filename
            if not artifact.is_file() or not artifact.stat().st_size:
                outcomes[f"artifact {filename}"] = {"exit": 1}
    result = {"networkBlocked": offline, "filesVerified": verify_files(args.runtime), "samples": outcomes}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(any(sample.get("exit") != 0 for sample in outcomes.values()))


if __name__ == "__main__":
    raise SystemExit(main())
