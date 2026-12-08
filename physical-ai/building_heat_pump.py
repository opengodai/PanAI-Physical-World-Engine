"""Compatibility import for the independent civil building HVAC replay."""
from pathlib import Path as _Path
import runpy as _runpy

_source = _Path(__file__).resolve().parents[1] / "platform/building-hvac/building_heat_pump.py"
_module = _runpy.run_path(str(_source))
for _name in ("record", "scalar", "METRICS", "performance_curve", "heat_pump_config",
              "power_schedule", "performance_at", "heat_pump_hour",
              "limit_heat_pump_bus", "write_heat_pump_results"):
    globals()[_name] = _module[_name]
