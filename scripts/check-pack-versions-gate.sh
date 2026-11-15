#!/usr/bin/env bash
# check-pack-versions-gate.sh — gate [I] of the local hooks, ONE source (#2085 F-14 / F-15).
#
# Published pack versions are immutable (#1939): a shipped pack whose workflow / library skill /
# pack table changed while its version did not is refused by pack sync after deploy. Two runs of
# scripts/check_pack_versions.py:
#   1. against HEAD       — an edit without a bump;
#   2. against origin/ci  — a merge of ci where both sides bumped to the SAME version with other
#                           content (#2085 F-1; ci already deployed its half).
# Called by BOTH .githooks/pre-commit (`git commit`) and .githooks/pre-merge-commit (a clean
# `git merge`, which never runs pre-commit — #2085 F-14). Not a CI job: today this gate exists
# only as a local hook. No origin/ci ⇒ a visible warning, never a silent skip (ROOT).
#
# Exit 0 = pass (or only warnings), 1 = a unit is flagged. bash 3.2 safe.
set -u

REPO_ROOT="$(git rev-parse --show-toplevel 2>/dev/null)" || {
  echo "[pack-versions] ERROR — not inside a git work-tree." >&2
  exit 1
}
cd "$REPO_ROOT"

# Interpreter: the ONE helper of the local gates (TD-0066) — a bare `python` exits 127 on a
# machine without an activated venv and would block every clean merge (#2085 F-22).
. scripts/lib/repo-python.sh
if ! PY="$(repo_python)"; then
  echo "[pack-versions] ERROR — no runnable Python interpreter (.venv/bin/python, python3, python)." >&2
  exit 1
fi

FAIL=0
if ! "$PY" scripts/check_pack_versions.py; then
  printf '  \033[31m✗\033[0m %s\n' "bump workflow.version / skill version / table version for every changed unit above."
  FAIL=1
fi
if git rev-parse --verify --quiet origin/ci >/dev/null 2>&1; then
  if ! "$PY" scripts/check_pack_versions.py --base origin/ci; then
    printf '  \033[31m✗\033[0m %s\n' "the same version already ships on origin/ci with other content — bump past it."
    FAIL=1
  fi
else
  printf '  \033[33m!\033[0m %s\n' "no origin/ci — same-version-other-content against ci NOT checked; run 'git fetch origin ci'."
fi
exit "$FAIL"
