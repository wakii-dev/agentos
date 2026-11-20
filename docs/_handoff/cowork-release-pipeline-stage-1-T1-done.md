# cowork-release-pipeline — stage 1, T-1 done (TD-0423 / #423)

## Files
- NEW `scripts/ci/cowork-tauri-checks.sh` (one script for the GitLab job and Jenkins stage 1).
- `.gitlab-ci.yml`: new job `cowork-tauri-checks` (stage test, image `rust:1.99.1-trixie`, `tags: [agentos]`,
  rules only `$RUN_CI == "true"`, no cache, no `.assurance-required`); `rust-checks` SCOPE NOTE replaced by a pointer.
- `scripts/ci/assurance-unclassified-baseline.txt`: comment for family `apps/cowork/` updated (entries unchanged).
- `apps/cowork/src-tauri/` (Linux-only failures, fixed in code, no `#[allow]`/`#[ignore]`):
  1. `Cargo.lock`: `rust-ini` 0.21.3 -> 0.21.1 (adds `trim-in-place 0.1.8`). Failure: `tauri-plugin-deep-link 2.6.2`
     (Linux-only dep) does not compile against rust-ini 0.21.3 (E0063 missing `ParseOption` fields; 0.21.3 added
     fields in a patch release). 0.21.2 is yanked, so 0.21.1. `cargo update` also flipped `cssparser-macros`
     to `syn 2.0.119`; that hunk was put back to `syn 3.0.9` by hand (`cargo metadata --locked` OK) so the lock diff is only rust-ini.
     Remove the pin when deep-link releases a fix (unverified: no newer stable 2.x exists today).
  2. `src/native_install_store.rs`: `current_exe()` gated `#[cfg(any(windows, target_os = "macos"))]` like its only
     callers; on Linux it was dead code (clippy `-D warnings`).
  3. `tests/native_bridge.rs`: the two relay tests isolate the socket with `TMPDIR` + `USER`, but
     `transport::socket_base` prefers `XDG_RUNTIME_DIR` on Linux, so any box with a session (this one: `/run/user/1001`)
     got `native_app_not_running`. Both tests now also set `XDG_RUNTIME_DIR` to the temp dir.

## Script behaviour
apt packages (Tauri Debian list + libdbus-1-dev, pkg-config, python3) installed only if missing (root or sudo -n;
`COWORK_CHECKS_SKIP_APT=1` skips); `rustup component add rustfmt clippy`; `cargo fmt --check`; matrix from
`release-channels/*.json` (python3, no channel name hard-coded): (a) sandbox-block channel default debug,
(b) + `COWORK_SANDBOX_INGRESS` only if build.rs has `cowork_tunnel`, (c) each real-host channel debug with
`COWORK_RELEASE_CHANNEL=<name>`, (d) sandbox channel `--release` only if both `dist` dirs exist; placeholder
channels logged as SKIP with reason; then `bash scripts/cowork-release.sh --check-version`.

## Evidence (this Linux box, cargo 1.98.0)
- Run 1 red (deep-link E0063) -> run 2 red (dead code) -> run 3 red (native_bridge x2) -> run 4 green except
  check-version -> final run: exit 0, `ALL GREEN (2 configuration(s))`.
- Matrix result today: (a) `local` OK (lib 521 tests, plus integration 21+9+1+12), (c) `ci` OK (515 lib tests ...);
  SKIP `prod`, `uat` (updater_pending=D-3, updater_pubkey unset); SKIP (b) no `cowork_tunnel` in build.rs;
  SKIP (d) no dist dirs (needs Node webview build).
- `--check-version`: final run printed `OK --check-version` (flag exists in the parallel T-2 working copy).
- Negative test: appended `fn injected_unused_probe() {}` to a source file -> script exit 1 (clippy dead-code), file
  restored byte-identical (`cmp`).
- `bash -n` OK; shellcheck 0.11.0 (pip `shellcheck-py` in scratch venv): clean. `yaml.safe_load(.gitlab-ci.yml)` OK.
- `scripts/lint-guardrails.sh`: only BLOCK is `services/api/config_infra.py` 501 LOC, not touched by this task (pre-existing).
- `pytest scripts/ci/tests/test_assurance_{manifest,ci,bootstrap}.py`: 87 passed, 1 failed
  (`test_every_tracked_path_is_classified`, lists many unrelated paths); it fails identically with the original
  baseline file restored, so it is pre-existing, not logged as an issue yet.

## Autonomous decisions / unverified
- `--check-version` step: runs the flag; only the answer "unknown argument" is a loud SKIP (T-2 not landed in a
  checkout); any other failure is red. Tighten to hard-require after T-2 merges.
- Matrix (b) enabled by grepping build.rs for `cowork_tunnel` (spec: "only when build.rs of the branch has this cfg").
- Placeholder detection: `updater_pending` set, `updater_pubkey` null/empty, or any `<...>` string.
- Not verified: the run inside `rust:1.99.1-trixie` on the `agentos` GitLab runner and on a Jenkins agent (needs a
  RUN_CI pipeline); apt step as non-root without sudo (dies with a clear message); container has no `XDG_RUNTIME_DIR`
  (test fix covers both). Not committed; no remote touched.
