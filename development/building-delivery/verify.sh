#!/usr/bin/env bash
# Reproduce independent civil building component and application deliveries.
set -euo pipefail
if [[ $# != 3 || $1 != /* || -e $1 || $2 != /* || ! -x $2 || -z $3 ]]; then
    echo "Usage: bash verify.sh /absolute/new/output-dir /absolute/python3 'IFC SDK prefixes'" >&2
    exit 2
fi
out=$1
python=$2
deps=$3
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd -P)
platform_root=$(cd -- "${PANAI_PLATFORM_SOURCE_DIR:-$root/../PanAI-Physical-World-Platform}" && pwd -P)
mkdir -- "$out"
bash "$root/native/building-sdk/verify-delivery.sh" "$out/sdk" "$deps"
bash "$platform_root/platform/building-model-tools/verify-delivery.sh" "$out/tools" "$python"
bash "$platform_root/platform/building-hvac/verify-delivery.sh" "$out/hvac" "$python"
bash "$platform_root/platform/building-energy/verify-delivery.sh" "$out/energy" "$python"
bash "$platform_root/platform/building-civil/verify-delivery.sh" "$out/civil-platform" "$python"
mkdir "$out/release"
for archive in \
    "$out/sdk/PanAI-BuildingSDK-0.8.7-source.tar.gz" \
    "$out/sdk/PanAI-BuildingSDK-0.8.7-cpp-sdk-linux-x86_64.tar.gz" \
    "$out/tools/PanAI-BuildingModelTools-0.8.7-source.tar.gz" \
    "$out/tools/PanAI-BuildingModelTools-0.8.7-platform-neutral.tar.gz" \
    "$out/hvac/PanAI-BuildingHVAC-0.8.7-source.tar.gz" \
    "$out/hvac/PanAI-BuildingHVAC-0.8.7-platform-neutral.tar.gz" \
    "$out/energy/PanAI-BuildingEnergy-0.8.7-source.tar.gz" \
    "$out/energy/PanAI-BuildingEnergy-0.8.7-platform-neutral.tar.gz" \
    "$out/civil-platform/PanAI-CivilBuildingPlatform-0.8.7-source.tar.gz" \
    "$out/civil-platform/PanAI-CivilBuildingPlatform-0.8.7-platform-neutral.tar.gz"; do
    cp -- "$archive" "$out/release/"
done
(cd "$out/release" && sha256sum *.tar.gz > SHA256SUMS && sha256sum -c SHA256SUMS)
