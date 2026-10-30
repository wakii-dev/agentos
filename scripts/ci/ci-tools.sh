#!/usr/bin/env bash
# scripts/ci/ci-tools.sh <dir> — job-local CLI tools for `deploy-eks` (spec ci-deploy-eks, #1570).
#
# Works on a SHELL executor (where `image:` is ignored and nothing may be installed system-wide —
# the shared `goric` runner, until #1593) and on a docker executor (AgentOS's own runner, tag
# `agentos`). Either way nothing# may be installed system-wide. So kubectl, the docker CLI and the buildx plugin — CLIENTS only,
# the BuildKit daemon runs in EKS (#1568) — are downloaded into <dir>, each checked against a
# pinned sha256, and the caller puts <dir>/bin on PATH and DOCKER_CLI_PLUGIN_DIR=<dir>/cli-plugins.
# Needs on the host: bash, curl, tar, sha256sum|shasum, python3, git. Fails loud otherwise.
set -euo pipefail

DIR="${1:?usage: ci-tools.sh <dir>}"
KUBECTL_VERSION=v1.35.10
KUBECTL_SHA256=c49a28f1f4efc4d475ed05f47f2ce8e563bf7bef69ed77fe1b924ea6d83b6327
DOCKER_VERSION=29.9.2
DOCKER_SHA256=9ac225999fd5e863f7694c728ef23d480616b1e5639328fa309befd4243d69eb
BUILDX_VERSION=v0.38.1
BUILDX_SHA256=e25d5cd675092bb5d1d03632fdc46cdf3fede7b514dc5f023a105e00d3ce5ad4

die() { printf ' ✗ ci-tools: %s\n' "$*" >&2; exit 1; }
for t in curl tar python3 git; do command -v "$t" >/dev/null || die "$t missing on the runner host"; done
if command -v sha256sum >/dev/null; then SHA=(sha256sum); elif command -v shasum >/dev/null; then SHA=(shasum -a 256)
else die "sha256sum/shasum missing on the runner host"; fi

fetch() {  # fetch <url> <out> <sha256>
  curl -fsSL --retry 3 --retry-all-errors -o "$2" "$1" || die "download failed: $1"
  echo "$3  $2" | "${SHA[@]}" -c - >/dev/null || die "sha256 mismatch: $1"
}

mkdir -p "$DIR/bin" "$DIR/cli-plugins"
[ "$(uname -s)-$(uname -m)" = "Linux-x86_64" ] || die "runner must be Linux x86_64, got $(uname -s)-$(uname -m)"

fetch "https://dl.k8s.io/release/$KUBECTL_VERSION/bin/linux/amd64/kubectl" "$DIR/bin/kubectl" "$KUBECTL_SHA256"
fetch "https://download.docker.com/linux/static/stable/x86_64/docker-$DOCKER_VERSION.tgz" "$DIR/docker.tgz" "$DOCKER_SHA256"
tar -xzf "$DIR/docker.tgz" -C "$DIR" docker/docker && mv "$DIR/docker/docker" "$DIR/bin/docker"
rm -rf "$DIR/docker" "$DIR/docker.tgz"
fetch "https://github.com/docker/buildx/releases/download/$BUILDX_VERSION/buildx-$BUILDX_VERSION.linux-amd64" \
  "$DIR/cli-plugins/docker-buildx" "$BUILDX_SHA256"
chmod +x "$DIR/bin/kubectl" "$DIR/bin/docker" "$DIR/cli-plugins/docker-buildx"
echo " ✓ ci-tools: kubectl $KUBECTL_VERSION, docker CLI $DOCKER_VERSION, buildx $BUILDX_VERSION → $DIR"
