#!/usr/bin/env bash
# Standalone civil building application source/install co-delivery.
set -euo pipefail
if [[ $# != 2 || $1 != /* || -e $1 || $2 != /* || ! -x $2 ]]; then
    echo "Usage: bash verify-delivery.sh /absolute/new/output-dir /absolute/python3" >&2
    exit 2
fi
out=$1
python=$2
script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
mkdir -- "$out"
source_archive=PanAI-CivilBuildingPlatform-0.8.7-source.tar.gz
runtime_archive=PanAI-CivilBuildingPlatform-0.8.7-platform-neutral.tar.gz
cmake -DOUTPUT="$out/$source_archive" -P "$script_dir/package-source.cmake"
mkdir "$out/source"
(cd "$out/source" && cmake -E tar xzf "$out/$source_archive")
source_dir="$out/source/platform"
cmake -S "$source_dir/building-civil" -B "$out/build" -DPython3_EXECUTABLE="$python"
ctest --test-dir "$out/build" --output-on-failure
cmake --install "$out/build" --prefix "$out/install"
(cd "$out/install" && cmake -E tar czf "$out/$runtime_archive" --format=gnutar bin share)
mkdir "$out/extracted-install"
(cd "$out/extracted-install" && cmake -E tar xzf "$out/$runtime_archive")
installed="$out/extracted-install"
examples="$installed/share/panai/examples"
"$python" -I -S -B "$source_dir/building-model-tools/tests/check.py" "$installed/bin" "$examples"
"$python" -I -S -B "$source_dir/building-hvac/tests/check.py" \
    "$installed/bin/physical_ai_building_heat_pump.py" "$examples/building-heat-pump-example.json" \
    "$source_dir/building-hvac/tests/legacy-reference.json"
"$python" -I -B "$source_dir/building-energy/tests/check-environment.py" \
    "$installed/share/panai/building-energy/requirements-tested.txt"
"$python" -I -B "$source_dir/building-energy/tests/check.py" \
    "$installed/bin/physical_ai_building_thermal.py" "$examples" \
    "$source_dir/building-energy/tests/legacy-reference.json"
cmp -- "$installed/bin/physical_ai_building_heat_pump.py" "$source_dir/building-hvac/building_heat_pump.py"
(cd "$out" && sha256sum "$source_archive" "$runtime_archive" > SHA256SUMS && sha256sum -c SHA256SUMS)
