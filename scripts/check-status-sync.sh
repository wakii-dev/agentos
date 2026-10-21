#!/usr/bin/env bash
# scripts/check-status-sync.sh — rules §1 step 10 as a gate, not a habit.
#
# A commit that changes product code (services/, apps/, infra/, contracts/,
# scripts/) must also carry the status board: docs/project/tracker.md with
# today's "Cập nhật lần cuối" date. Each generated page must ship with its
# source:
#   tracker.md                      ⇄ tracker.html
#   _tools/gen-architecture-status.py ⇄ architecture-status.html
# Without this the board drifted for days although the rule existed: the rule
# lived only in people's heads (TD-0612).
#
# Skip for a commit that genuinely changes no status (typo, comment, test-only
# refactor): AGENTOS_STATUS_SKIP="<reason>" git commit …  — the reason is printed.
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
CODE="$(printf '%s\n' "$STAGED" | grep -E '^(services|apps|infra|contracts|scripts)/' \
  | grep -vE '(^|/)(tests?|__tests__|e2e)/|\.test\.(ts|tsx)$|_test\.rs$|^services/tests/' || true)"
if [ -n "$CODE" ]; then
  if ! has '^docs/project/tracker\.md$'; then
    echo "  ✗ [H] product code is staged but docs/project/tracker.md is not."
    echo "        Update §2 (đang làm) / §3 (task) / §6 (nhật ký) for what this commit changes,"
    echo "        or set AGENTOS_STATUS_SKIP=\"<reason>\" if it changes no status."
    FAIL=1
  else
    TODAY="$(date +%Y-%m-%d)"
    if ! git show ":docs/project/tracker.md" | grep -q "Cập nhật lần cuối: \*\*${TODAY}"; then
      echo "  ✗ [H] docs/project/tracker.md is staged but its 'Cập nhật lần cuối' is not ${TODAY}."
      FAIL=1
    fi
  fi
fi
if has '^docs/project/tracker\.md$' && ! has '^docs/project/tracker\.html$'; then
  echo "  ✗ [H] tracker.md staged without tracker.html — run python3 docs/project/_tools/gen-tracker-html.py"
  FAIL=1
fi
if has '^docs/project/_tools/gen-architecture-status\.py$' && ! has '^docs/project/architecture-status\.html$'; then
  echo "  ✗ [H] architecture STATUS changed without architecture-status.html — run python3 docs/project/_tools/gen-architecture-status.py"
  FAIL=1
fi
[ "$FAIL" -eq 0 ] && echo "  ✓ [H] status board in sync with the staged change"
exit "$FAIL"
