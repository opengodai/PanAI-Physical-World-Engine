"""Compatibility import for the independent civil building energy worker."""
from pathlib import Path as _Path
import runpy as _runpy

_source = _Path(__file__).resolve().parents[1] / "platform/building-energy/building_thermal.py"
_module = _runpy.run_path(str(_source))
for _name, _value in _module.items():
    if not _name.startswith("_"):
        globals()[_name] = _value
