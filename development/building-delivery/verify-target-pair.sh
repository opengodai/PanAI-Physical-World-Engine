#!/usr/bin/env bash
# Verify the independent native building SDK and migrated civilian applications.
set -euo pipefail
if [[ $# != 7 || $1 != /* || -e $1 || $2 != /* || ! -d $2 ]]; then
    echo "Usage: bash verify-target-pair.sh /new-output /platform-checkout 'IFC SDK prefixes' /python /coolprop-python /energyplus /weather.epw" >&2
    exit 2
fi
out=$1
platform=$(cd -- "$2" && pwd -P)
deps=$3
python=$4
textile_python=$5
energyplus=$6
weather=$7
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd -P)
if [[ -n $(git -C "$root" status --porcelain) || -n $(git -C "$platform" status --porcelain) ]]; then
    echo "Both source checkouts must be committed before delivery." >&2
    exit 1
fi
(cd "$platform" && sha256sum -c "$root/cmake/PlatformApplications.sha256")
mkdir -- "$out"
bash "$root/native/building-sdk/verify-delivery.sh" "$out/sdk" "$deps"
bash "$platform/scripts/verify-migration-delivery.sh" "$out/platform" "$python" "$textile_python" "$energyplus" "$weather"
mkdir "$out/delivery"
for asset in "$out/sdk/PanAI-BuildingSDK-0.8.7-source.tar.gz" \
    "$out/sdk/PanAI-BuildingSDK-0.8.7-cpp-sdk-linux-x86_64.tar.gz" \
    "$out/platform/PanAI-Physical-World-Platform-0.8.7-migration-source.tar.gz" \
    "$out/platform/PanAI-Physical-World-Platform-0.8.7-migration.tar.gz" \
    "$out/platform/native-energyplus.json"; do
    cp -- "$asset" "$out/delivery/"
done
git -C "$root" rev-parse HEAD > "$out/delivery/ENGINE-SOURCE-COMMIT"
git -C "$platform" rev-parse HEAD > "$out/delivery/PLATFORM-SOURCE-COMMIT"
(cd "$out/delivery" && sha256sum *.tar.gz native-energyplus.json ENGINE-SOURCE-COMMIT PLATFORM-SOURCE-COMMIT > SHA256SUMS && sha256sum -c SHA256SUMS)
