#!/usr/bin/env bash
# Validate and package only the independent civil building model producers.
set -euo pipefail
if [[ $# != 2 || $1 != /* || -e $1 || $2 != /* || ! -x $2 ]]; then
    echo "Usage: bash verify-delivery.sh /absolute/new/output-dir /absolute/python3" >&2
    exit 2
fi
out=$1
python=$2
script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
mkdir -- "$out"
source_archive=PanAI-BuildingModelTools-0.8.7-source.tar.gz
runtime_archive=PanAI-BuildingModelTools-0.8.7-platform-neutral.tar.gz
cmake -DOUTPUT="$out/$source_archive" -P "$script_dir/package-source.cmake"
mkdir "$out/source"
(cd "$out/source" && cmake -E tar xzf "$out/$source_archive")
source_dir="$out/source/platform/building-model-tools"
cmake -S "$source_dir" -B "$out/build" -DPython3_EXECUTABLE="$python"
ctest --test-dir "$out/build" --output-on-failure
cmake --install "$out/build" --prefix "$out/install"
(cd "$out/install" && cmake -E tar czf "$out/$runtime_archive" --format=gnutar bin share)
mkdir "$out/extracted-install"
(cd "$out/extracted-install" && cmake -E tar xzf "$out/$runtime_archive")
"$python" -I -S -B "$source_dir/tests/check.py" \
    "$out/extracted-install/bin" "$out/extracted-install/share/panai/examples"
(cd "$out" && sha256sum "$source_archive" "$runtime_archive" > SHA256SUMS && sha256sum -c SHA256SUMS)
