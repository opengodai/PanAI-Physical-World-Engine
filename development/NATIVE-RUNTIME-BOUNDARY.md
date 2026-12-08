# Native/runtime boundary — civil thermal component

This is an incremental source-layout change, not a new release or a complete repository split. The stable v0.8.6 interface remains the baseline.

The building thermal exchange and network implementation now lives in `native/thermal/`, including its public C header, optional CUDA implementation, independent CMake project, SDK export and smoke test. Existing root builds still use `PanAI::ThermalExchange`, the existing installed header and library names. The root source-tree header forwards to the canonical native header. No thermal solver algorithm changed.

## Independent SDK

From the repository root:

```sh
cmake -S native/thermal -B build-native-split/standalone \
  -DCMAKE_BUILD_TYPE=Release -DPANAI_BUILD_THERMAL_CUDA=OFF
cmake --build build-native-split/standalone
ctest --test-dir build-native-split/standalone --output-on-failure
cmake --install build-native-split/standalone --prefix "$PWD/build-native-split/sdk"
```

A downstream CMake project can consume this SDK using
`find_package(PanAIThermalExchange 0.8.6 EXACT CONFIG REQUIRED)` and
`target_link_libraries(consumer PRIVATE PanAI::ThermalExchange)`.
Set `CMAKE_PREFIX_PATH` to the SDK installation directory. The project has no Python build dependency. The native folder alone is sufficient to configure and build it.

CUDA is optional: enable `PANAI_BUILD_THERMAL_CUDA` and supply a locally compatible CUDA compiler and architecture. The smoke test checks the native CPU and CUDA heat exchange outputs when CUDA is enabled.

## Separate runtime consumer

```sh
cmake -S . -B build-native-split/external-runtime \
  -DPANAI_BUILD_THERMAL_EXCHANGE=OFF \
  -DPANAI_BUILD_THERMAL_CUDA=OFF \
  -DPANAI_THERMAL_SDK_ROOT="$PWD/build-native-split/sdk"
cmake --build build-native-split/external-runtime
ctest --test-dir build-native-split/external-runtime --output-on-failure
cmake --install build-native-split/external-runtime --prefix "$PWD/build-native-split/external-installed-runtime"
```

The runtime requires an exact-version SDK, copies its binary rather than recompiling it, and rejects missing SDKs instead of falling back to another installation. The external mode is a runtime consumer; obtain the thermal developer SDK from the standalone installation. CPU external mode has been tested; external CUDA mode and a full cross-repository release have not been accepted.

Keep the standalone and root project versions aligned when releasing. The next repository-level decision requires independent verification of the remaining civilian modules and shared interfaces; this change does not authorize removing the original project or rewriting its history.

## Independent building IFC document SDK

The existing native IFC document editor can now be built without the root engine
or the Python platform. It uses the pinned IfcOpenShell 0.9.0 SDK and its native
dependencies. No document-editing behavior changed.

Set `IFC_DEPS` to the semicolon-separated installation prefixes of the existing
IfcOpenShell, Boost, Eigen and OpenCASCADE SDKs:

```sh
cmake -S ifc -B build-native-split/ifc-standalone \
  -DCMAKE_BUILD_TYPE=Release -DCMAKE_PREFIX_PATH="$IFC_DEPS"
cmake --build build-native-split/ifc-standalone
ctest --test-dir build-native-split/ifc-standalone --output-on-failure
cmake --install build-native-split/ifc-standalone --prefix "$PWD/build-native-split/ifc-sdk"
cmake -S ifc/tests/sdk-consumer -B build-native-split/ifc-consumer \
  -DCMAKE_PREFIX_PATH="$PWD/build-native-split/ifc-sdk;$IFC_DEPS"
cmake --build build-native-split/ifc-consumer
build-native-split/ifc-consumer/consumer formats/fixtures/baseplate.ifc
```

The consumer uses `find_package(PanAIIfcDocument 0.8.6 EXACT CONFIG REQUIRED)`
and `PanAI::IfcDocument`. An independent source snapshot needs only the `ifc/`
folder, `include/panai/staged-file.hpp`, and `formats/fixtures/baseplate.ifc`
in their relative locations; alternate locations can be supplied with the
`PANAI_IFC_SHARED_INCLUDE_DIR` and `PANAI_IFC_TEST_FIXTURE` cache variables.
The installed standalone CLI references its external native dependency libraries;
it is not an offline redistributable runtime bundle. Existing integrated
root builds continue to export the original IFC component.

### Standalone IFC source delivery

Create a bounded source archive (no other engine modules or third-party binaries):

```sh
cmake -DOUTPUT="$PWD/build-native-split/ifc-source.tar.gz" -P ifc/package-source.cmake
```

The packager refuses to replace an existing archive and prints its SHA256.
The archive contains the native source, SDK consumer, building fixture, shared
header and license notices. Extract it into an empty directory and use the
standalone build commands above with the same external SDK prerequisites.
A fresh extraction, build, native save/reopen test, installation prefix move,
and independent consumer and CLI readback were verified. The external native
dependencies remained installed at their original locations; this is not a
second-machine or offline dependency recovery acceptance.

## Standalone building SDK co-installation

The CPU building heat component and native IFC document editor can now be
configured and installed together using `native/building-sdk/`, without
configuring the repository root or the application runtime.
`find_package(PanAIBuildingSDK 0.8.6 EXACT CONFIG REQUIRED)` resolves the two
existing native SDK targets. They remain separate libraries; no new coupled
solver is introduced.

The [building SDK instructions](../native/building-sdk/README.md) provide a
single-command Linux x86_64 source archive, isolated build, C++ SDK tarball,
installed-consumer and relocated CLI verification workflow. It also rejects
missing co-installed packages, mismatched versions and an existing delivery
directory instead of replacing it. The delivered source scope is CPU building
components only. External native SDKs are required and are not included;
cross-device and fully offline dependency deployment remain unverified.
The original repository layout and stable engine release remain intact.

## Independent civil building application input tools

The existing building wall, thermal bridge and room-energy model producers
now have their canonical source in `platform/building-model-tools/`.
All three implementations remain byte-identical to their former source
locations. The old `physical-ai/` Python entry points forward to the new
application directory, and the existing root install generates the same
runtime filenames using the canonical implementations.

The [standalone model tools](https://github.com/opengodai/PanAI-Physical-World-Platform/blob/main/platform/building-model-tools/README.md) can
be packaged and installed without the root engine or a native compiler.
They require only Python 3.11+ standard library; the tools do not execute a
solver. The isolated source and platform-neutral install archives, legacy
entry points, and original three building integration regressions were
verified. This is one civil application boundary, not a complete migration
of the general platform to a second repository.

## Independent civil building HVAC replay

The existing civil building heat-pump replay now has its canonical source in
`platform/building-hvac/`. It no longer imports the general world module:
the two basic record/number checks are local with the previous behavior.
The existing replay equations, bounds, artifact filenames, worker filename and
call contract are unchanged. The original source path is a compatibility import.

The [HVAC delivery workflow](https://github.com/opengodai/PanAI-Physical-World-Platform/blob/main/platform/building-hvac/README.md) verifies
the isolated module without third-party Python packages or the engine source,
using the pre-migration synthetic office-building reference. It covers two
24-hour replays, six output-file SHA256 values, both summaries, and five
invalid configurations. The root CTest also checks the configured worker.
This does not independently validate the external IFC/EnergyPlus simulation
that supplies hourly loads.

The [combined civil component delivery](building-delivery/README.md) now
produces six independent source/installation archives, including HVAC.

## Independent civil building IFC energy application and aggregate platform

The existing IFC-building energy worker now has its canonical source in
`platform/building-energy/`. Its three basic input validators no longer
load the general world module. The original geometry adaptation, EnergyPlus
worker contract and HVAC replay processing are unchanged. The source and
installed worker resolve the existing independent HVAC module explicitly.

The [IFC preparation acceptance](https://github.com/opengodai/PanAI-Physical-World-Platform/blob/main/platform/building-energy/README.md)
reads real IFC fixtures using the existing Python dependencies and executes
four design-day variants up to the external solver boundary. All eight
generated epJSON and mapping artifact hashes match the pre-migration
reference, five invalid inputs are rejected, and the selected existing
Python dependency versions are recorded. No EnergyPlus run is claimed.

The [civil building application platform](https://github.com/opengodai/PanAI-Physical-World-Platform/blob/main/platform/building-civil/README.md)
provides one independent source and installation entry point for the three
application modules. Its isolated source, aggregate installation and
independent extracted installation tests pass. The [combined delivery
workflow](building-delivery/README.md) now produces ten archives, including
the aggregate building application and the separate native C++ SDK.

The independent Git snapshot helper verifies selected source content
against a committed upstream revision, creates and independently tests two
local project bundles. It preserves the original upstream repository and
does not create remote repositories or include its broader history.

## Building application source ownership

The five building application scripts and their independent tests and delivery
scripts now live in the adjacent PanAI-Physical-World-Platform checkout.
Engine uses `PANAI_PLATFORM_SOURCE_DIR` for its integrated configuration.
The historical Python entry points accept the same path through the environment.
The original building fixtures remain in Engine for its integration regressions.

### Migrated application source lock

Engine verifies the migrated civil application files against
`cmake/PlatformApplications.sha256` during physical-ai configuration.
The verified Platform revision is `6a43c969df2d4289260746decde1a3b4673af866`.
The lock applies to file contents, so a clean exported source directory
or another checkout with the same contents is accepted.
Active development of these files can explicitly configure
`-DPANAI_VERIFY_PLATFORM_APPLICATIONS=OFF`; release acceptance should
regenerate the lock from the independently tested Platform revision.
