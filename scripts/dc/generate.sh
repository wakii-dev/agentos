#!/usr/bin/env bash
# scripts/dc/generate.sh — the `generate` command of the Digital Coder kit (dc) for this repo
# (spec dc-pilot, `.dc.toml`). dc runs it in its sandbox before each commit.
#
# When the working tree changes a contract source — anything under contracts/ (other than
# contracts/generated) or a python owner of a dumped schema, the files step G of .githooks/pre-commit
# watches — regenerate the clients with the repo's own generator (scripts/contracts/gen.sh — the
# canonical path; `make contracts-check` is step G of the gate that scripts/dc/check.sh runs afterwards).
# Nothing else is generated here. The toolchain is linked from the main clone, one link per entry; what
# else sits in the worktree copy is removed first (dc never commits it, so nobody reviews it).
#
# Env: DC_CHECK_TARGET (default origin/ci). Exit: 0 ok / nothing to do · non-zero generation failed.
# bash 3.2 safe.
set -euo pipefail

ROOT="$(git rev-parse --show-toplevel)"
cd "$ROOT"
TARGET="${DC_CHECK_TARGET:-origin/ci}"
BASE="$(git merge-base "$TARGET" HEAD)"
MAIN="$(dirname "$(git rev-parse --path-format=absolute --git-common-dir)")"

SOURCES="contracts services/runtime/ai/chat_card_schema.py services/runtime/ai/chat_card_run_result.py"
# shellcheck disable=SC2086  # repo paths, no spaces
CHANGED="$( { git diff --name-only "$BASE" -- $SOURCES; git ls-files -o --exclude-standard -- $SOURCES; } \
            | grep -v '^contracts/generated/' || true)"
if [ -z "$CHANGED" ]; then
  echo "[dc-generate] no contract change — nothing to generate"
  exit 0
fi

for rel in scripts/contracts/node_modules scripts/contracts/.venv; do
  src="$MAIN/$rel"; dst="$ROOT/$rel"
  [ -d "$src" ] || { echo "[dc-generate] $rel missing in the main clone ($MAIN) — run: bash scripts/contracts/install.sh" >&2; exit 2; }
  [ "$MAIN" -ef "$ROOT" ] && continue
  if [ -L "$dst" ]; then rm -f "$dst"; fi
  mkdir -p "$dst"
  for e in "$dst"/* "$dst"/.[!.]* "$dst"/..?*; do
    if [ ! -e "$e" ] && [ ! -L "$e" ]; then continue; fi
    name="${e##*/}"
    if [ -L "$e" ] && [ "$(readlink "$e")" = "$src/$name" ]; then continue; fi
    rm -rf "$e"
  done
  for e in "$src"/* "$src"/.bin; do
    [ -e "$e" ] || continue
    name="${e##*/}"
    [ -L "$dst/$name" ] || ln -s "$e" "$dst/$name"
  done
done

echo "[dc-generate] contracts changed — regenerating clients"
bash scripts/contracts/gen.sh
