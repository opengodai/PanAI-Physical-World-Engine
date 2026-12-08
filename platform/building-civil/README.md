# Independent civil building application platform

This source and installation delivery unifies three existing civil building
application components: building model input tools, HVAC replay, and the
IFC-to-EnergyPlus preparation worker. It does not configure the general
engine, and it does not require a C++ compiler for its Python application
installation.

The existing Python dependency versions checked for IFC preparation are in
`platform/building-energy/requirements-tested.txt`. No packages are bundled
or installed automatically. The original native engine and the independent
building C++ SDK are separate projects. External load calculation still
requires an existing EnergyPlus 26.2 executable and building registry.

From the extracted source root, using the existing Python environment:

```sh
cmake -S platform/building-civil -B build-civil-platform \
  -DPython3_EXECUTABLE="$(command -v python3)"
ctest --test-dir build-civil-platform --output-on-failure
cmake --install build-civil-platform --prefix "$PWD/build-civil-platform/install"
```

The component install rules share the exact canonical HVAC module and
existing building examples; the aggregate install retains the historical
application filenames. All three component regressions are executed both
from the standalone source and from a fresh extraction of the aggregate
installation archive.

Reproduce the source and installation archives on Linux with:

```sh
bash platform/building-civil/verify-delivery.sh \
  "$PWD/build-civil-platform-delivery" "$(command -v python3)"
```

The output directory must be new. No general engine code or third-party
binary libraries are included. The IFC tests read actual repository building
fixtures and stop before the solver call. This is a civil building subset,
not a split or release of the entire general-purpose platform.
