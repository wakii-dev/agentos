#!/usr/bin/env bash
# install-pre-commit.sh — Point git at the tracked hook directory (idempotent).
#
# The ONE true pre-commit gate is tracked at .githooks/pre-commit. Because it
# lives in a tracked dir, we do NOT copy anything into .git/hooks anymore — we
# just make sure git is configured to use .githooks. Running this repeatedly is
# safe (it only re-asserts the config + executable bit).
#
# Usage:
#   bash scripts/install-pre-commit.sh
set -eu

REPO_ROOT="$(git rev-parse --show-toplevel 2>/dev/null)"
if [ -z "${REPO_ROOT:-}" ]; then
  echo "ERROR — not inside a git work-tree." >&2
  exit 1
fi

HOOK="$REPO_ROOT/.githooks/pre-commit"
if [ ! -f "$HOOK" ]; then
  echo "ERROR — tracked hook not found at $HOOK" >&2
  exit 1
fi

# 1) Point git at the tracked hooks dir (idempotent).
git -C "$REPO_ROOT" config core.hooksPath .githooks

# 2) Ensure the tracked hook + the local guardrail scripts are executable.
chmod +x "$HOOK" 2>/dev/null || true
chmod +x "$REPO_ROOT/scripts/secret-scan.sh" 2>/dev/null || true
chmod +x "$REPO_ROOT/scripts/lint-guardrails.sh" 2>/dev/null || true

# 3) Heal the historical footgun: if a stale copy was left in .git/hooks from the
#    old installer, replace it with a shim that execs the real hook (so it can't
#    silently shadow nothing). git ignores .git/hooks while hooksPath is set, but
#    this keeps things coherent if someone later unsets hooksPath.
STALE="$REPO_ROOT/.git/hooks/pre-commit"
if [ -e "$STALE" ]; then
  cp "$REPO_ROOT/scripts/hooks/pre-commit" "$STALE" 2>/dev/null || true
  chmod +x "$STALE" 2>/dev/null || true
fi

echo "Configured core.hooksPath = .githooks"
echo "The one true pre-commit gate lives at: .githooks/pre-commit"
echo "It runs automatically on 'git commit'. Bypass ('--no-verify') is discouraged."
