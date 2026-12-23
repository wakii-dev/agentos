#!/usr/bin/env bash
# gen.sh — regenerate the TypeScript, Python and Rust clients from contracts/.
#
# The contract is the YAML and the JSON Schemas under contracts/. Everything in
# contracts/generated/ is output: committed so a reviewer sees the shape change
# in the diff, but never hand-edited. `make contracts-check` runs this and then
# fails if the working tree moved, which is what turns "we wrote it down" into
# "the code and the contract cannot disagree".
#
# Offline after install: every tool is resolved from scripts/contracts/
# (node_modules, .venv) or the Rust toolchain. Nothing is fetched at generation
# time. Run scripts/contracts/install.sh once to put them there.
#
# bash 3.2 safe (macOS default): no associative arrays, no mapfile.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$HERE/../.." && pwd)"
cd "$REPO_ROOT"

NODE_BIN="$HERE/node_modules/.bin"
VENV_BIN="$HERE/.venv/bin"
BUNDLE="tmp/contracts/agentos-contracts.bundle.json"

OPENAPI_SPEC="contracts/openapi/agentos-core.yaml"
OUT_TS_DIR="contracts/generated/ts"
OUT_PY_DIR="contracts/generated/python"
OUT_RS_DIR="contracts/generated/rust"

info() { printf '[contracts/gen] %s\n' "$*"; }
die() {
  printf '[contracts/gen] ERROR — %s\n' "$*" >&2
  exit 1
}

# ── toolchain preflight (fail loud, never silently skip a language) ──────────
need_file() { [ -x "$1" ] || die "$2 not found at $1 — run: bash scripts/contracts/install.sh"; }

need_file "$NODE_BIN/openapi-typescript" "openapi-typescript"
need_file "$VENV_BIN/datamodel-codegen" "datamodel-codegen"
[ -d "$HERE/node_modules/json-schema-to-typescript" ] ||
  die "json-schema-to-typescript not installed — run: bash scripts/contracts/install.sh"

# cargo-typify may sit in ~/.cargo/bin without being on a non-interactive PATH.
if ! command -v cargo-typify >/dev/null 2>&1; then
  if [ -x "$HOME/.cargo/bin/cargo-typify" ]; then
    PATH="$HOME/.cargo/bin:$PATH"
    export PATH
  else
    die "cargo-typify not found — run: bash scripts/contracts/install.sh"
  fi
fi
command -v rustfmt >/dev/null 2>&1 || die "rustfmt not found (ships with rustup) — needed to syntax-check generated Rust"

mkdir -p "$OUT_TS_DIR" "$OUT_PY_DIR" "$OUT_RS_DIR" tmp/contracts

# ── banner ──────────────────────────────────────────────────────────────────
# Same words in all three languages. A person opening any generated file should
# learn, in the first five lines, that editing it is pointless.
banner_body() {
  cat <<'EOF'
GENERATED FILE — DO NOT EDIT.

Source of truth: contracts/openapi/*.yaml + contracts/schemas/*.schema.json
Regenerate:      make contracts-gen
Drift gate:      make contracts-check   (regenerates, then fails on any diff)

Hand-editing this file breaks the one guarantee it exists for: that
TypeScript, Python and Rust describe the same bytes on the wire. Change the
contract instead, regenerate, and commit both halves together.
EOF
}

prepend_banner() {
  target="$1"
  # block = /* … */ (TypeScript) · hash = # … (Python) · line = // … (Rust).
  # Rust needs line comments: its block comments NEST, and the banner mentions
  # paths like contracts/openapi/*.yaml whose "/*" would open a nested comment
  # that never closes.
  style="$2"
  [ -f "$target" ] || die "expected generated file $target"
  tmp_banner="tmp/contracts/.banner.$$"
  case "$style" in
  hash) banner_body | sed 's/^/# /; s/[[:space:]]*$//' >"$tmp_banner" ;;
  line) banner_body | sed 's|^|// |; s/[[:space:]]*$//' >"$tmp_banner" ;;
  block)
    {
      printf '/*\n'
      banner_body | sed 's/^/ * /; s/[[:space:]]*$//'
      printf ' */\n'
    } >"$tmp_banner"
    ;;
  *) die "unknown banner style: $style" ;;
  esac
  printf '\n' >>"$tmp_banner"
  cat "$tmp_banner" "$target" >"$target.withbanner"
  mv "$target.withbanner" "$target"
  rm -f "$tmp_banner"
}

# ── -1. publish the schemas whose owner is Python code (#1608) ──────────────
# A hand-run dump goes stale the first time its owner changes; dumping here makes
# `make contracts-check` fail on an owner change that was not re-published.
"$VENV_BIN/python" "$HERE/dump-owned.py" >/dev/null
info "json <- python owners -> contracts/schemas (dump-owned.py)"

# ── 0. bundle the JSON Schemas into one self-contained document ─────────────
node "$HERE/bundle.mjs"

# ── 1. TypeScript ───────────────────────────────────────────────────────────
# --alphabetize keeps the output order independent of document order, so an
# unrelated reshuffle of the YAML does not show up as a diff in the client.
"$NODE_BIN/openapi-typescript" "$OPENAPI_SPEC" \
  --output "$OUT_TS_DIR/openapi.ts" \
  --root-types \
  --alphabetize >/dev/null
prepend_banner "$OUT_TS_DIR/openapi.ts" block
info "ts  <- openapi -> $OUT_TS_DIR/openapi.ts"

node "$HERE/gen-ts-schemas.mjs" >/dev/null
prepend_banner "$OUT_TS_DIR/schemas.ts" block
info "ts  <- schemas -> $OUT_TS_DIR/schemas.ts"

# ── 2. Python (pydantic v2) ─────────────────────────────────────────────────
# --disable-timestamp and an explicit --formatters are what make this
# reproducible: without them the header carries a clock and the formatter
# default is free to change under us on the next upgrade.
PY_COMMON="--output-model-type pydantic_v2.BaseModel --target-python-version 3.12 \
--disable-timestamp --formatters builtin --use-annotated --field-constraints \
--use-standard-collections --use-union-operator --use-schema-description --use-field-description"

# shellcheck disable=SC2086  # intentional word splitting of the shared flag list
"$VENV_BIN/datamodel-codegen" \
  --input "$OPENAPI_SPEC" --input-file-type openapi \
  --output "$OUT_PY_DIR/openapi_models.py" $PY_COMMON
prepend_banner "$OUT_PY_DIR/openapi_models.py" hash
info "py  <- openapi -> $OUT_PY_DIR/openapi_models.py"

# shellcheck disable=SC2086
"$VENV_BIN/datamodel-codegen" \
  --input "$BUNDLE" --input-file-type jsonschema \
  --output "$OUT_PY_DIR/schemas.py" $PY_COMMON
prepend_banner "$OUT_PY_DIR/schemas.py" hash
info "py  <- schemas -> $OUT_PY_DIR/schemas.py"

# ── 3. Rust (serde) ─────────────────────────────────────────────────────────
# Only the JSON Schemas: the Rust layers (Edge Gateway, Cowork host) speak
# frames, not the core HTTP API, so generating an HTTP client for them would be
# dead code with a maintenance cost.
cargo typify "$BUNDLE" --output "$OUT_RS_DIR/schemas.rs" --no-builder >/dev/null
# typify's own inner allows do not cover two lints its output trips on the worker-pack
# schema (a manual Default on a 1-variant-default enum; a step enum whose variants differ
# in size). Generated code is not ours to restyle, and every crate that mounts the file
# (edge-gateway, cowork) runs clippy -D warnings — so the allows go next to typify's.
"$VENV_BIN/python" - "$OUT_RS_DIR/schemas.rs" <<'PY'
import sys
path = sys.argv[1]
lines = open(path, encoding="utf-8").read().split("\n")
last = max(i for i, l in enumerate(lines) if l.startswith("#![allow(clippy::"))
extra = ["#![allow(clippy::derivable_impls)]", "#![allow(clippy::large_enum_variant)]"]
lines[last + 1:last + 1] = [x for x in extra if x not in lines]
open(path, "w", encoding="utf-8").write("\n".join(lines))
PY
prepend_banner "$OUT_RS_DIR/schemas.rs" line
info "rs  <- schemas -> $OUT_RS_DIR/schemas.rs"

# ── 4. the generated code must actually be valid in its own language ────────
# A generator can happily emit something that does not parse; catching that here
# keeps a broken client from being committed and blamed on the consumer later.
(cd "$HERE" && ./node_modules/.bin/tsc --noEmit --project tsconfig.check.json)
info "ts  typecheck ok (tsc --noEmit)"

"$VENV_BIN/python" "$HERE/verify-python.py"
info "py  import ok (pydantic models construct)"

rustfmt --edition 2021 --check "$OUT_RS_DIR/schemas.rs" >/dev/null
info "rs  parse ok (rustfmt --check)"

info "done — 3 languages generated from 1 contract set"
