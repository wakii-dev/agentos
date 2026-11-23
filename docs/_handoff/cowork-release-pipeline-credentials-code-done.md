# cowork-release-pipeline — publish stage uses Jenkins credentials (code stage done)

B 2026-11-20: the Jenkins has no HashiCorp Vault plugin, so stage 4 (publish) binds Jenkins credentials with `withCredentials` instead of `withVault`.

## Changed
- `infra/jenkins/cowork-release-ci.Jenkinsfile`: `withVault` replaced by one `withCredentials(creds)`, list built in Groovy. Removed `COWORK_UPDATER_KEY_PATH_CI` / `COWORK_UPDATER_PREV_KEY_PATH_CI` and their `error(...)` checks. Comments updated.
- `scripts/ci/cowork-publish.sh`: three comments only (no behaviour change). `feed-upload.sh` had no Vault wording; untouched. `COWORK_FEED_S3_ENDPOINT_CI` stays a non-secret job environment variable.
- `scripts/ci/tests/test_cowork_release_jenkinsfile.py`: Vault invariant rewritten as the credential invariant; new test for types and env names; bridge/rollback test adapted.

## Credential IDs (IT creates them)
| Credential id | Type | Env | Modes |
|---|---|---|---|
| `cowork-s3-release` | Username with password | `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` | all |
| `cowork-updater-key-ci` | Secret text | `TAURI_SIGNING_PRIVATE_KEY` | publish, bridge |
| `cowork-updater-key-password-ci` | Secret text | `TAURI_SIGNING_PRIVATE_KEY_PASSWORD` | publish, bridge |
| `cowork-updater-key-prev` | Secret text | `COWORK_PREV_TAURI_SIGNING_PRIVATE_KEY` | bridge |
| `cowork-updater-key-password-prev` | Secret text | `COWORK_PREV_TAURI_SIGNING_PRIVATE_KEY_PASSWORD` | bridge |

## Invariants kept (tested)
Credentials only in stage 4, after the version gate; stages 1-3 and the dry-run bind none; stage 3 binds only `cowork-apple-notary-api` + `cowork-build-keychain`; tools + `npm ci --ignore-scripts` before the bind; `post { always }` cleanup; no `set -x`; no Groovy interpolation of a credential into `sh`; `withVault` absent from the file.

## Verified
- pytest (release, publish, jenkinsfile, macos_portability): 158 passed. ruff scripts/ci: clean. `bash -n` OK.
- Mutations: `withCredentials(creds)` -> `withVault(creds)` red (2 tests); notary list + `cowork-s3-release` red.
- Real Jenkins linter (`pipeline-model-converter/validate`): "Jenkinsfile successfully validated."

## Not verified
- A real publish run; the Jenkins run itself.
- Credentials Binding of a multi-line updater key as Secret text (newlines preserved by `string()`; confirm on the first run).
- That IT has created the credentials with these ids.
