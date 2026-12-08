# Civil building HVAC replay

Independent application module for the existing building heat-pump replay.
It consumes civil building hourly heating and cooling demand and preserves the
previous model and artifact formats. It is not a general-purpose simulator,
does not calculate the building loads itself, and does not include IFC/EnergyPlus.
Only the two existing basic field/number checks were moved into the module;
the generic world module is no longer loaded to validate building data.

Python 3.11+ standard library and CMake 3.24+ for installation/testing:

```sh
cmake -S platform/building-hvac -B build-hvac
ctest --test-dir build-hvac --output-on-failure
cmake --install build-hvac --prefix "$PWD/build-hvac/install"
```

The installed module remains named `physical_ai_building_heat_pump.py`;
the original engine-side filename and calling contract are retained.
The original office-building example is installed with the module.
The standalone regression replays two synthetic summer office days
(24 hourly rows each) and compares existing output-artifact hashes and
validation rejections with a pre-migration snapshot. These are development
fixtures, not measured performance or calibrated equipment data.

For an isolated source and platform-neutral installation archive, run from
the repository root (output directory must be new):

```sh
bash platform/building-hvac/verify-delivery.sh "$PWD/build-hvac-delivery" "$(command -v python3)"
```

The test runs with Python site packages disabled and uses only the civil
building example and the HVAC module. It does not need the original engine
source directory, general world validation code, or an EnergyPlus runtime.
