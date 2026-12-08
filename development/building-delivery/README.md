# Civil building component delivery

This workflow creates independent deliveries for the building C++ SDK,
building model tools, HVAC replay, and IFC energy preparation. It also
includes an aggregate civil building application source and installation
delivery. It does not build the general engine or replace its stable release.

On Linux x86_64, with existing native IFC prerequisites and Python 3.11+:

```sh
bash development/building-delivery/verify.sh \
  "$PWD/build-civil-building-delivery" "$(command -v python3)" "$IFC_DEPS"
```

The output directory must be new. IFC_DEPS is the semicolon-separated
existing IfcOpenShell, Boost, Eigen and OpenCASCADE SDK prefixes.
For IFC preparation, the selected Python environment must contain the
observed package versions in
`../../platform/building-energy/requirements-tested.txt` (relative to this
document); the workflow does not install them.
The release directory contains ten separate archives and SHA256SUMS,
including the aggregate civil application delivery.
The underlying verification workflows independently extract, build/install
and test each delivery. The IFC preparation regressions read building
fixtures and stop at the EnergyPlus invocation. No third-party binaries
are included, and no native EnergyPlus execution, second machine or fully
offline installation is claimed.

## Independent Git snapshot acceptance

After committing the source used to create the verified release directory,
the two civil project sources can be restored as separate Git snapshots:

```sh
python3 development/building-delivery/make-project-bundles.py \
  --release-dir "$PWD/build-civil-building-delivery/release" \
  --output-dir "$PWD/build-civil-project-bundles" \
  --ifc-deps "$IFC_DEPS"
```

Every source archive member must match the committed upstream tree. The
helper creates two new local repositories, records upstream provenance,
creates and verifies their Git bundles, then independently clones and tests
both snapshots. The bundles contain only the bounded civil sources and new
snapshot history; the original repository and its complete history remain
unchanged. The helper does not create remote repositories.

The 2026-12-08 acceptance restored both bundles in fresh clone directories
and rebuilt/installed from those clones. The native SDK tests passed 2/2,
its installed C++ consumer passed 1/1, and the aggregate application
tests passed 4/4, followed by its installed application regressions.
See [snapshot verification](../../verification/building-project-snapshots-20261208.json)
and [bundle checksums](../../verification/building-project-snapshots-20261208.SHA256SUMS).
The recorded upstream commit precedes this acceptance-document update.
