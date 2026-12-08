"""Compatibility import for the independent civil building energy worker."""
import os as _os
from pathlib import Path as _Path
import runpy as _runpy

_platform_root = _Path(_os.environ.get(
    "PANAI_PLATFORM_SOURCE_DIR",
    str(_Path(__file__).resolve().parents[2] / "PanAI-Physical-World-Platform"),
))
_source = _platform_root / "platform/building-energy/building_thermal.py"
_module = _runpy.run_path(str(_source))
for _name, _value in _module.items():
    if not _name.startswith("_"):
        globals()[_name] = _value
