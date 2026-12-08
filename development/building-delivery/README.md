# Civil building component delivery

This workflow creates three independent source and installation deliveries
from the same checkout; it does not build the general engine or replace its
stable release. The application model tools prepare input only. The HVAC
module retains its existing civil building replay contract. The C++ SDK
retains its existing separate building heat and IFC document interfaces.

On Linux x86_64, with existing native IFC prerequisites and Python 3.11+:

```sh
bash development/building-delivery/verify.sh \
  "$PWD/build-civil-building-delivery" "$(command -v python3)" "$IFC_DEPS"
```

The output directory must be new. IFC_DEPS is the semicolon-separated
existing IfcOpenShell, Boost, Eigen and OpenCASCADE SDK prefixes.
The release directory contains six separate archives and SHA256SUMS.
The underlying verification workflows independently extract, build/install
and test each delivery. No third-party binaries are included, and no second
machine or fully offline installation is claimed.
