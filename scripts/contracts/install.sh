#!/usr/bin/env bash
# install.sh — put the pinned codegen toolchain next to the contracts, once.
#
# Every version is pinned, in three lockfiles that live in this directory:
#   package-lock.json   TypeScript side (openapi-typescript, json-schema-to-typescript, tsc, ajv)
#   requirements.txt    Python side (datamodel-code-generator, pydantic)
#   TYPIFY_VERSION      Rust side (cargo-typify), below
# After this runs, `make contracts-gen` works offline: nothing is fetched at
# generation time, so a contract change is never blocked by a registry outage
# and never silently picks up a different generator version.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$HERE"

# Pinned Rust generator. cargo-typify 0.8.0 is the latest STABLE release
# (0.10.0-alpha.2 exists but is a pre-release; a code generator whose output is
# committed is the last place to take an alpha).
TYPIFY_VERSION="0.8.0"

# Minimum Python for the generated models: they use PEP 604 unions and
# str-enums, and the services they land in target 3.12.
PY_MIN_MINOR=12

info() { printf '[contracts/install] %s\n' "$*"; }
die() {
  printf '[contracts/install] ERROR — %s\n' "$*" >&2
  exit 1
}

# ── TypeScript ──────────────────────────────────────────────────────────────
command -v npm >/dev/null 2>&1 || die "npm not found — install Node 22 or newer"
info "npm ci (from package-lock.json)"
npm ci --no-audit --no-fund >/dev/null
info "openapi-typescript $(./node_modules/.bin/openapi-typescript --version)"

# ── Python ──────────────────────────────────────────────────────────────────
PY=""
for candidate in python3.12 python3.13 python3.14 python3; do
  if command -v "$candidate" >/dev/null 2>&1; then
    minor="$("$candidate" -c 'import sys; print(sys.version_info[1])')"
    major="$("$candidate" -c 'import sys; print(sys.version_info[0])')"
    if [ "$major" = "3" ] && [ "$minor" -ge "$PY_MIN_MINOR" ]; then
      PY="$candidate"
      break
    fi
  fi
done
[ -n "$PY" ] || die "no python3.$PY_MIN_MINOR+ on PATH — the generated models need it"

if [ ! -x .venv/bin/python ]; then
  info "creating .venv with $PY ($("$PY" -V 2>&1))"
  "$PY" -m venv .venv
fi
info "pip install -r requirements.txt"
./.venv/bin/python -m pip install --quiet --upgrade pip
./.venv/bin/python -m pip install --quiet -r requirements.txt
info "$(./.venv/bin/datamodel-codegen --version)"

# ── Rust ────────────────────────────────────────────────────────────────────
if ! command -v cargo >/dev/null 2>&1; then
  if [ -x "$HOME/.cargo/bin/cargo" ]; then
    PATH="$HOME/.cargo/bin:$PATH"
    export PATH
  else
    die "cargo not found — install the Rust toolchain via rustup"
  fi
fi

installed=""
if command -v cargo-typify >/dev/null 2>&1; then
  installed="$(cargo typify --version 2>/dev/null | awk '{print $NF}')"
fi
if [ "$installed" = "$TYPIFY_VERSION" ]; then
  info "cargo-typify $TYPIFY_VERSION already installed"
else
  info "cargo install cargo-typify --version $TYPIFY_VERSION --locked (compiles from source, takes a while)"
  cargo install cargo-typify --version "$TYPIFY_VERSION" --locked
fi
command -v rustfmt >/dev/null 2>&1 || die "rustfmt not found — install it with: rustup component add rustfmt"

info "ready — run: make contracts-gen"
