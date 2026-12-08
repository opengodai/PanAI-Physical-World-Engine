# Civil building IFC energy application

This independent application retains the existing civil IFC space-boundary
translation and EnergyPlus 26.2 worker interface. It uses the native building
IFC data from the supplied fixture or a registry-resolved building project,
and the existing HVAC replay when configured. The general world module is
no longer imported just to validate building input.

The three basic record/number/duplicate-key checks retain their old behavior.
The actual building geometry, construction, HVAC replay and external solver
equations remain unchanged. The installed filenames
`physical_ai_building_thermal.py` and `physical_ai_building_heat_pump.py`
retain the existing caller contract. The heat-pump file is installed from its
canonical building HVAC component, not copied into a second source location.

## Requirements and verification

Use an existing Python 3.11+ environment with the packages listed in
`requirements-tested.txt`. The file records the exact versions observed in
the original IFC preparation acceptance, including the ordinary transitive
Python requirements. These are not bundled or automatically installed.

```sh
cmake -S platform/building-energy -B build-building-energy \
  -DPython3_EXECUTABLE="$(command -v python3)"
ctest --test-dir build-building-energy --output-on-failure
cmake --install build-building-energy --prefix "$PWD/build-building-energy/install"
```

The regression imports the existing IfcOpenShell Python library and reads the
two supplied civil IFC fixtures. It runs the original worker entry point up
to the external EnergyPlus invocation, and compares the resulting epJSON and
IFC mapping artifacts with the pre-migration hashes. It covers four design-day
input cases (basic, window, operating schedules, and heat-pump configuration)
and five invalid requests. It normalizes only platform-specific line endings.

The test deliberately stops at the solver invocation; a successful test
does **not** mean EnergyPlus has run or the loads have been computed.
Actual building load generation requires an existing compatible EnergyPlus
26.2 executable and the original registry environment bindings
(`PANAI_ENERGYPLUS_EXECUTABLE` and `PANAI_BUILDING_THERMAL_REGISTRY`).
The annual fixture additionally requires a registered weather file not
included in these archives.

## Independent delivery

From the source tree, use the one-command archive verifier on Linux:

```sh
bash platform/building-energy/verify-delivery.sh \
  "$PWD/build-building-energy-delivery" "$(command -v python3)"
```

It builds a bounded source archive, tests a fresh extraction, installs and
packages the Python application, then checks a separate extraction of that
installation archive using the same existing Python dependencies. It
refuses an existing output directory. No third-party binaries are bundled;
offline dependency recovery and a second-computer test are separate.
