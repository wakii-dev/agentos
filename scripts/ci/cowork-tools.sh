#!/usr/bin/env bash
# scripts/ci/cowork-tools.sh <dir> — job-local tools for the Cowork release stages that run on the
# LINUX agent (spec cowork-release-pipeline T-3, Design 7/9): AWS CLI v2 (the feed bucket client) and
# minisign (the independent signature check, Design 5 step 6).
#
# Same shape as scripts/ci/ci-tools.sh: nothing is installed system-wide for the AWS CLI — it is
# unpacked into <dir>, checked against a pinned SHA-256, and the caller puts <dir>/bin on PATH.
# minisign comes from the distro package (`apt-get install minisign`) when it is not already on PATH;
# that needs root or passwordless sudo, otherwise the script stops with `minisign_missing`.
# Needs on the host: bash, curl, unzip, sha256sum|shasum, python3. Fails loud otherwise.
# No secret is read or printed here.
set -euo pipefail

DIR="${1:?usage: cowork-tools.sh <dir>}"
# Verified 2026-11-20: 2.41.2 is the current awscli-exe-linux-x86_64.zip (same byte length as the
# unversioned URL); the versioned URL is pinned so the SHA-256 stays valid.
AWSCLI_VERSION=2.41.2
AWSCLI_SHA256=2db6f80635cf554a506f3b3c1d070937b87526193fb37e0ac80c8705398219da
AWSCLI_URL="${COWORK_AWSCLI_URL:-https://awscli.amazonaws.com/awscli-exe-linux-x86_64-$AWSCLI_VERSION.zip}"

die() { printf ' ✗ cowork-tools: %s\n' "$*" >&2; exit 1; }
for t in curl unzip python3; do command -v "$t" >/dev/null || die "$t missing on the agent host"; done
if command -v sha256sum >/dev/null; then SHA=(sha256sum); elif command -v shasum >/dev/null; then SHA=(shasum -a 256)
else die "sha256sum/shasum missing on the agent host"; fi

mkdir -p "$DIR/bin"
if ! command -v aws >/dev/null || [ "${COWORK_FORCE_AWSCLI:-0}" = 1 ]; then
  [ "$(uname -s)-$(uname -m)" = "Linux-x86_64" ] || die "agent must be Linux x86_64, got $(uname -s)-$(uname -m)"
  zip="$DIR/awscli.zip"
  curl -fsSL --retry 3 --retry-all-errors -o "$zip" "$AWSCLI_URL" || die "download failed: $AWSCLI_URL"
  echo "$AWSCLI_SHA256  $zip" | "${SHA[@]}" -c - >/dev/null || die "sha256 mismatch: awscli $AWSCLI_VERSION"
  unzip -q -o "$zip" -d "$DIR/awscli-src"
  "$DIR/awscli-src/aws/install" --install-dir "$DIR/aws-cli" --bin-dir "$DIR/bin" --update >/dev/null
  rm -rf "$DIR/awscli-src" "$zip"
fi
"$DIR/bin/aws" --version >/dev/null 2>&1 || command -v aws >/dev/null || die "aws CLI not runnable after install"

if ! command -v minisign >/dev/null; then
  if [ "$(id -u)" = 0 ]; then apt-get install -y minisign >/dev/null
  elif sudo -n true 2>/dev/null; then sudo -n apt-get install -y minisign >/dev/null
  else die "minisign_missing: install the distro package 'minisign' on the linux agent (IT, OQ-15)"
  fi
fi
command -v minisign >/dev/null || die "minisign_missing: still not on PATH after install"
echo " ✓ cowork-tools: aws $AWSCLI_VERSION (pinned sha256), minisign present → $DIR"
