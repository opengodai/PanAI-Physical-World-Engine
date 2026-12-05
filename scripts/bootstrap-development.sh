#!/bin/sh
# Start recovery with verified portable Python/uv; no system package installation.
set -eu
if [ "$#" -lt 2 ]; then
  echo "Usage: $0 TARGET_ROOT TOOLCHAIN_ARTIFACTS [recover-development bootstrap options]" >&2
  exit 2
fi
repo=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
root=$1
artifacts=$2
shift 2
mkdir -p "$root"
root=$(CDPATH= cd -- "$root" && pwd)
artifacts=$(CDPATH= cd -- "$artifacts" && pwd)
mkdir -p "$root/toolchain" "$root/tmp"
export TMPDIR="$root/tmp"
extract() {
  file=$1
  sha=$2
  target=$3
  printf '%s  %s\n' "$sha" "$artifacts/$file" | sha256sum -c -
  if [ -e "$target" ]; then
    echo "Toolchain target already exists: $target" >&2
    exit 1
  fi
  mkdir "$target"
  tar -xzf "$artifacts/$file" --strip-components=1 -C "$target"
}
extract 'cpython-3.14.6+20260623-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz' 'c172314f4a8ec137a8f605289010c3d19c8b56867d968f0095074cc68efa1d29' "$root/toolchain/python-3.14"
extract 'cpython-3.12.13+20260623-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz' '10a452caac7041357805f0c19a60576df53f1ab06d1abfc9200f1f0157cb3bd1' "$root/toolchain/python-3.12"
extract 'cpython-3.13.14+20260623-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz' '459ed79967acc207bef2ff5124dac35d74d5108528e37b15395d14e2922f2c92' "$root/toolchain/python-3.13"
extract 'uv-x86_64-unknown-linux-gnu.tar.gz' '600cf9a742aca00d292673b16b5acffaa7b8c269a364ad0c2e79498dcb1fe101' "$root/toolchain/uv"
printf '%s  %s\n' '9a97976244929bbae28fb1fae504e74a3e7e6d1932870e3a03321f01b7fbd07b' "$artifacts/micromamba-2.10.0-0.tar.bz2" | sha256sum -c -
mkdir "$root/toolchain/mamba"
tar -xjf "$artifacts/micromamba-2.10.0-0.tar.bz2" -C "$root/toolchain/mamba"
export PATH="$root/toolchain/mamba/bin:$root/toolchain/uv:$root/toolchain/python-3.14/bin:$PATH"
exec "$root/toolchain/python-3.14/bin/python3.14" -B "$repo/scripts/recover-development.py" bootstrap "$root" --python "$root/toolchain/python-3.14/bin/python3.14" "$@"
