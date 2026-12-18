#!/usr/bin/env bash
# scripts/ci/cowork-tools.sh — the Cowork release job's tools on the macOS agent (spec cowork-release-pipeline,
# B decision 2026-11-20: every stage runs on MacStudio-iOS-Agent, no Homebrew, no sudo).
#
#   cowork-tools.sh             CHECK (what Jenkins runs): aws, minisign, node, npm, cargo must be on the
#                               job PATH (scripts/ci/cowork-env.sh). A missing one stops with
#                               `tool_missing: <name> — install: <one-line command>`. Nothing is downloaded.
#   cowork-tools.sh --install   run ONCE by a person on the Mac: installs the missing aws CLI v2, minisign and
#                               xcodegen (iOS job, #2710) into <tools dir>/bin from PINNED versions, SHA-256
#                               verified before use. The iOS job checks its own tools (cowork-ios-build.sh).
#                               No Homebrew, no sudo, nothing outside the tools dir.
# Tools dir: ${COWORK_TOOLS_DIR:-$HOME/cowork-tools}. No secret is read or printed here.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=cowork-env.sh
. "$HERE/cowork-env.sh"
TOOLS="$COWORK_TOOLS_DIR"

# Verified 2026-11-20 by downloading both files and hashing them.
AWSCLI_VERSION=2.41.2
AWSCLI_SHA256=be48f98304bd7b043921a561ce2c323c81997381ccacfca3969a6dcf86a70e03
AWSCLI_URL="https://awscli.amazonaws.com/AWSCLIV2-$AWSCLI_VERSION.pkg"
MINISIGN_VERSION=0.12
MINISIGN_SHA256=89000b19535765f9cffc65a65d64a820f433ef6db8020667f7570e06bf6aac63
MINISIGN_URL="https://github.com/jedisct1/minisign/releases/download/$MINISIGN_VERSION/minisign-$MINISIGN_VERSION-macos.zip"
# iOS job (#2710): `tauri ios init` generates the Xcode project with xcodegen and would `brew install` it when it is
# missing. Verified 2026-12-03 by downloading the release zip and hashing it.
XCODEGEN_VERSION=2.48.0
XCODEGEN_SHA256=620c9f0dc10849f94728ab5df52d225ebab8187439dd6fee1925e59e80dff892
XCODEGEN_URL="https://github.com/yonaskolb/XcodeGen/releases/download/$XCODEGEN_VERSION/xcodegen.zip"

die() { printf ' ✗ cowork-tools: %s\n' "$*" >&2; exit 1; }
say() { printf ' · cowork-tools: %s\n' "$*"; }

# One-line install hint per tool (what a person runs once on the Mac).
hint() {
  case "$1" in
    aws|minisign) printf 'bash %s/cowork-tools.sh --install' "$HERE" ;;
    cargo) printf "CARGO_HOME=%s/cargo RUSTUP_HOME=%s/rustup sh -c 'curl --proto =https --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y --profile minimal --no-modify-path'" "$TOOLS" "$TOOLS" ;;
    node|npm) printf 'unpack the Node 24 LTS darwin-arm64 tarball from https://nodejs.org/dist/latest-v24.x/ into %s/node (tar -xzf <file> -C %s/node --strip-components=1)' "$TOOLS" "$TOOLS" ;;
  esac
}

check() {
  local t missing=0
  for t in aws minisign node npm cargo; do
    if command -v "$t" >/dev/null 2>&1; then continue; fi
    printf ' ✗ tool_missing: %s — install: %s\n' "$t" "$(hint "$t")" >&2
    missing=1
  done
  [ "$missing" = 0 ] || exit 1
  say "aws, minisign, node, npm, cargo present (tools dir $TOOLS)"
}

verify_sha() {  # verify_sha <sha256> <file> <label>
  echo "$1  $2" | shasum -a 256 -c - >/dev/null 2>&1 || die "sha256 mismatch: $3 (nothing installed)"
}

install_all() {
  [ "$(uname -s)-$(uname -m)" = "Darwin-arm64" ] || die "--install is for the macOS arm64 agent, got $(uname -s)-$(uname -m)"
  command -v curl >/dev/null && command -v unzip >/dev/null && command -v pkgutil >/dev/null || die "curl, unzip and pkgutil are expected on macOS"
  mkdir -p "$TOOLS/bin"
  # Not `local`: the EXIT trap runs after this function returns, and under `set -u` an unset local made a good
  # install exit 1 (#3023).
  work="$(mktemp -d "$TOOLS/.dl.XXXXXX")"
  trap 'rm -rf "${work:-}"' EXIT
  if ! command -v minisign >/dev/null 2>&1; then
    curl -fsSL --retry 3 -o "$work/minisign.zip" "$MINISIGN_URL" || die "download failed: $MINISIGN_URL"
    verify_sha "$MINISIGN_SHA256" "$work/minisign.zip" "minisign $MINISIGN_VERSION"
    unzip -q -o "$work/minisign.zip" minisign -d "$work/ms"
    install -m 755 "$work/ms/minisign" "$TOOLS/bin/minisign"
    say "minisign $MINISIGN_VERSION installed (pinned sha256)"
  fi
  if ! command -v xcodegen >/dev/null 2>&1; then
    curl -fsSL --retry 3 -o "$work/xcodegen.zip" "$XCODEGEN_URL" || die "download failed: $XCODEGEN_URL"
    verify_sha "$XCODEGEN_SHA256" "$work/xcodegen.zip" "xcodegen $XCODEGEN_VERSION"
    unzip -q -o "$work/xcodegen.zip" -d "$work/xg"
    # The binary reads its templates from ../share/xcodegen next to it: keep the folder whole.
    [ -x "$work/xg/xcodegen/bin/xcodegen" ] || die "xcodegen $XCODEGEN_VERSION: unexpected zip layout (no xcodegen/bin/xcodegen)"
    rm -rf "$TOOLS/xcodegen"
    mv "$work/xg/xcodegen" "$TOOLS/xcodegen"
    ln -sf "$TOOLS/xcodegen/bin/xcodegen" "$TOOLS/bin/xcodegen"
    say "xcodegen $XCODEGEN_VERSION installed (pinned sha256)"
  fi
  # iOS job: the Rust standard library for iPhone, in the job's own rustup (never at build time).
  if command -v rustup >/dev/null 2>&1; then
    rustup target add aarch64-apple-ios >/dev/null || die "rustup target add aarch64-apple-ios failed"
    say "rust target aarch64-apple-ios present"
  fi
  if ! command -v aws >/dev/null 2>&1; then
    curl -fsSL --retry 3 -o "$work/awscli.pkg" "$AWSCLI_URL" || die "download failed: $AWSCLI_URL"
    verify_sha "$AWSCLI_SHA256" "$work/awscli.pkg" "awscli $AWSCLI_VERSION"
    # Expand only: the .pkg is unpacked to a folder, its installer scripts never run (no sudo, no /usr/local).
    pkgutil --expand-full "$work/awscli.pkg" "$work/awscli-x" >/dev/null
    [ -x "$work/awscli-x/aws-cli.pkg/Payload/aws-cli/aws" ] || die "awscli $AWSCLI_VERSION: unexpected pkg layout (no aws-cli.pkg/Payload/aws-cli/aws)"
    rm -rf "$TOOLS/aws-cli"
    mv "$work/awscli-x/aws-cli.pkg/Payload/aws-cli" "$TOOLS/aws-cli"
    ln -sf "$TOOLS/aws-cli/aws" "$TOOLS/bin/aws"
    say "aws CLI $AWSCLI_VERSION installed (pinned sha256)"
  fi
  PATH="$TOOLS/bin:$PATH"
  aws --version >/dev/null 2>&1 || die "aws CLI not runnable after install"
  say "done; now run: bash $HERE/cowork-tools.sh"
}

case "${1:-}" in
  "") check ;;
  --install) install_all ;;
  *) die "unknown argument: $1" ;;
esac
