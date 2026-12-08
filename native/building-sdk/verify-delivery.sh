#!/usr/bin/env bash
# Build and verify the civil building SDK from an isolated source archive.
set -euo pipefail
export LC_ALL=C
if [[ $# != 2 || $1 != /* || -e $1 || -z $2 ]]; then
    echo "Usage: bash verify-delivery.sh /absolute/new/output-dir 'IFC SDK prefixes'" >&2
    exit 2
fi
if [[ $(uname -s) != Linux || $(uname -m) != x86_64 ]]; then
    echo "This delivery workflow has been validated for Linux x86_64 only." >&2
    exit 2
fi
out=$1
deps=$2
script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
mkdir -- "$out"
source_archive=PanAI-BuildingSDK-0.8.7-source.tar.gz
sdk_archive=PanAI-BuildingSDK-0.8.7-cpp-sdk-linux-x86_64.tar.gz
cmake -DOUTPUT="$out/$source_archive" -P "$script_dir/package-source.cmake"
mkdir "$out/source"
(cd "$out/source" && cmake -E tar xzf "$out/$source_archive")
source_dir="$out/source/native/building-sdk"
fixture="$out/source/formats/fixtures/baseplate.ifc"
cmake -S "$source_dir" -B "$out/build" -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_PREFIX_PATH="$deps" -DCMAKE_DISABLE_FIND_PACKAGE_Python3=TRUE
cmake --build "$out/build" --parallel 4
ctest --test-dir "$out/build" --output-on-failure
cmake --install "$out/build" --prefix "$out/package-sdk" --component EngineSDK
(cd "$out/package-sdk" && cmake -E tar czf "$out/$sdk_archive" --format=gnutar lib include share)
mkdir "$out/extracted-sdk"
(cd "$out/extracted-sdk" && cmake -E tar xzf "$out/$sdk_archive")
cmake -S "$source_dir/tests/consumer" -B "$out/consumer" \
    -DCMAKE_PREFIX_PATH="$out/extracted-sdk;$deps" -DIFC_FIXTURE="$fixture"
cmake --build "$out/consumer" --parallel 4
ctest --test-dir "$out/consumer" --output-on-failure

# The runtime install uses the caller's external libraries, not the SDK archive.
cmake --install "$out/build" --prefix "$out/runtime" --component EngineRuntime
mv "$out/runtime" "$out/relocated-runtime"
test "$("$out/relocated-runtime/bin/panai-ifc" get "$fixture" 1X1ISE3QnCawsG4Ggpzec4 Name)" = "Q355 BP500"

# Missing co-installed dependency and incompatible package version must fail.
mkdir -p "$out/incomplete-sdk/lib/cmake" "$out/version-probe"
cp -a "$out/extracted-sdk/lib/cmake/PanAIBuildingSDK" "$out/incomplete-sdk/lib/cmake/"
if cmake -S "$source_dir/tests/consumer" -B "$out/incomplete-consumer" \
    -DCMAKE_PREFIX_PATH="$out/incomplete-sdk;$deps" -DIFC_FIXTURE="$fixture" \
    >"$out/incomplete-consumer.log" 2>&1; then
    echo "Unexpected acceptance of an incomplete SDK" >&2
    exit 1
fi
grep -q 'PanAIThermalExchangeConfig.cmake' "$out/incomplete-consumer.log"
cat >"$out/version-probe/CMakeLists.txt" <<'EOF'
cmake_minimum_required(VERSION 3.24)
project(VersionProbe LANGUAGES CXX)
find_package(PanAIBuildingSDK 0.8.8 EXACT CONFIG REQUIRED)
EOF
if cmake -S "$out/version-probe" -B "$out/wrong-version" \
    -DCMAKE_PREFIX_PATH="$out/extracted-sdk;$deps" >"$out/wrong-version.log" 2>&1; then
    echo "Unexpected acceptance of an incompatible SDK version" >&2
    exit 1
fi
grep -q 'exactly matches requested version "0.8.8"' "$out/wrong-version.log"
(cd "$out" && sha256sum "$source_archive" "$sdk_archive" > SHA256SUMS && sha256sum -c SHA256SUMS)
