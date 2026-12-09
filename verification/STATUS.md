# Verification status

This file is the current release-status index. Individual JSON records are
point-in-time evidence and may contain fields such as `not_performed` or
`old_repositories_deleted: false` that describe an earlier stage.

- Latest general release: **v0.8.8.2**, tag commit `d29087424ded64aaef133b985f4a14722acfc714`.
- Platform release: **v0.8.8.2**, tag commit `7dce5ff48121775c51240a62a40c36c07cdf1d78`.
- Both v0.8.8.2 releases were downloaded remotely and their SHA256SUMS verified.
- On 2026-12-09 the GitHub languages API and remote `main` tree were checked:
  Python file count is 0 and `Python` is absent from the language statistics.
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
