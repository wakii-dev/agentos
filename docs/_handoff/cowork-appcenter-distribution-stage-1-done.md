# cowork-appcenter-distribution — Stage 1 done (2026-12-07)

Details: stage-1-api-done.md (T-1), stage-1-cowork-done.md (T-3).

## Verified by the orchestrator (commands run)
- apps/cowork: cargo fmt --check, clippy --all-targets -D warnings (ci), cargo test --lib --locked: 537 passed; vitest 474 passed; no tauri-plugin-updater left.
- scripts/ci: pytest -k cowork 411 passed, 1 skipped (after removing the Cargo.toml updater check in cowork-release.sh and exporting TAURI_COWORK_BUILD_CODE in the iOS/Android build scripts).
- services/api: ruff clean on the 5 files.

## Not yet verified
- services/tests/test_cowork_releases.py (79 cases) NOT RUN: scripts/test-eks.sh fails — AWS profile agentos-dev (IAM user datnm11) lacks ecr:GetAuthorizationToken. Run via the MR pipeline be-tests-mr instead.
- iOS / macOS / Windows builds (Mac Studio), real App Center path (OQ-1 network).

## Contract (T-1 ⇄ T-3)
GET /cowork/releases/latest?platform=macos|windows|ios|android&current_version&current_code -> {platform, version_id, version, version_code, release_notes, is_force, show_popup, update_available}
GET /cowork/releases/{version_id}/download-link?platform= -> {"url"}; errors {"detail":{"code","message"}}.
