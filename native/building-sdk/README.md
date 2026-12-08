# Building SDK

Independent C++ SDK for building IFC document editing and CPU heat calculations.
This entry point does not build the general platform, and the two libraries
remain separate: this is an installation interface, not a coupled solver.

Requirements: CMake 3.24+, a compatible C++17 toolchain, IfcOpenShell 0.9.0
with IFC4 support, and its native dependencies (Boost, Eigen and OpenCASCADE).
Point `IFC_DEPS` at the semicolon-separated existing SDK prefixes.

From the source root (including when extracted from the source archive):

```sh
cmake -S native/building-sdk -B build-building-sdk -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_PREFIX_PATH="$IFC_DEPS"
cmake --build build-building-sdk
ctest --test-dir build-building-sdk --output-on-failure
cmake --install build-building-sdk --prefix "$PWD/build-building-sdk/install" --component EngineSDK
cmake -S native/building-sdk/tests/consumer -B build-building-sdk/consumer \
  -DCMAKE_PREFIX_PATH="$PWD/build-building-sdk/install;$IFC_DEPS" \
  -DIFC_FIXTURE="$PWD/formats/fixtures/baseplate.ifc"
cmake --build build-building-sdk/consumer
ctest --test-dir build-building-sdk/consumer --output-on-failure
```

Downstream CMake programs can use:

```cmake
find_package(PanAIBuildingSDK 0.8.6 EXACT CONFIG REQUIRED)
target_link_libraries(my_building_application PRIVATE PanAI::IfcDocument PanAI::ThermalExchange)
```

The separate `EngineRuntime` install component includes the native IFC CLI.
The installed CLI uses the existing external dependency locations. The SDK archive
does not include third-party binaries or supply a complete offline deployment.

To create a source archive without bundling any third-party binaries:

```sh
cmake -DOUTPUT="$PWD/building-sdk-source.tar.gz" -P native/building-sdk/package-source.cmake
```

The archive includes the CPU sources required for this building SDK entry
point, not the general engine or the optional CUDA backend. The packaging
script will not overwrite an existing file. The license and third-party
notices accompany both source and SDK deliveries.

For Linux x86_64, the full isolated source/SDK archive and package acceptance
workflow can also be run in a single command. The output directory must not
already exist:

```sh
bash native/building-sdk/verify-delivery.sh "$PWD/build-building-sdk-delivery" "$IFC_DEPS"
```

This produces source and C++ SDK archives and `SHA256SUMS`, executes the
native and independently installed consumer tests, checks the relocated CLI,
and rejects incomplete or incompatible SDK installations. It does not bundle
the external native dependencies, or validate deployment on a second computer.
