# Verification status

This file is the current release-status index. Individual JSON records are
point-in-time evidence and may contain fields such as `not_performed` or
`old_repositories_deleted: false` that describe an earlier stage.

- Latest general release: **v0.8.8.2**, tag commit `b87a377796298e637c24d458add83f9a8af3603c`.
- Platform release: **v0.8.8.2**, tag commit `6d02f4c7594f50f729cd934487918389bcb73e5b`.
- Both v0.8.8.2 releases were downloaded remotely and their SHA256SUMS verified.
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
