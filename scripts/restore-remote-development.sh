#!/bin/sh
# Recover the verified asset set on a target machine with no download step.
set -eu
if [ "$#" -lt 2 ] || [ "$#" -gt 3 ]; then
  echo "Usage: $0 TARGET_ROOT ASSET_ROOT [TARGET_BINDINGS.json]" >&2
  exit 2
fi
repo=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
target=$(realpath -m "$1")
assets=$(CDPATH= cd -- "$2" && pwd)
bindings_source=$(realpath "${3:-$assets/vendor-components}")
cd "$repo"
if [ -f "$assets/SHA256SUMS" ]; then
  (cd "$assets" && sha256sum -c SHA256SUMS)
fi
bindings="$target/.panai-vendor-bindings.json"
python3 scripts/bind-development-vendors.py "$bindings_source" "$bindings"
# Validate the 28th host profile in a disposable, network-disabled container.
image=$(python3 -c 'import json; print(json.load(open("development/toolchain-lock.json"))["baseImage"]["id"])')
if ! docker image inspect "$image" >/dev/null 2>&1; then
  docker load -i "$assets/ubuntu-26.04-image.tar"
fi
docker image inspect "$image" >/dev/null
python3 scripts/verify-development-gdal.py "$assets/system-gdal-debs"
profiles=$(python3 -c 'import json; print(" ".join(p for p in json.load(open("development/runtime-lock.json"))["requiredProfiles"] if p!="system-gdal"))')
# Profile names are fixed identifiers from the checked-in lock, not shell code.
# shellcheck disable=SC2086
exec sh scripts/bootstrap-development.sh "$target" "$assets/toolchain-artifacts" \
  --full --test --jobs 6 --bindings "$bindings" \
  --native-assets "$assets/native-assets" \
  --published-sdk "$assets/published/PanAI-Physical-World-Engine-0.2.2-56e5a69-cpp-sdk-linux-x86_64.tar.zst" \
  --published-runtime "$assets/published/PanAI-Physical-World-Engine-0.2.2-56e5a69-runtime-linux-x86_64.tar.zst" \
  --published-node "$assets/published/PanAI-Physical-World-Engine-0.2.2-56e5a69-browser-build-deps.tar.zst" \
  --native-debs "$assets/native-debs" \
  --original-components "$assets/original-components" \
  --browser-tar "$assets/browser-build-deps/typescript-6.0.3.tgz" \
  --wheelhouses "$assets/wheelhouses" --profiles $profiles
