# cowork-release-pipeline — review pass 1 (independent code review, 2026-11-20)

Spec: docs/specs/cowork-release-pipeline.html (APPROVED, channel ci, macOS aarch64) · GitLab #1960 · Verdict: **APPROVED** after the patches below (external items still open).

## Scope (R-1..R-14 in scope)
| Item | State |
|---|---|
| R-1 ADR 0109 + Jenkinsfile shape test (macOS stage label, only macos-build.sh, lock, post cleanup, branch guard) | ✅ |
| R-2 cowork-tauri-checks.sh + GitLab job + stage 1 + baseline/SCOPE NOTE | ✅ (first real Linux run: done in T-1 handoff; not re-run here) |
| R-3 gates with named codes + red-when-removed stub cases | ✅ |
| R-4 updater key only in stage 4; key id compare; minisign -V | ✅ |
| R-5 trigger list, disableConcurrentBuilds, guard | ✅ |
| R-6 five-file version, --bump-only/--check-version | ✅ |
| R-9 no secrets on disk/argv (keychain `-p` argv = accepted risk, ADR 0109) | ✅ |
| R-10 immutability, release record, rollback | ✅ |
| R-12 real E2E (Mac build, S3, Vault, Jenkins, drill) | blocked-external (T-7/T-8, IT ITBU-12603) |
| R-13 evidence | ✅ after patches 2, 3 |
| R-14 bridge + gates | ✅ (stub-tested; drill blocked-external) |
| T-7 dry-run on Jenkins, the Jenkins job | blocked-external |

## Findings
| # | Sev | Where | Finding | Fix |
|---|---|---|---|---|
| 1 | P1 | infra/jenkins/cowork-release-ci.Jenkinsfile stage 4/5 | `cowork-tools.sh` never called; no `npm ci` in apps/cowork on Linux, yet `--macos-artifact` needs `node_modules/.bin/tauri` (assert_windows_tools), aws and minisign. A clean agent fails at stage 4. | stage 4: run cowork-tools.sh + `npm ci --ignore-scripts` BEFORE withVault, aws on PATH via withEnv; stage 5 installs tools. Test `test_publish_stage_installs_its_tools_before_any_secret`. |
| 2 | P2 | Jenkinsfile stage 4/5 | evidence archived in stage 4 with smoke "pending"; stage 5 is another workspace so the smoke result was never recorded (R-13). | stash `evidence` in 4, unstash + archive (in `finally`) in 5. Test `test_smoke_result_reaches_the_archived_evidence`. |
| 3 | P2 | Jenkinsfile / cowork-publish.sh | COWORK_TRIGGERED_BY never set: manual runs recorded the commit author. | set from `currentBuild.getBuildCauses('hudson.model.Cause$UserIdCause')` (unverified on the real Jenkins). |
| 4 | P2 | cowork-publish.sh do_dry_run | `--verify-only` exits 3 on an unbumped tree, so a rehearsal went red. | exit 3 reported, rehearsal green; other codes stay red. Test `test_dry_run_on_an_unbumped_tree_is_green_not_red`. |
| 5 | P2 | cowork-macos-build.sh | notarizing run never confirmed `notarized`: silent downgrade to plain Developer ID. | `notarize_not_confirmed` from the manifest. Test `test_notarizing_build_that_did_not_end_notarized_is_red` (assumes Tauri staples the .app: unverified on a real Mac). |
| 6 | P2 (orchestrator change) | Jenkinsfile stage 3 | COWORK_UNLOCK_KEYCHAIN branch reviewed: credential only in the guarded block, closure ok, notary path binds only the .p8. | test `test_keychain_credential_is_bound_only_when_asked_for` (red if unconditional). Docs: param added to cowork-release-pipeline.md. |
| 7 | P3 | cowork-release.sh curl_feed | `--max-time 60` also covers artifact/dmg downloads in the smoke; a big dmg on a slow link could fail the smoke. Not patched (size unknown); raise if T-8 shows it. | open |
| 8 | P3 | publish.sh bridge_old | `git show "$BRIDGE_FROM:..."` is only reached after release.sh validated the commit (rev-parse + ancestor), so not exploitable. | none |
| 9 | P3 | macos-build.sh --cleanup | keychain check greps names (`tauri\|cowork-build`) instead of comparing the list before/after (spec §9 wording); harmless because decision A makes no temp keychain. | none |
| 10 | P3 | spec §Design 9 / R-9 text | still says cowork-build-keychain is bound in stage 3 unconditionally; now conditional (COWORK_UNLOCK_KEYCHAIN). Spec not rewritten here (approved text, owner decides). | open |
| 11 | P3 | docs | internal host names (Jenkins, git remote, S3 vendor endpoint) appear in the spec/guide as before; no new IP, user name, password or secret. | none |

## Boundary checks (read both sides)
Jenkinsfile<->scripts (flags, env names COWORK_RELEASE_MODE/BRIDGE_FROM/ROLLBACK_TO, `out/*` stash paths, exit 3 handling, evidence path) OK except 1-3 above. publish.sh<->cowork-release.sh (`--version-gate`, `--macos-artifact --out-dir`, `--verify-only`, `--verify-feed`, staged `<prefix>/darwin-aarch64/{latest,releases/<v>.json}`) OK. feed-upload.sh prefix == `cowork-release-evidence.py feed-prefix` == release.sh `endpoint_parts` (same rule, three implementations, covered by prefix tests). build manifest fields <-> check_macos_manifest (artifact, version, channel, sha256, commit, target, apple_signature.status, installer) OK. latest.json (+commit) <-> coworkDownload.ts parseCoworkFeed (vitest case added; not re-run here) and Tauri updater (platforms.<t>.{url,signature}) OK. Value traced: version tauri.conf.json -> manifest -> signature trusted comment (minisign + regex) -> releases/<v>.json -> smoke. Key id read from bytes 2..10 of the key/signature line, not the comment (test exists).

## Freshness (checked 2026-11-20)
| Item | Result |
|---|---|
| rust:1.99.1-trixie, node:24-trixie | tags resolve on Docker Hub |
| AWS CLI 2.41.2 zip | downloaded, sha256 equals the pin in cowork-tools.sh |
| @tauri-apps/cli 2.12.3 | resolves (npm latest 2.12.6: patch bump is a separate app MR) |
| tauri-plugin-updater 2.14.0 (lock) | crates.io latest 2.14.1 (same note) |
| minisign | upstream 0.12; this host's apt has 0.11-1, the Debian trixie 0.12 claim is unverified |
| Cargo.lock rust-ini 0.21.3 -> 0.21.1 | explained in T1 handoff (deep-link E0063); 0.21.3 is not yanked |

## Commands run
- `pytest -q` test_cowork_release.py test_cowork_publish.py test_cowork_release_jenkinsfile.py: 110 passed before patches; final: 115 passed.
- bash -n all 6 shell scripts OK; shellcheck: only SC2030/SC2031 info (subshell export, intended).
- `scripts/secret-scan.sh` on all changed/new files: BLOCK=0 WARN=0 (INFO fixtures). `lint-guardrails.sh`: 1 pre-existing error (config_infra.py 501 LOC).
- Red-when-reverted checked by hand for patches 2, 4, 5 and the keychain condition.

## Could NOT be verified
Real Mac build/codesign/notarize/staple, real S3 (aws stub only), real Vault, real Jenkins (plugins lock/withVault/stash, getBuildCauses, PATH+ syntax), real Linux agent first run of cowork-tools.sh (not executed here: it installs), minisign reading Tauri .sig (AD-13), vitest rerun.
