"""Regression of the civil building IFC-to-EnergyPlus preparation boundary.

Uses real IFC parsing and the existing job entry point. The external solver
call is deliberately stopped and is not counted as a native simulation.
"""
import copy
import hashlib
import json
import os
from pathlib import Path
import runpy
import sys
import tempfile


class ReachedSolverBoundary(Exception):
    pass


def stop_before_solver(weather_contents=None):
    if weather_contents is not None:
        raise AssertionError("The design-day fixture should not load a weather file")
    raise ReachedSolverBoundary()


def sha256(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


CASES = (
    ("building-thermal-example.json", 1, 6, 0),
    ("building-window-example.json", 1, 6, 1),
    ("building-operations-example.json", 1, 6, 1),
    ("building-heat-pump-example.json", 1, 6, 1),
)


def snapshot(module, fixtures):
    module = module.resolve()
    fixtures = fixtures.resolve()
    run = runpy.run_path(str(module))["run_job"]
    run.__globals__["execute_energyplus"] = stop_before_solver
    registry_key = "PANAI_BUILDING_THERMAL_REGISTRY"
    old_registry = os.environ.get(registry_key)
    os.environ[registry_key] = str(fixtures / "building-thermal-registry.json")
    previous = Path.cwd()
    results = {}
    try:
        for fixture, expected_zones, expected_surfaces, expected_windows in CASES:
            with tempfile.TemporaryDirectory() as directory:
                try:
                    os.chdir(directory)
                    request = fixtures / fixture
                    try:
                        run("building-thermal", "cpu", request)
                    except ReachedSolverBoundary:
                        pass
                    else:
                        raise AssertionError("Expected the external solver boundary")
                    native_path, mapping_path = Path("building.epJSON"), Path("building-ifc-mapping.json")
                    native = json.loads(native_path.read_text(encoding="utf-8"))
                    mapping = json.loads(mapping_path.read_text(encoding="utf-8"))
                    counts = (len(mapping["zones"]), len(mapping["surfaces"]), len(mapping.get("windows", [])))
                    if counts != (expected_zones, expected_surfaces, expected_windows):
                        raise AssertionError(f"Unexpected IFC geometry counts: {fixture}: {counts}")
                    if native["Version"]["Version"]["version_identifier"] != "26.2":
                        raise AssertionError("Unexpected EnergyPlus input format version")
                    if Path("building-loads.json").exists() or Path("eplusout.sql").exists():
                        raise AssertionError("Unexpected external solver artifact")
                    results[fixture] = {
                        "zones": counts[0],
                        "surfaces": counts[1],
                        "windows": counts[2],
                        "epjson_sha256": sha256(native_path),
                        "mapping_sha256": sha256(mapping_path),
                    }
                finally:
                    os.chdir(previous)
        case = json.loads((fixtures / "building-heat-pump-example.json").read_text(encoding="utf-8"))
        invalid = {
            "unknown_ifc_model": lambda job: job.update(modelId="missing"),
            "incorrect_ifc_checksum": lambda job: job.update(modelSha256="0" * 64),
            "unknown_heat_pump_equipment": lambda job: job["heatPumps"]["zones"].update(
                {job["zones"][0]["spaceGlobalId"]: "missing"}),
            "unknown_field": lambda job: job.update(invalid=True),
        }
        for label, mutate in invalid.items():
            with tempfile.TemporaryDirectory() as directory:
                try:
                    os.chdir(directory)
                    request = Path("request.json")
                    job = copy.deepcopy(case)
                    mutate(job)
                    request.write_text(json.dumps(job), encoding="utf-8")
                    try:
                        run("building-thermal", "cpu", request)
                    except ValueError:
                        if Path("building.epJSON").exists() or Path("building-ifc-mapping.json").exists():
                            raise AssertionError(f"Invalid config produced model artifacts: {label}")
                    else:
                        raise AssertionError(f"Invalid configuration accepted: {label}")
                finally:
                    os.chdir(previous)
        with tempfile.TemporaryDirectory() as directory:
            try:
                os.chdir(directory)
                request = Path("request.json")
                request.write_text('{"schemaVersion": 1, "schemaVersion": 1}', encoding="utf-8")
                try:
                    run("building-thermal", "cpu", request)
                except ValueError as error:
                    if "Duplicate field: schemaVersion" not in str(error) or Path("building.epJSON").exists():
                        raise AssertionError("Duplicate JSON property was not rejected at read time")
                else:
                    raise AssertionError("Duplicate JSON property was accepted")
            finally:
                os.chdir(previous)
        results["rejected"] = sorted([*invalid, "duplicate_json_field"])
        return results
    finally:
        if old_registry is None:
            os.environ.pop(registry_key, None)
        else:
            os.environ[registry_key] = old_registry


if __name__ == "__main__":
    observed = snapshot(Path(sys.argv[1]), Path(sys.argv[2]))
    if len(sys.argv) == 4:
        expected = json.loads(Path(sys.argv[3]).read_text(encoding="utf-8"))
        if observed != expected:
            raise AssertionError(f"IFC building preparation changed: {observed}")
    print(json.dumps(observed, indent=2))
