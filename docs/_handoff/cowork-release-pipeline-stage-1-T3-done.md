# cowork-release-pipeline — stage 1, T-3 done (publish side + macOS build helper)

> Spec: docs/specs/cowork-release-pipeline.html (approved 2026-11-20) · Branch feat/1960-cowork-release-pipeline · not committed

## Files (all new)
| File | Role |
|---|---|
| scripts/ci/cowork-tools.sh | AWS CLI v2 2.41.2 pinned by SHA-256 (unpacked into `<dir>`, no system install); minisign from apt (`minisign_missing` when no root/sudo) |
| scripts/ci/cowork-macos-build.sh | stage 3 gates + `cowork-release.sh --channel ci --build-only`; `--cleanup` |
| scripts/ci/cowork-publish.sh | stages 2, 4, 5 and cleanup (Jenkinsfile contract) |
| scripts/cowork/feed-upload.sh | ordered, immutable upload; `--plan`; `--rollback` |
| scripts/ci/cowork-release-evidence.py | helper: `key-id`, `verify`, `cmp-version`, `feed-prefix`, `write`, `smoke` (stdlib only) |
| scripts/ci/tests/test_cowork_publish.py | 39 tests, stubs for aws / vault / security / minisign / cowork-release.sh |

## CLI as built
- `cowork-publish.sh --gate macos ci` — drops every secret variable, then `cowork-release.sh --channel ci --version-gate [--bridge-from $COWORK_BRIDGE_FROM]`. Exit 0 publish, 3 = no bump (passed through), 1 = named error. Rollback mode: returns 0 without a call. No vault call anywhere on this path.
- `cowork-publish.sh macos ci` (inside withVault) — publish / bridge / rollback by `COWORK_RELEASE_MODE`. Publish: checks env (`s3_credential_missing`, `feed_s3_endpoint_unset`, `updater_key_missing`, bridge `updater_prev_key_missing`) → one `out/*.app.tar.gz` + manifest (`artifact_missing`, `artifact_manifest_missing`) → `cowork-release.sh --channel ci --macos-artifact <tar.gz> [--bridge-from c] --out-dir .cowork-publish-tmp/feed` (T-2 does gate, manifest, signing, key id, minisign) → SECOND NET before any byte leaves: key id of the staged latest.json == channel pubkey (`updater_key_mismatch`), independent minisign -V + version in the trusted comment (`signature_verify_failed`), bridge old-feed signature vs the pubkey at `$COWORK_BRIDGE_FROM` (`bridge_previous_key_mismatch`) → `feed-upload.sh` (bridge: new feed first, then old) → `out/release-evidence.json`.
  Rollback: `feed-upload.sh --rollback` (no signing, no release.sh) + evidence.
- `cowork-publish.sh --dry-run macos ci` — drops secrets; `--macos-artifact --verify-only` then `feed-upload.sh --plan` (both feeds for bridge); rollback prints the plan line. No aws call.
- `cowork-publish.sh --smoke macos ci` — drops secrets; `cowork-release.sh --channel ci --verify-feed <v> [--bridge-from c]` (v = tree version, or `COWORK_ROLLBACK_TO`); records ok/failed in out/release-evidence.json when it exists here (`feed_smoke_failed:verify-feed`).
- `cowork-publish.sh --cleanup` — removes `.cowork-publish-tmp` and `*.key|*.p8|*.p12|*.pem` under out/; `secret_file_left` if anything remains.
- `cowork-macos-build.sh [--unnotarized]` / `--cleanup` — `channel_key_in_build_job` if an updater key / S3 credential is in env; `developer_id_identity_missing` (identity not `Developer ID Application:…`, no `security`, or not in `security find-identity -v -p codesigning`); notarize needs APPLE_API_KEY_PATH (file) + APPLE_API_KEY + APPLE_API_ISSUER (`notary_credential_missing`); `--unnotarized` unsets APPLE_API_* (Tauri then signs without notarizing). Cleanup: temp dir, `*.sig|*.key|*.p8|*.p12|*.pem` in out/, `keychain_not_cleaned`, `secret_file_left`.
- `feed-upload.sh --channel ci --version V --artifact F… --record R --latest L [--endpoint E] [--platform P] [--plan]` / `--rollback [--save-record F]`. Preflight HEADs every versioned key before the first write (`artifact_exists_different`, `release_record_exists`); then artifacts → releases/V.json → latest.json (`put-object`, `sha256` in object metadata). Rollback: `release_record_missing`, `artifact_sha256_mismatch`, `signature_verify_failed`, then overwrites latest.json.

## Env read, by script
- publish.sh: COWORK_RELEASE_MODE, COWORK_BRIDGE_FROM, COWORK_ROLLBACK_TO, COWORK_OUT_DIR, TAURI_SIGNING_PRIVATE_KEY (presence only; passed on by environment to release.sh), COWORK_PREV_TAURI_SIGNING_PRIVATE_KEY (presence), AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, COWORK_FEED_S3_ENDPOINT_CI, BUILD_NUMBER, BUILD_URL, BUILD_USER_ID / COWORK_TRIGGERED_BY. Gate/dry-run/smoke unset all secret names first.
- feed-upload.sh: COWORK_FEED_S3_ENDPOINT_CI, COWORK_RELEASE_BUCKET (default cowork-releases), AWS_* via the aws CLI. Path-style via a temp AWS_CONFIG_FILE (0700 dir); checksum vars come from the Jenkinsfile.
- macos-build.sh: APPLE_SIGNING_IDENTITY, APPLE_API_KEY_PATH, APPLE_API_KEY, APPLE_API_ISSUER, COWORK_OUT_DIR; refuses the updater/S3 names.
- tools.sh: COWORK_AWSCLI_URL, COWORK_FORCE_AWSCLI (tests/mirrors).

## Verification (run for real, 2026-11-20)
- `pytest -q scripts/ci/tests/test_cowork_publish.py scripts/ci/tests/test_cowork_release_jenkinsfile.py` → 53 passed (39 + 14).
- `bash -n` ok on 4 scripts; shellcheck 0.11.0 (via uvx shellcheck-py) clean; ruff clean on the .py files; `secret-scan.sh` on my 6 files: BLOCK=0 WARN=0.
- `scripts/lint-guardrails.sh`: one BLOCK, `services/api/config_infra.py` 501 > 500 — not my file, already on HEAD (not in `git status`); no finding on my files.
- Red-when-removed, each tried by mutating the script and re-running: drop_secrets (gate), old-key check, new-key check, identity check, immutability check, cleanup rm, exit-3 passthrough, upload order, channel_key_in_build_job, bridge new-feed-first → each turned the named test red; scripts restored afterwards.
- AWS CLI pin: 2.41.2 downloaded, SHA-256 2db6f806…219da, size equals the current unversioned zip (76006414 bytes) on 2026-11-20. Not installed from here.

## Autonomous decisions / deviations
1. `--gate` delegates to T-2's `cowork-release.sh --version-gate` instead of a second gate implementation (G4: one canonical path). Gate error codes are therefore tested in T-2's test_cowork_release.py; mine test delegation, exit-3 passthrough, bridge arg, no secret in the child's env, no vault.
2. Layout contract with T-2 as T-2 actually wrote it: `--out-dir D` holds `<D>/<prefix>/{artifacts, darwin-aarch64/latest.json, darwin-aarch64/releases/V.json}`; bridge stages both prefixes (new `feeds/ci-v2/updates`, old `updates`) in the same D. The test stub follows this. T-2 `--build-only` has no `--unnotarized`, so the flag is local to macos-build.sh (see above).
3. Duplicated key-id + minisign checks in publish.sh are deliberate (second net, and they make "bridge signed with new key writes nothing" testable independent of T-2). Key ids are read from the key/signature BYTES, not the comment (test with a lying comment).
4. Rollback re-verifies the stored artifact against the channel pubkey; the object-metadata `sha256` (written by feed-upload) is the "same bytes as uploaded" check; the installer is checked against the record's `sha256`. Objects written by older tooling without the metadata fall back to download+hash on upload and are skipped on rollback.
5. Evidence `smoke` starts as `pending`; stage 5 fills it only if `out/release-evidence.json` exists in that workspace (Jenkins stage 5 has no unstash, so on another workspace it only prints). Add `unstash`/copyArtifacts in the Jenkinsfile if the smoke result must land in the archived file. Evidence is only archived by stage 4 today.
6. `COWORK_TRIGGERED_BY` is not set by the Jenkinsfile; it falls back to BUILD_USER_ID (needs the build-user-vars plugin), then the HEAD commit author.

## Unverified
- A real run against FPT Cloud S3 (`put-object --metadata`, `head-object` 404 text), against minisign's CLI on a real Tauri `.sig`, and the trusted-comment version format (checked as a whole-token match of V in the comment; plugin 2.14.0 format not re-read).
- `security find-identity` output matching on the Mac Studio (matches the quoted identity string).
- Behaviour of the real cowork-release.sh with these calls (T-2 in parallel, its tests not mine); stage 4 depends on `--macos-artifact` writing no upload and on `--verify-feed --bridge-from`.
- cowork-tools.sh not executed (would download 76 MB and install); only `bash -n`, shellcheck and the pin test ran.
