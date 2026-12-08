"""Compatibility entry point for the standalone civil building model tools."""
import os as _os
from pathlib import Path as _Path
import runpy as _runpy

_platform_root = _Path(_os.environ.get(
    "PANAI_PLATFORM_SOURCE_DIR",
    str(_Path(__file__).resolve().parents[2] / "PanAI-Physical-World-Platform"),
))
_source = _platform_root / "platform/building-model-tools/building_energy_model.py"
if __name__ == "__main__":
    _runpy.run_path(str(_source), run_name="__main__")
else:
    _module = _runpy.run_path(str(_source))
    build_building = _module["build_building"]
    build_wall = _module["build_wall"]
    number = _module["number"]
