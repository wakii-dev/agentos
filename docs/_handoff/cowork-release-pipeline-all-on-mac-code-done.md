# cowork-release-pipeline — all stages on the macOS agent: code handoff

B decision 2026-11-20: job `cowork-release-ci` runs every stage on `MacStudio-iOS-Agent`; no Linux agent.
Not committed, not pushed. Docs/spec/ADR are the other agent's (`...-all-on-mac-docs-done.md`).

## Files changed
- `infra/jenkins/cowork-release-ci.Jenkinsfile`: one pipeline-level `agent { label MACOS_AGENT }`, `LINUX_AGENT`, per-stage agents, `beforeAgent`, all stash/unstash and `PATH+COWORK` removed (one workspace). `withVault` only in stage 4 publish, after the stage 2 version gate; build stage keeps `lock('mac-studio-signing')`, no Vault/S3/updater credential; `post { always }` cleanup in build and publish. Parameters, `triggeredBy` + changeset `when`, branch guard unchanged. Publish/smoke call `bash scripts/ci/cowork-tools.sh` (check, no argument).
- NEW `scripts/ci/cowork-env.sh` (sourced): `${COWORK_TOOLS_DIR:-$HOME/cowork-tools}` -> PATH (node/bin, cargo/bin, bin), CARGO_HOME, RUSTUP_HOME. Sourced by macos-build, publish, tools, tauri-checks, feed-upload.
- `scripts/ci/cowork-tools.sh`: rewritten. Default = check aws, minisign, node, npm, cargo, fail loud `tool_missing: <name> — install: <cmd>`. `--install` (human, once, Darwin-arm64 only) installs aws + minisign. Linux/apt branches deleted.
- `scripts/ci/cowork-macos-build.sh`: TOOLS block replaced by sourcing env.sh; build now deletes the previous `out/` artifacts/manifest/evidence first (one workspace, no stale publish).
- `scripts/ci/cowork-publish.sh`: `shasum -a 256` only; cleanup also removes `.cowork-build-tmp` (the persistent `~/cowork-tools` is never deleted).
- `scripts/ci/cowork-tauri-checks.sh`: sources env.sh; `~/.cargo/bin` appended (not prepended); empty-`sudo[@]` guarded for bash 3.2. apt step is already a no-op without `dpkg-query` (macOS); `rustup component add rustfmt clippy` already there (idempotent). Kept apt branch because the GitLab MR job `cowork-tauri-checks` still uses this script on Linux.
- `scripts/cowork/feed-upload.sh`: env.sh, `shasum` only, `mktemp -d` with a template, guarded `ARTIFACTS` loop. `scripts/cowork-release.sh`: no change needed (audited).
- Tests: `test_cowork_release_jenkinsfile.py` rewritten; `test_cowork_publish.py` (COPY list, tools pin/check/refuse-off-Mac tests, stale-out test); NEW `test_cowork_macos_portability.py`.

## One-time install on the Mac (pinned, SHA-256 verified by real download 2026-11-20)
Minisign 0.12 `minisign-0.12-macos.zip` sha256 `89000b19535765f9cffc65a65d64a820f433ef6db8020667f7570e06bf6aac63` (single arm64 Mach-O).
AWS CLI 2.41.2 `AWSCLIV2-2.41.2.pkg` sha256 `be48f98304bd7b043921a561ce2c323c81997381ccacfca3969a6dcf86a70e03`; its Payload (read here, not run) is `aws-cli/aws` (PyInstaller onedir), so `pkgutil --expand-full` yields `aws-cli.pkg/Payload/aws-cli/aws`. Chosen over a pip venv: AWS CLI v2 is not on PyPI.
One line: `bash scripts/ci/cowork-tools.sh --install`. Equivalent manual commands:
```
T=$HOME/cowork-tools; mkdir -p $T/bin $T/dl; cd $T/dl
curl -fsSLO https://github.com/jedisct1/minisign/releases/download/0.12/minisign-0.12-macos.zip
echo "89000b19535765f9cffc65a65d64a820f433ef6db8020667f7570e06bf6aac63  minisign-0.12-macos.zip" | shasum -a 256 -c - && unzip -o minisign-0.12-macos.zip minisign && install -m 755 minisign $T/bin/minisign
curl -fsSLO https://awscli.amazonaws.com/AWSCLIV2-2.41.2.pkg
echo "be48f98304bd7b043921a561ce2c323c81997381ccacfca3969a6dcf86a70e03  AWSCLIV2-2.41.2.pkg" | shasum -a 256 -c - && pkgutil --expand-full AWSCLIV2-2.41.2.pkg x && rm -rf $T/aws-cli && mv x/aws-cli.pkg/Payload/aws-cli $T/aws-cli && ln -sf $T/aws-cli/aws $T/bin/aws
cd $T && rm -rf dl
```
Rust: `CARGO_HOME=$T/cargo RUSTUP_HOME=$T/rustup sh -c 'curl --proto =https --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y --profile minimal --no-modify-path'`; Node 24 tarball unpacked into `$T/node` (strip-components=1). Pre-existing, installed by IT.

## Exit gate (run here, output seen)
- pytest 4 files: `153 passed`. `bash -n` on all 7 scripts: clean. `ruff check scripts/ci/`: All checks passed (one import-order autofix in the new test).
- `lint-guardrails.sh`: only `BLOCKED services/api/config_infra.py (501 LOC)` (pre-existing). `secret-scan.sh` on my files: BLOCK=0 WARN=0 CLEAN.
- Mutations: `withVault` inserted into the build stage -> `test_vault_only_in_the_publish_stage_after_the_gate` + `test_macos_stage` red; `mapfile` appended to cowork-publish.sh -> portability test red. Both restored byte-for-byte (`cmp`), suite back to 153 passed.

## NOT verified here (need the real Mac / Jenkins)
bash 3.2 behaviour (only grep-checked, no 3.2 here); `pkgutil --expand-full` of the pkg and that `aws` runs from `$T/aws-cli` via symlink; minisign binary runs (arm64, not run on this Linux box); clippy/rustfmt add and the crate tests on macOS; Vault/S3 reachability from the Mac; Jenkins semantics of top-level agent + nested `lock` + `when` (never ran); minisign reading a Tauri `.sig`. `--install` is untested except its Linux refusal.

## Commands for a human on the Mac, stage by stage (agent user, repo checkout)
1. `bash scripts/ci/cowork-tools.sh --install && bash scripts/ci/cowork-tools.sh`
2. Stage 1: `bash scripts/ci/cowork-tauri-checks.sh`
3. Stage 2: `bash scripts/ci/cowork-publish.sh --gate macos ci; echo rc=$?` (0 publish, 3 already published)
4. Stage 3: `APPLE_SIGNING_IDENTITY='Developer ID Application: ...' bash scripts/ci/cowork-macos-build.sh --unnotarized` then `--cleanup`
5. Dry-run: `COWORK_RELEASE_DRY_RUN=1 bash scripts/ci/cowork-publish.sh --dry-run macos ci`
6. Stage 4 only through Jenkins (needs Vault); then stage 5: `bash scripts/ci/cowork-publish.sh --smoke macos ci`.
Or run the job with `COWORK_RELEASE_DRY_RUN=1` first.

## Known limits
Whole job holds the shared Mac executor for its duration; `lock('mac-studio-signing')` covers only the build stage. Workspace is shared, so isolation is by stage (no secret in stages 1-3) and by cleanup, not by host. `npm ci` output stays in the workspace. Tool versions of node/cargo are not pinned by this job.
