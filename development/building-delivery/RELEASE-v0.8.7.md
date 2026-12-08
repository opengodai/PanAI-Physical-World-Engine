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

## Published and independently verified

- [PanAI-BuildingSDK v0.8.7](https://github.com/opengodai/PanAI-BuildingSDK/releases/tag/v0.8.7)
- [PanAI-CivilBuildingPlatform v0.8.7](https://github.com/opengodai/PanAI-CivilBuildingPlatform/releases/tag/v0.8.7)

Both new repositories are private. Their main branches and annotated release
tags were verified, and all six release attachments in each repository were
downloaded back and checksum-verified. Fresh remote clones built and tested
successfully (SDK 2/2, installed C++ consumer 1/1, application 4/4); the
installed application ran four real EnergyPlus design-day cases and the annual
weather case again. At the time of the civil split the original general engine
remained v0.8.6; the general v0.8.7 release now includes this delivery.

See [remote readback evidence](../../verification/civil-v0.8.7-github-readback.json).
