# v0.8.7 independent civil building projects

This release scope consists of two independently installable civil building
projects: PanAI-BuildingSDK (native building heat and IFC document API) and
PanAI-CivilBuildingPlatform (building input tools, HVAC replay, and IFC
building-energy worker). It does not release the general simulation engine;
the original v0.8.6 release and upstream history are preserved.

Release gates:

- Separate source archives, independent installation archives, and checksums.
- Exact version match of the aggregate building SDK and the installed C++ consumer.
- Standalone and installed application regressions with the observed existing
  Python dependencies, without configuring the original engine.
- Independently cloned Git snapshots, tagged v0.8.7, with source provenance.
- Native EnergyPlus 26.2.0 four design-day fixtures and annual EPW fixture,
  executed from the independently installed application.
- No second-device qualification is required for this release.

Third-party dependencies are not redistributed in these archives, and
the release does not claim a fully offline dependency installation.
