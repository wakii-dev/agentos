#!/usr/bin/env bash
# scripts/check-status-sync.sh — rules §1 step 10 as a gate, not a habit.
#
# Each generated status page must ship with its source:
#   tracker.md                      ⇄ tracker.html
#   _tools/gen-architecture-status.py ⇄ architecture-status.html
#
# The old rule "product code staged ⇒ tracker.md staged with today's date" (TD-0612) is
# retired: open work lives in GitLab Issues (rules G10), and the commit must reference its
# issue instead — checked by .githooks/commit-msg → scripts/check-commit-ref.sh, because
# pre-commit cannot see the message (spec rules-global-gitlab-tracker R-4).
#
# Skip for a commit that genuinely changes no status page: AGENTOS_STATUS_SKIP="<reason>" git commit …  — the reason is printed.
#
# bash 3.2 safe.
set -u
STAGED="$(git diff --cached --name-only --diff-filter=ACMRD)"
has() { printf '%s\n' "$STAGED" | grep -qE "$1"; }

if [ -n "${AGENTOS_STATUS_SKIP:-}" ]; then
  echo "  [H] status sync skipped: ${AGENTOS_STATUS_SKIP}"
  exit 0
fi

FAIL=0
if has '^docs/project/tracker\.md$' && ! has '^docs/project/tracker\.html$'; then
  echo "  ✗ [H] tracker.md staged without tracker.html — run python3 docs/project/_tools/gen-tracker-html.py"
  FAIL=1
fi
if has '^docs/project/_tools/gen-architecture-status\.py$' && ! has '^docs/project/architecture-status\.html$'; then
  echo "  ✗ [H] architecture STATUS changed without architecture-status.html — run python3 docs/project/_tools/gen-architecture-status.py"
  FAIL=1
fi
[ "$FAIL" -eq 0 ] && echo "  ✓ [H] generated status pages in sync with their sources"
exit "$FAIL"
