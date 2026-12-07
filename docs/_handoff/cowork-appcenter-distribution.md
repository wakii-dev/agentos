# cowork-appcenter-distribution — Execution Prompt
> Plan: docs/specs/cowork-appcenter-distribution.html (approved 2026-12-07) · Issue #2747 · MR1 = T-1..T-5, MR2 = T-7, T-8

## TASK
Core API reads "latest version + download link" from App Center; Portal card and Cowork app use it; later remove the S3 feed + Tauri updater.

## WORKING DIR
tmp/wt-2747, branch feat/2747-cowork-appcenter-distribution (from origin/ci 2b98ef608)

## CONTEXT
- App Center API has no auth (swagger + real calls). Read endpoints: GET /api/v1/version/latest?VersionName&VersionCode&AppId&OsId, GET /api/v1/link/dowload/{id} -> {"url": ...}.
- EKS cannot resolve *.lc.frt.local yet (OQ-1, B 2026-12-07: network later, not blocking code). Endpoints must 503/502 with a reason meanwhile.
- Backend pytest runs on EKS: DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash scripts/test-eks.sh <args>. Never local pytest for services.
- Cowork crate: apps/cowork/src-tauri; cargo test on host works for --lib.

## OWNER DECISIONS
OQ-1 network later; OQ-2 one host app-center-be (MR !1108); OQ-3 no parallel updater, one bridge; OQ-4 macOS OsId 3a2519ba-72a9-fc3e-a3b9-4afb5b4dc62f confirmed; OQ-5 bridge only ci feed; OQ-6 allowlist per env; OQ-7 keep .zip; OQ-8 drop SHA-256 in Portal. AD-1..AD-3 in spec §Design.

## CONSTRAINTS
G0, G4, G5 (size budgets, config only in config_*.py, metric per external call), P2.3, P4 (Portal), P7 (no internal host/IP in committed values). No commit inside a stage.

## STAGES
### Stage 1 (parallel)
| Agent | Tasks | Files | Template |
| api | T-1 | services/api/routes_cowork_releases.py (new), services/api/_cowork_appcenter.py (new), services/api/config_integrations.py, services/api/app.py (router include), services/tests/test_cowork_releases*.py (new) | routes_devices.py, _kb_upload.py (HttpFetchPolicy trusted_hosts) |
| cowork | T-3 (minus AD-1 items) | apps/cowork/src-tauri/** except release-channels + tauri*.conf.json createUpdaterArtifacts; apps/cowork/src/** | updater.rs, ipc_links.rs::portal_open |
- Exit gate: EKS pytest -k cowork_releases green; cargo test --lib + clippy + vitest (apps/cowork) green.
- Handoff: docs/_handoff/cowork-appcenter-distribution-stage-1-done.md
### Stage 2: T-2 Portal (services/ui-v2, docs/guide/*), T-5 helm values/egress (infra/helm)
### Stage 3: T-6 bridge (B triggers jobs)
### Stage 4 (MR2): T-7 remove feed + AD-1 items, T-8 docs/rules
### Final: T-9 E2E (needs OQ-1 network), T-10 review -> scan -> MR

## ERROR RECOVERY
Agent short -> rerun missing slice; EKS test job flaky -> rerun once, then report; freshness tool unavailable -> mark unverified.
