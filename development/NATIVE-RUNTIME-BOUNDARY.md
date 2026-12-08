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
