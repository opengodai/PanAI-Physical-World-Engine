"""Run existing civil building design-day fixtures with an actual EnergyPlus 26.2 executable."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("module", type=Path)
    parser.add_argument("fixtures", type=Path)
    parser.add_argument("energyplus", type=Path)
    parser.add_argument("--weather", type=Path)
    args = parser.parse_args()
    fixtures = args.fixtures.resolve(strict=True)
    os.environ["PANAI_ENERGYPLUS_EXECUTABLE"] = str(args.energyplus.resolve(strict=True))
    os.environ["PANAI_BUILDING_THERMAL_REGISTRY"] = str(fixtures / "building-thermal-registry.json")
    run = runpy.run_path(str(args.module.resolve(strict=True)))["run_job"]
    cwd = Path.cwd()
    records = {}
    for case in ("building-thermal-example.json", "building-window-example.json",
                 "building-operations-example.json", "building-heat-pump-example.json"):
        with tempfile.TemporaryDirectory() as directory:
            try:
                os.chdir(directory)
                result = run("building-thermal", "cpu", fixtures / case)
                if result["hourlyRowCount"] != 48 or not Path("eplusout.sql").is_file():
                    raise AssertionError(f"Native design-day output incomplete: {case}")
                records[case] = {key: result[key] for key in
                                 ("energyPlusVersion", "zoneCount", "surfaceCount", "hourlyRowCount")}
            finally:
                os.chdir(cwd)
    if args.weather:
        weather = args.weather.resolve(strict=True)
        digest = hashlib.sha256(weather.read_bytes()).hexdigest()
        if digest != "65041e11615dac66cfac8b2e3f83ea0297f42f20fc90ef3723a8241153a62e0b":
            raise ValueError("Annual weather fixture checksum mismatch")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            registry = json.loads((fixtures / "building-thermal-registry.json").read_text())
            for item in registry.values():
                shutil.copy2(fixtures / item["file"], root / item["file"])
            shutil.copy2(weather, root / weather.name)
            registry["golden-tmy3"] = {"file": weather.name, "sha256": digest}
            (root / "registry.json").write_text(json.dumps(registry))
            os.environ["PANAI_BUILDING_THERMAL_REGISTRY"] = str(root / "registry.json")
            try:
                os.chdir(root)
                result = run("building-thermal", "cpu", fixtures / "building-annual-example.json")
                if result["hourlyRowCount"] != 8760 or not Path("eplusout.sql").is_file():
                    raise AssertionError("Native annual output incomplete")
                records["building-annual-example.json"] = {
                    key: result[key] for key in ("energyPlusVersion", "zoneCount", "surfaceCount", "hourlyRowCount")}
            finally:
                os.chdir(cwd)
    print(json.dumps(records, indent=2))


if __name__ == "__main__":
    main()
