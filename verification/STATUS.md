# Verification status

This file is the current release-status index. Individual JSON records are
point-in-time evidence and may contain fields such as `not_performed` or
`old_repositories_deleted: false` that describe an earlier stage.

- Latest general release: **v0.8.7**, tag commit `b2afa7e533d351614dfe1617215e10e7120dd136`.
- Release readback: `verification/v0.8.7-github-release-readback.json`.
- Platform release: **v0.8.7**, tag commit `ca294318d23a43e5cea96ae8cafd3e8e8316c0e6`.
- Platform standalone application deliveries: 8/8 tests passed; see the
  Platform repository `verification/app-deliveries-20261208.json`.
- Lightweight GitHub Actions CI is active in both repositories and passed on
  the latest main commits.
- Legacy repositories `opengodai/PanAI-BuildingSDK` and
  `opengodai/PanAI-CivilBuildingPlatform` were deleted on 2026-12-08 after
  archive completeness verification. Their bundles and release assets remain
  in the new Engine and Platform `archive/` trees.
- Deletion receipt: `verification/old-repo-deletion-20261208.json`.
- The release is Linux x86_64. No second physical device, Windows or macOS
  acceptance is claimed.
