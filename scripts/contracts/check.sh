#!/usr/bin/env bash
# check.sh — the drift gate. Regenerate, then fail if anything moved.
#
# This is the whole point of contract-first across three languages: the
# generated clients are committed, so if a contract changed without the clients
# being regenerated (or a client was hand-edited), `git diff` is non-empty and
# this exits non-zero. Run from CI and from the pre-commit hook whenever
# contracts/ is touched.
#
# Exit codes: 0 in sync · 1 generation failed · 2 generated output drifted.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$HERE/../.." && pwd)"
cd "$REPO_ROOT"

GENERATED_DIR="contracts/generated"

if ! bash "$HERE/gen.sh"; then
  printf '[contracts/check] ERROR — generation failed; see output above.\n' >&2
  exit 1
fi

# Worktree against the index: did regenerating change anything that is already
# recorded? Index-against-HEAD is deliberately NOT checked — a newly added but
# not yet committed generated file is normal work in progress, not drift.
# A file that was never added at all IS drift, so that is checked separately.
drift=0
if ! git diff --exit-code -- "$GENERATED_DIR"; then drift=1; fi
# The Python-owned dumps under contracts/schemas/ (dump-owned.py, #1608) are output too.
OWNED_DUMPS="$("$HERE/.venv/bin/python" "$HERE/dump-owned.py" --list)"
# shellcheck disable=SC2086  # space-separated repo paths, no spaces inside
if [ -n "$OWNED_DUMPS" ] && ! git diff --exit-code -- $OWNED_DUMPS; then drift=1; fi

untracked="$(git ls-files --others --exclude-standard -- "$GENERATED_DIR")"
if [ -n "$untracked" ]; then
  printf '[contracts/check] generated file(s) that were never added to git:\n%s\n' "$untracked" >&2
  drift=1
fi

if [ "$drift" -ne 0 ]; then
  cat >&2 <<'EOF'

[contracts/check] FAILED — generated clients do not match contracts/.

What happened: either a contract changed and the clients were not regenerated,
or a generated file was edited by hand.

Fix: run `make contracts-gen` and commit contracts/ together with
contracts/generated/ in the SAME change. Both halves of a boundary move at once
or not at all.
EOF
  exit 2
fi

printf '[contracts/check] OK — contracts and generated clients are in sync.\n'
