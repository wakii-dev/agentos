#!/usr/bin/env bash
# scripts/ci/cowork-tauri-checks.sh — lint + test the Cowork Tauri crate on Linux (GitLab MR job) and macOS (Jenkins, TD-0423 / #423,
# spec cowork-release-pipeline R-2, §Design 13).
#
# ONE script, two callers: the GitLab MR job `cowork-tauri-checks` (opt-in RUN_CI=true) and stage 1
# of the Jenkins job `cowork-release-ci` (macOS agent: no apt, `dpkg-query` is absent so step 1 is a no-op).
# It also runs on a developer Linux box.
#
#   0. (rustup) clippy + rustfmt are added when missing: the macOS toolchain is installed --profile minimal;
#   1. install the Debian system packages the crate links against (idempotent; skipped when
#      present; needs root or passwordless sudo only when something is missing);
#   2. cargo fmt --check;
#   3. per build configuration of the channel matrix (built from apps/cowork/release-channels/*.json,
#      no channel name hard-coded here): cargo clippy --all-targets --locked -- -D warnings and
#      cargo test --locked;
#   4. bash scripts/cowork-release.sh --check-version (one version in five files, R-6).
#
# Matrix (a) channel with a `sandbox` block, default debug build (cfg cowork_sandbox)
#        (b) same channel + COWORK_SANDBOX_INGRESS (cfg cowork_tunnel) — only if build.rs knows it
#        (c) every other channel with a real host, debug, COWORK_RELEASE_CHANNEL=<name>
#        (d) the sandbox channel with --release — only if the webview dist folders exist
#   A channel that still carries a placeholder is not built; its name and the reason are logged.
#
# Env: COWORK_CHECKS_SKIP_APT=1 never touches apt (caller guarantees the packages).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
CRATE="$ROOT/apps/cowork/src-tauri"
CHANNELS_DIR="$ROOT/apps/cowork/release-channels"
# Job tools (macOS agent: ~/cowork-tools) first, then a developer's own ~/.cargo/bin.
. "$ROOT/scripts/ci/cowork-env.sh"
export PATH="$PATH:$HOME/.cargo/bin"

# Tauri's Debian list + libdbus/pkg-config (Cargo.lock: libdbus-sys <- dbus <- tao) + python3
# (matrix + --check-version). Spec §Design 13.
APT_PACKAGES=(
  libwebkit2gtk-4.1-dev build-essential curl wget file libxdo-dev libssl-dev
  libayatana-appindicator3-dev librsvg2-dev libdbus-1-dev pkg-config python3
)

log() { printf '[cowork-tauri-checks] %s\n' "$*"; }
die() { printf '[cowork-tauri-checks] FAIL: %s\n' "$*" >&2; exit 1; }

install_packages() {
  [[ "${COWORK_CHECKS_SKIP_APT:-0}" == "1" ]] && { log "apt skipped (COWORK_CHECKS_SKIP_APT=1)"; return; }
  command -v dpkg-query >/dev/null || { log "no dpkg: not Debian-like, assuming packages are present"; return; }
  local missing=() p
  for p in "${APT_PACKAGES[@]}"; do
    dpkg-query -W -f='${Status}' "$p" 2>/dev/null | grep "install ok installed" >/dev/null || missing+=("$p")
  done
  if [[ ${#missing[@]} -eq 0 ]]; then log "system packages present"; return; fi
  log "installing missing packages: ${missing[*]}"
  local sudo=()
  if [[ "$(id -u)" != "0" ]]; then
    if ! { command -v sudo >/dev/null && sudo -n true 2>/dev/null; }; then
      die "need root or passwordless sudo to install: ${missing[*]}"
    fi
    sudo=(sudo -n)
  fi
  ${sudo[@]+"${sudo[@]}"} env DEBIAN_FRONTEND=noninteractive apt-get update -qq
  ${sudo[@]+"${sudo[@]}"} env DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends "${missing[@]}"
}

# Prints one line per channel file: <name>\t<sandbox|real|placeholder>\t<reason>
channel_matrix() {
  python3 -I - "$CHANNELS_DIR" <<'PY'
import glob, json, os, sys

def strings(node):
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for v in node.values():
            yield from strings(v)
    elif isinstance(node, list):
        for v in node:
            yield from strings(v)

for path in sorted(glob.glob(os.path.join(sys.argv[1], "*.json"))):
    name = os.path.basename(path)[:-5]
    doc = json.load(open(path, encoding="utf-8"))
    if doc.get("updater_pending") or doc.get("updater_pubkey") in (None, ""):
        why = "updater_pending=%s, updater_pubkey unset" % doc.get("updater_pending")
        print(f"{name}\tplaceholder\t{why}")
    elif any("<" in s and ">" in s for s in strings(doc)):
        print(f"{name}\tplaceholder\thost still a <...> placeholder (release_channel_placeholder)")
    elif doc.get("sandbox"):
        print(f"{name}\tsandbox\t")
    else:
        print(f"{name}\treal\t")
PY
}

# run_cfg <label> <one NAME=value or empty> <extra cargo profile args...>
run_cfg() {
  local label="$1" envs="$2"; shift 2
  log "=== $label: clippy ==="
  (cd "$CRATE" && env ${envs:+"$envs"} cargo clippy --all-targets --locked "$@" -- -D warnings) || die "clippy failed ($label)"
  log "=== $label: test ==="
  (cd "$CRATE" && env ${envs:+"$envs"} cargo test --locked "$@") || die "cargo test failed ($label)"
  log "OK $label"
}

main() {
  install_packages
  command -v cargo >/dev/null || die "cargo not found (expected rust toolchain in PATH or ~/.cargo/bin)"
  if command -v rustup >/dev/null; then rustup component add rustfmt clippy >/dev/null 2>&1 || die "rustup component add rustfmt clippy"; fi
  log "$(cargo --version)"

  [[ -d "$CRATE" ]] || die "crate not found: $CRATE"
  local matrix; matrix="$(channel_matrix)" || die "cannot read $CHANNELS_DIR/*.json"
  [[ -n "$matrix" ]] || die "no channel files in $CHANNELS_DIR"

  log "=== fmt ==="
  (cd "$CRATE" && cargo fmt --check) || die "cargo fmt --check failed"

  local ran=0 name kind reason sandbox_name=""
  while IFS=$'\t' read -r name kind reason; do
    if [[ "$kind" == "placeholder" ]]; then log "SKIP channel '$name': $reason"; fi
    if [[ "$kind" == "sandbox" && -z "$sandbox_name" ]]; then sandbox_name="$name"; fi
  done <<<"$matrix"

  if [[ -n "$sandbox_name" ]]; then
    run_cfg "(a) channel '$sandbox_name' debug default" "" ; ran=$((ran + 1))
    if grep -q 'cowork_tunnel' "$CRATE/build.rs"; then
      run_cfg "(b) channel '$sandbox_name' + COWORK_SANDBOX_INGRESS" "COWORK_SANDBOX_INGRESS=127.0.0.1:8443"; ran=$((ran + 1))
    else
      log "SKIP (b) sandbox ingress: build.rs has no cfg(cowork_tunnel) on this branch"
    fi
  else
    log "SKIP (a)/(b): no channel with a sandbox block"
  fi
  while IFS=$'\t' read -r name kind reason; do
    [[ "$kind" == "real" ]] || continue
    run_cfg "(c) channel '$name' debug" "COWORK_RELEASE_CHANNEL=$name"; ran=$((ran + 1))
  done <<<"$matrix"
  if [[ -n "$sandbox_name" ]]; then
    if [[ -d "$ROOT/apps/cowork/dist" && -d "$ROOT/apps/cowork-extension/dist" ]]; then
      run_cfg "(d) channel '$sandbox_name' --release" "COWORK_RELEASE_CHANNEL=$sandbox_name" --release; ran=$((ran + 1))
    else
      log "SKIP (d) --release: apps/cowork/dist or apps/cowork-extension/dist not built (needs Node webview build; build_extension.rs requires dist in release)"
    fi
  fi
  [[ "$ran" -gt 0 ]] || die "matrix produced no build configuration"

  # One version in five files (spec R-6): any drift, or a script that no longer knows the flag, is red.
  log "=== cowork-release.sh --check-version ==="
  (cd "$ROOT" && bash scripts/cowork-release.sh --check-version) || die "--check-version failed"
  log "OK --check-version"
  log "ALL GREEN ($ran configuration(s))"
}

main "$@"
