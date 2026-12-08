"""Regression of the existing civil office heat-pump replay interface."""
import copy
import csv
import hashlib
import json
import os
from pathlib import Path
import runpy
import sys
import tempfile


def digest(data):
    return hashlib.sha256(data).hexdigest()


def snapshot(module_path, fixture_path):
    replay = runpy.run_path(str(module_path.resolve()))
    fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
    config = fixture["heatPumps"]
    zones = {row["spaceGlobalId"]: row for row in fixture["zones"]}
    day_names = {row["id"].upper(): row for row in fixture["designDays"]}
    uid = next(iter(zones))
    results = {}
    for name, params in (("summer", copy.deepcopy(config)), ("summer_with_existing_cap", copy.deepcopy(config))):
        if name.endswith("cap"):
            params["powerLimits"] = [{"hours": 2, "capW": 250.}, {"hours": 2, "capW": 100.}]
        devices, window = replay["heat_pump_config"](params, zones, None, day_names)
        hourly = [
            ("SUMMER", ("SUMMER", hour), [(uid, 30., 0., float(200 + 20 * hour), 180.)])
            for hour in range(1, 25)
        ]
        previous = Path.cwd()
        with tempfile.TemporaryDirectory() as directory:
            try:
                os.chdir(directory)
                summary, files = replay["write_heat_pump_results"](
                    devices, window, fixture["buildingId"], None, hourly, 24,
                    ("designDay", "endingHourLocal"))
                with Path("building-hourly-heat-pump.csv").open(newline="", encoding="utf-8") as stream:
                    if len(list(csv.DictReader(stream))) != 24:
                        raise AssertionError("Expected 24 civil building hourly rows")
                if len(summary) != 1 or summary[0]["designDay"] != "SUMMER":
                    raise AssertionError("Incorrect building design-day identity")
                results[name] = {
                    "summary_sha256": digest(json.dumps(summary, sort_keys=True, allow_nan=False).encode()),
                    "output_sha256": {file: digest(Path(file).read_bytes()) for file in files},
                    "hourly_rows": 24,
                }
            finally:
                os.chdir(previous)
    invalid = {
        "unknown_zone_equipment": lambda case: case["zones"].update({uid: "missing"}),
        "extra_field": lambda case: case.update(unexpected=True),
        "non_finite_cop": lambda case: case["equipment"]["reference-unit"]["heating"][0].update(cop=float("nan")),
        "boolean_cop": lambda case: case["equipment"]["reference-unit"]["heating"][0].update(cop=True),
        "unknown_day": lambda case: case["electricalWindow"].update(designDay="missing"),
    }
    for name, mutate in invalid.items():
        case = copy.deepcopy(config)
        mutate(case)
        try:
            replay["heat_pump_config"](case, zones, None, day_names)
        except ValueError:
            continue
        raise AssertionError(f"Invalid building configuration accepted: {name}")
    results["rejected"] = sorted(invalid)
    return results


if __name__ == "__main__":
    observed = snapshot(Path(sys.argv[1]), Path(sys.argv[2]))
    if len(sys.argv) == 4:
        expected = json.loads(Path(sys.argv[3]).read_text(encoding="utf-8"))
        if observed != expected:
            raise AssertionError(f"Heat-pump regression changed: {observed}")
    print(json.dumps(observed, indent=2))
