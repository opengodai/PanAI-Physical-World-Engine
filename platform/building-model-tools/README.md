# Civil building model tools

The three existing Python model producers now have an independent application
source boundary. They prepare JSON input for building envelope and room energy
calculations; they do not execute a solver or require the engine runtime.
Their JSON inputs and outputs have not changed.

Requires Python 3.11+ standard library and CMake 3.24+ for installation/tests.
From the source archive root:

```sh
cmake -S platform/building-model-tools -B build-model-tools
ctest --test-dir build-model-tools --output-on-failure
cmake --install build-model-tools --prefix "$PWD/build-model-tools/install"
python3 -B build-model-tools/install/bin/building_energy_model.py \
  build-model-tools/install/share/panai/examples/building-energy-example.json \
  build-model-tools/building-input.json
```

The original repository's `physical-ai/building_*.py` compatibility commands
remain available. The engine runtime install retains the original script
filenames and ships the canonical standalone implementations. The source
archive includes only the three model producers, their existing building
fixtures, installation/test scripts and license notices; it is not an engine
release or a full general-purpose application platform.

Create the source archive from the original repository root:

```sh
cmake -DOUTPUT="$PWD/building-model-tools-source.tar.gz" \
  -P platform/building-model-tools/package-source.cmake
```

After installing, the same regression can exercise the relocated scripts
without importing any engine-side code:

```sh
python3 -I -S -B platform/building-model-tools/tests/check.py \
  build-model-tools/install/bin build-model-tools/install/share/panai/examples
```

For a Linux host, the isolated source build and archive installation regression
can be reproduced in one command (the output directory must be new):

```sh
bash platform/building-model-tools/verify-delivery.sh \
  "$PWD/build-model-tools-delivery" "$(command -v python3)"
```

The verification runs in Python isolated mode with site packages disabled. It
checks all three model outputs against the pre-migration fixture hashes
(normalizing only platform-specific line endings) and rejects invalid neighboring
room references without producing an output file.
