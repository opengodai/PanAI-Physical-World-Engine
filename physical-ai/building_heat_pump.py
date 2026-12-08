"""Compatibility import for the independent civil building HVAC replay."""
import os as _os
from pathlib import Path as _Path
import runpy as _runpy

_platform_root = _Path(_os.environ.get(
    "PANAI_PLATFORM_SOURCE_DIR",
    str(_Path(__file__).resolve().parents[2] / "PanAI-Physical-World-Platform"),
))
_source = _platform_root / "platform/building-hvac/building_heat_pump.py"
_module = _runpy.run_path(str(_source))
for _name in ("record", "scalar", "METRICS", "performance_curve", "heat_pump_config",
              "power_schedule", "performance_at", "heat_pump_hour",
              "limit_heat_pump_bus", "write_heat_pump_results"):
    globals()[_name] = _module[_name]
