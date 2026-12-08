"""Compatibility entry point for the standalone civil building model tools."""
from pathlib import Path as _Path
import runpy as _runpy

_source = _Path(__file__).resolve().parents[1] / "platform/building-model-tools/building_energy_model.py"
if __name__ == "__main__":
    _runpy.run_path(str(_source), run_name="__main__")
else:
    _module = _runpy.run_path(str(_source))
    build_building = _module["build_building"]
    build_wall = _module["build_wall"]
    number = _module["number"]
