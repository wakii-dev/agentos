# cowork-release-pipeline — Stage 1, T-2 done

> Spec: docs/specs/cowork-release-pipeline.html (approved 2026-11-20) · Task T-2 · Branch `feat/1960-cowork-release-pipeline` · not committed.

## Files changed
- `scripts/cowork-release.sh` (extended; Windows + local paths keep their behaviour).
- `apps/cowork/package-lock.json` (root + `packages[""]` 0.1.4 -> 0.1.21).
- `services/ui-v2/src/lib/coworkDownload.test.ts` (+1 case: feed with a top-level `commit` still parsed).
- `scripts/ci/tests/test_cowork_release.py` (new, 51 tests).

## CLI the T-3 scripts must call (one mode per run; `--channel ci` unless stated)
| Call | Reads | Result |
|---|---|---|
| `--check-version` | tree only | 0, or `version_mismatch:<repo-relative file>` per drifted file, exit 1 |
| `--bump-only <patch\|minor\|major\|x.y.z>` | tree | writes the 5 files; refuses a non-increase (`version_regression`); no key, no network |
| `--build-only --out-dir D` | env must NOT hold `TAURI_SIGNING_PRIVATE_KEY` | `D/rai-cowork-<v>-aarch64.app.tar.gz`, `.dmg`, `<tar.gz>.manifest.json` |
| `--version-gate [--bridge-from <c>]` | public HTTP + git | exit 0 publish, **3** `version_already_published`, 1 any other code. **Added** so stage 2 has a gate without an artifact (spec §5 only names the gate inside `--macos-artifact`) |
| `--macos-artifact <tar.gz> --out-dir D [--verify-only] [--bridge-from <c>] [--notes ..]` | `TAURI_SIGNING_PRIVATE_KEY[_PASSWORD]` (+ `COWORK_PREV_TAURI_SIGNING_PRIVATE_KEY[_PASSWORD]` for bridge), env only | stages feed objects under `D/<prefix>/`; never uploads |
| `--verify-feed <v> [--out-dir D] [--bridge-from <c>]` | public HTTP, `minisign` | smoke; with `--bridge-from` checks the new feed with the current key and the old feed with the old key |
| `--print-feed-prefix` | channel file | prints the bucket prefix (`updates`, or `feeds/ci-v2/updates`). **Added** so `feed-upload.sh` shares ONE derivation (spec §7) |

Staged layout from `--macos-artifact` (`<prefix>` = feed prefix):
`D/<prefix>/rai-cowork-<v>-aarch64.app.tar.gz`, `D/<prefix>/rai-cowork-<v>-aarch64.dmg` (if the manifest has an installer),
`D/<prefix>/darwin-aarch64/releases/<v>.json`, `D/<prefix>/darwin-aarch64/latest.json` (has `commit`; `releases/<v>.json` is a byte copy).
Upload order for T-3: artifacts -> `releases/<v>.json` -> `latest.json`. Bridge stages TWO prefixes (old feed signed by the old key, `url`s under the old base; new feed signed by the new key): upload the NEW prefix first, then the old one. `--verify-only` stages only the two byte objects (nothing is signed, so no `latest.json`). Bridge `Content-Type`s are the feed-upload.sh business (§7).

## Error codes as implemented (stderr `<code>: detail`, exit 1 unless stated)
- version: `version_mismatch:<file>`, `version_regression`, `version_already_published` (**exit 3**), `feed_latest_missing`, `bridge_required`.
- build: `channel_key_in_build_job` (checked first), `toolchain_node|rust|xcode`, `tauri_build_failed`, `artifact_missing`.
- manifest: `artifact_manifest_missing|invalid`, `artifact_sha256_mismatch` (artifact or installer), `artifact_channel_mismatch`, `artifact_version_mismatch`, `artifact_commit_mismatch`, `apple_signature_required`.
- signing: `updater_key_mismatch`, `signature_verify_failed`, plus Windows' unchanged `updater_key_mismatch: <sig> was not made with the <ch> channel key`.
- bridge: `bridge_from_missing`, `bridge_key_unchanged`, `bridge_target_not_old_feed`, `bridge_previous_key_mismatch`, `bridge_already_done`, and **added** `bridge_from_invalid` (not a commit / not an ancestor of HEAD / no channel file), `bridge_previous_key_missing` (prev key env unset).
- smoke: `feed_smoke_failed:<latest|artifact|installer|signature|readonly>`.
- Not implemented here (T-3/feed-upload.sh): `artifact_exists_different`, `release_record_exists`, `release_record_missing`, rollback, `developer_id_identity_missing`, `*_path_unset`.

## Verified (commands run in this worktree)
- `.venv/bin/python -m pytest -q scripts/ci/tests/test_cowork_release.py -p no:cacheprovider` -> **51 passed** (python from the main checkout's `.venv`; the worktree has none). `test_cowork_release_jenkinsfile.py` + `test_cowork_publish.py` together: 53 passed.
- Red-when-removed: 14 gates mutated in a scratch copy and each made the suite red (gate call, new-key id check, independent minisign, commit/apple-signature manifest checks, old-key check, `channel_key_in_build_job`, `bridge_required`, readonly smoke, `version_regression`, release-record HEAD, new-feed `bridge_already_done`, Windows key id). The old-key id check alone is redundant with the old-key minisign check (either removal stays red because the other catches the forgery; removing both is red).
- `bash -n scripts/cowork-release.sh` OK. `shellcheck`: **not installed** here, not run.
- `cd services/ui-v2 && npx vitest run src/lib/coworkDownload.test.ts` -> 21 passed (ran with a temporary symlink to the main checkout's `node_modules`, removed afterwards).
- `bash scripts/lint-guardrails.sh`: only failure is `services/api/config_infra.py` (501 LOC), not touched by this task. `scripts/secret-scan.sh` on both files: CLEAN. `ruff check` on the new test: clean.
- `git grep 'refuses a .* key that does not match' -- scripts/cowork-release.sh` empty (both comments rewritten; test `test_no_wrong_comments_left`).
- `--check-version`, `--print-feed-prefix` run on the real tree: 0.1.21 agree, prefix `updates`. Windows path: test with a hand-made PE proves wrong key -> same message, right key -> `latest.json` without `commit`, no `releases/`, same objects.

## NOT verified
- A real Mac build (`--build-only` against real `tauri build`, codesign/xcrun output formats), the real `minisign` CLI reading a real Tauri `.sig` (AD-13), and the exact trusted-comment text Tauri writes (the script only requires the version as a whole token in it). Tests use stubs with the real minisign file layout. This is the T-7/T-8 Mac gate.
- `shellcheck` (not installed).
- The legacy `--dry-run` macOS build path itself (needs Darwin); only its guards/refusal are tested.

## Autonomous decisions
1. `--version-gate` and `--print-feed-prefix` added (see above); `--bridge-from` also accepted by `--version-gate`/`--verify-feed`.
2. `--verify-only` stages artifact bytes only and writes no `latest.json` (never writes an unsigned feed manifest).
3. `apple_signature.status` is derived from `codesign -dvv` (`Developer ID Application` -> `developer-id`, plus `xcrun stapler validate` -> `notarized`; `Apple Development` -> `development`; else `adhoc`, which includes the self-signed local identity). Rule values come from cowork-macos-signing, which is not in git yet.
4. `--build-only` keeps the existing identity selection in `build_app` (no ad-hoc fallback removal, no `developer_id_identity_missing`; those belong to cowork-macos-signing / `cowork-macos-build.sh`). `assert_host` unchanged; build-only uses its own preflight without `kubectl`.
5. `write_version` now also writes `Cargo.lock` and `package-lock.json`, so the legacy `--bump/--version` keeps five files in sync too.
6. `load_channel` now requires the full `/cowork/updates/{{target}}-{{arch}}/latest.json` suffix (build.rs FEED_SUFFIX) and derives `PREFIX` from it; `PREFIX` default and all existing channel files are unchanged (`updates`).
7. `--bump-only` refuses equal/lower versions; `bridge_already_done` exits 1 (only `version_already_published` is 3).
8. Signature trusted-comment version check: the version must appear as a whole token (`(?<![0-9.])V(?![0-9.])`).
9. Other agents' edits seen in the worktree (`.gitlab-ci.yml`, `Cargo.lock`, `native_install_store.rs`, ...) were not touched.
