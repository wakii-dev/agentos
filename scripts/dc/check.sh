#!/usr/bin/env bash
# scripts/dc/check.sh [--accept] — the check command of the Digital Coder kit (dc) for this repo
# (spec dc-pilot R-2/R-3/R-4, ADR-0101). `.dc.toml` names it as `check` and, with --accept, as `accept`.
#
# dc runs it inside its sandbox (no network, writes only in the worktree and the temp dir) after each
# agent commit. dc itself commits with the repo hooks OFF, so this script is where the repo's gate runs:
#
#   0. gate area  — the diff may not touch the gate itself (hooks, CI, this directory, infra, rules, tool
#                   config). A hit stops the check: nothing below runs from a worktree that edits its judge.
#   1. pre-commit — the UNMODIFIED .githooks/pre-commit over the branch diff. The hook reads "the staged
#                   diff"; a scratch GIT_DIR in the temp dir (objects borrowed read-only from the real
#                   repo, HEAD = merge-base with the target, index = the working tree) makes the branch
#                   diff exactly that, without writing to the real git dir. One set of rules, not a copy.
#   2. ruff       — on the changed .py files; only findings that the merge-base does not have block.
#   3. ui-v2/bff  — when the diff touches the tree: vitest for the related files (ui-v2), `npm run check`
#                   (bff). --accept: ui-v2 `check:fe` + the whole vitest suite, where only tests that are
#                   not already red on the merge-base block.
#   4. pytest     — only when the Job has Postgres (DC_SERVICE_DIR, kit#445): the test files related to the
#                   diff; only tests that are not already red on the merge-base block (#2568).
#   (contracts drift is step G of the hook.)
#
# A fresh dc worktree has no node_modules / venv: they are linked from the main clone, one link per
# entry, so a tool's own cache dir is created inside the worktree.
#
# dc never commits node_modules, .venv, __pycache__ and its other junk dirs (kit gates.JUNK_DIRS), so
# nothing in them is reviewed. The gate does not run code from there: a linked dir is rebuilt from the
# main clone on every run, a .venv at the worktree root is refused, python reads no worktree __pycache__
# and imports no module from the script's own directory or the cwd (PYTHONSAFEPATH).
#
# Env: DC_CHECK_TARGET (default origin/ci) — the branch the diff is measured against.
# Exit: 0 pass · 1 a gate failed · 2 the check itself cannot run (missing tool, not a git worktree).
# bash 3.2 safe.
set -euo pipefail

ACCEPT=0
case "${1:-}" in
  --accept) ACCEPT=1 ;;
  "") ;;
  *) echo "usage: check.sh [--accept]" >&2; exit 2 ;;
esac

ROOT="$(git rev-parse --show-toplevel 2>/dev/null)" || { echo "[dc-check] not a git worktree" >&2; exit 2; }
cd "$ROOT"
TARGET="${DC_CHECK_TARGET:-origin/ci}"
COMMON="$(git rev-parse --path-format=absolute --git-common-dir)"
MAIN="$(dirname "$COMMON")"                      # the clone dc was pointed at (holds node_modules / venvs)
TIP="$(git rev-parse 'HEAD^{commit}')"
BASE="$(git merge-base "$TARGET" HEAD 2>/dev/null)" || { echo "[dc-check] no merge-base with $TARGET" >&2; exit 2; }
WORK="$(mktemp -d "${TMPDIR:-/tmp}/dc-check.XXXXXX")"
trap 'rm -rf "$WORK"' EXIT

say()  { printf '\n[dc-check] %s\n' "$*"; }
# dc hands the agent only the END of this output, so every failure is repeated in a summary printed last:
# fail <message> [<file whose lines explain it>] [<grep -E filter for that file>]
SUMMARY="$WORK/summary.txt"; : > "$SUMMARY"
plain() { sed $'s/\x1b\\[[0-9;]*m//g'; }
fail() {
  printf '[dc-check] FAILED: %s\n' "$1"; FAILED=1
  printf -- '- %s\n' "$1" >> "$SUMMARY"
  if [ -n "${2:-}" ] && [ -f "$2" ]; then
    { if [ -n "${3:-}" ]; then grep -E "$3" "$2" || true; else cat "$2"; fi; } | plain | tail -n 25 | sed 's/^/    /' >> "$SUMMARY"
  fi
}
step() {  # <log file> <command…> — run with the output shown and kept; returns the command's status
  local log="$1"; shift
  set +e; "$@" 2>&1 | tee "$log"; local rc="${PIPESTATUS[0]}"; set -e
  return "$rc"
}
FAILED=0

# ── scratch git dir: HEAD = merge-base, index = working tree ─────────────────────────────────────────
SCRATCH="$WORK/git"
git init -q --bare "$SCRATCH"
echo "$COMMON/objects" > "$SCRATCH/objects/info/alternates"
# core.quotePath=false: a non-ASCII name is printed as it is, not quoted — a quoted name matches no path regex.
# (A name with a quote, a tab or a backslash is still quoted without -z: the list for the gate area uses -z.)
sgit() { GIT_DIR="$SCRATCH" GIT_WORK_TREE="$ROOT" git -c core.quotePath=false "$@"; }
sgit config core.bare false
sgit update-ref HEAD "$BASE"
sgit read-tree "$TIP"
sgit add -u -- . >/dev/null                       # tracked files as they are on disk (uncommitted edits too)
# New files: everything dc would commit. Left out is exactly what dc itself drops from every commit (kit
# gates.JUNK_DIRS — a linked node_modules is a file to git); the rest is the repo's .gitignore. A new
# symlink is committed by dc, so it is in the diff too. Left out: /dev/null itself (char device 1:3). On
# Linux the agent CLI's sandbox mounts it over names such as .gitconfig and .mcp.json in the worktree while
# a command runs, so this script sees them when the agent runs it; it has no content and code in the
# sandbox cannot create one. Any other device node stays in the list and `git update-index` refuses it.
sgit ls-files -o --exclude-standard -z | python3 -c '
import os, stat, sys
JUNK = {".pnpm-store", ".cache", ".npm", "__pycache__", "node_modules", ".pytest_cache", ".venv"}
def device(p):
    try:
        st = os.lstat(p)
    except OSError:
        return False
    return stat.S_ISCHR(st.st_mode) and st.st_rdev == os.makedev(1, 3)
keep = [p for p in sys.stdin.buffer.read().split(b"\0")
        if p and not (set(p.decode("utf-8", "replace").split("/")) & JUNK) and not device(p)]
sys.stdout.buffer.write(b"\0".join(keep) + (b"\0" if keep else b""))
' > "$WORK/new.z"
[ -s "$WORK/new.z" ] && sgit update-index --add -z --stdin < "$WORK/new.z"
CHANGED="$WORK/changed.txt"
# Every status, renames off: a file moved out of the gate area is a deletion there, a file turned into a
# symlink is a change.
sgit diff --cached --name-only --no-renames -z | tr '\0' '\n' > "$CHANGED"
touches() { grep -qE "$1" "$CHANGED"; }
say "target $TARGET · merge-base $(git rev-parse --short "$BASE") · $(wc -l < "$CHANGED" | tr -d ' ') file(s) changed · mode $([ "$ACCEPT" = 1 ] && echo accept || echo check)"

# ── 0. gate area (R-3) ───────────────────────────────────────────────────────────────────────────────
# Also every script the hook runs from the worktree (scripts/check*, scripts/lint-*, scripts/lib/, the
# Makefile behind `make contracts-check`): a diff that edits one of them would be judged by its own edit.
# Tool config includes .npmrc (script-shell there turns every `npm run` / `npx` of the gate into a no-op) and
# vitest.workspace.* (vitest 3 of ui-v2 takes its test list from it).
GATE_RE='^(\.githooks/|\.gitlab/|\.gitlab-ci\.yml$|\.dc\.toml$|\.kiro/|CLAUDE\.md$|Makefile$|infra/|scripts/(ci|dc|gitlab|contracts|hooks|lib)/|scripts/(check[-_]|lint-)[^/]*$|scripts/(secret-scan|install-pre-commit)\.sh$|scripts/(legacy_name_gate|error_contract_inventory)\.py$|scripts/rs-code-loc\.awk$|scripts/\.[^/]*\.(tsv|json)$|(.*/)?(\.npmrc|package(-lock)?\.json|pyproject\.toml|requirements[^/]*\.txt|Cargo\.(toml|lock)|tsconfig[^/]*\.json|(eslint|vite|vitest|playwright)\.config\.[a-z]+|vitest\.workspace\.[a-z]+)$)'
# grep exits 0 on a hit, 1 on none; anything else (a regex this grep rejects) must not read as "no hit".
GATE_RC=0; grep -E "$GATE_RE" "$CHANGED" > "$WORK/gate.txt" || GATE_RC=$?
[ "$GATE_RC" -le 1 ] || { echo "[dc-check] the gate-area match itself failed (grep exit $GATE_RC)" >&2; exit 2; }
if [ "$GATE_RC" = 0 ]; then
  fail "the diff touches the gate area — a person changes these files, not dc:" "$WORK/gate.txt"
  # Stop here: the files that would judge this diff (hook, scripts, tool config) are part of the diff, so no
  # step below is run from this worktree. Drop the change (or leave it to a person) and run the check again.
  printf '\n[dc-check] RED — what failed:\n'
  cat "$SUMMARY"
  exit 1
fi

# ── link toolchains from the main clone (one link per entry) ─────────────────────────────────────────
# Only package entries and .bin are linked: a tool's cache (node_modules/.vite, .vite-temp, .cache) must be
# created inside the worktree — a link to the main clone's cache is a write outside the sandbox.
# Whatever else is in the worktree copy (a tool planted there, a cache of an earlier run) is removed first:
# dc never commits this directory, so the gate may not run anything from it that the main clone does not have.
link_entries() {  # <dir relative to repo root>
  local rel="$1" src="$MAIN/$1" dst="$ROOT/$1" e name
  [ -d "$src" ] || { echo "[dc-check] $rel missing in the main clone ($MAIN) — install it there first" >&2; exit 2; }
  [ "$MAIN" -ef "$ROOT" ] && return 0               # run in the main clone itself: its own directory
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
}
UI=services/ui-v2; BFF=services/bff
TOUCH_UI=0; TOUCH_BFF=0; TOUCH_CONTRACTS=0
touches "^$UI/" && TOUCH_UI=1
touches "^$BFF/" && TOUCH_BFF=1
touches '^contracts/' && TOUCH_CONTRACTS=1
[ "$TOUCH_UI" = 1 ] && link_entries "$UI/node_modules"
[ "$TOUCH_BFF" = 1 ] && link_entries "$BFF/node_modules"
# Step G of the hook decides by its own list when to regenerate (contracts/ and the python owners of
# dumped schemas), so its toolchain is linked whenever the main clone has it, not on a copy of that list.
if [ "$TOUCH_CONTRACTS" = 1 ] || [ -d "$MAIN/scripts/contracts/node_modules" ]; then
  link_entries scripts/contracts/node_modules
  link_entries scripts/contracts/.venv
fi
export npm_config_update_notifier=false npm_config_offline=true CI=1
# python byte-code is read from and written to the temp dir, never a __pycache__ of the worktree
export PYTHONPYCACHEPREFIX="$WORK/pycache"
# …and imports nothing from the directory of the script it runs or from the cwd (python ≥ 3.11): the hook's
# python gates live in scripts/, where a new scripts/json.py would otherwise be imported in place of the stdlib.
export PYTHONSAFEPATH=1
# the hook runs <repo>/.venv/bin/python when it exists (scripts/lib/repo-python.sh)
if ! [ "$MAIN" -ef "$ROOT" ] && { [ -e "$ROOT/.venv" ] || [ -L "$ROOT/.venv" ]; }; then
  fail "a .venv at the root of the worktree: the repo's gate would run its python, and dc never commits it — remove it"
fi

# ── 1. the repo's pre-commit gate over the branch diff (R-2) ─────────────────────────────────────────
say "1/4 .githooks/pre-commit over the branch diff"
hook() { GIT_DIR="$SCRATCH" GIT_WORK_TREE="$ROOT" bash .githooks/pre-commit; }
if ! step "$WORK/hook.log" hook; then
  fail ".githooks/pre-commit" "$WORK/hook.log" 'BLOCK|✗|✖|FAILED|[0-9]+:[0-9]+ +error|drifted|never added'
fi

# ── 2. ruff: only findings the merge-base does not have (R-4) ────────────────────────────────────────
PY_CHANGED="$WORK/py.txt"
sgit diff --cached --name-only --no-renames --diff-filter=AM -- '*.py' > "$PY_CHANGED"
if [ -s "$PY_CHANGED" ]; then
  say "2/4 ruff on $(wc -l < "$PY_CHANGED" | tr -d ' ') changed .py file(s)"
  RUFF="$(command -v ruff || true)"
  [ -n "$RUFF" ] || { [ -x "$MAIN/.venv/bin/ruff" ] && RUFF="$MAIN/.venv/bin/ruff"; }
  [ -n "$RUFF" ] || { echo "[dc-check] ruff not found (PATH, $MAIN/.venv/bin)" >&2; exit 2; }
  mkdir -p "$WORK/base"
  while IFS= read -r f; do
    if git cat-file -e "$BASE:$f" 2>/dev/null; then
      mkdir -p "$WORK/base/$(dirname "$f")"
      git show "$BASE:$f" > "$WORK/base/$f"
    fi
  done < "$PY_CHANGED"
  # same config for both sides; --no-cache: the sandbox may not write the cache dir
  tr '\n' '\0' < "$PY_CHANGED" | xargs -0 "$RUFF" check --no-cache --config "$ROOT/pyproject.toml" --output-format json > "$WORK/ruff-now.json" || true
  echo '[]' > "$WORK/ruff-base.json"               # every changed .py is new: nothing to run on the merge-base
  if [ -n "$(find "$WORK/base" -name '*.py' | head -n 1)" ]; then
    (cd "$WORK/base" && { find . -name '*.py' | sed 's#^\./##' | tr '\n' '\0' | xargs -0 "$RUFF" check --no-cache --config "$ROOT/pyproject.toml" --output-format json > "$WORK/ruff-base.json" || true; })
  fi
  if ! step "$WORK/ruff.log" python3 scripts/dc/checklib.py ruff-new "$WORK/ruff-now.json" "$ROOT" "$WORK/ruff-base.json" "$WORK/base"
  then fail "ruff: new finding(s)" "$WORK/ruff.log"; fi
else
  say "2/4 ruff — no .py file changed"
fi

# ── 3. ui-v2 / bff (R-4) ─────────────────────────────────────────────────────────────────────────────
say "3/4 ui-v2 / bff"
if [ "$TOUCH_BFF" = 1 ]; then
  bff_check() { (cd "$BFF" && npm run -s check); }
  step "$WORK/bff.log" bff_check || fail "bff: npm run check" "$WORK/bff.log"
fi

red_tests() {  # <vitest json report> <tree root> → "file > test name" of each failed test, sorted
  python3 "$ROOT/scripts/dc/checklib.py" vitest-red "$1" "$2"
}

vitest_now() { (cd "$UI" && npx vitest "$@" --reporter=default --reporter=json --outputFile="$WORK/vitest-now.json"); }

ui_vitest() {  # <label> <vitest args…> — red only when a test fails here and not on the merge-base
  local label="$1" rc=0; shift
  step "$WORK/vitest.log" vitest_now "$@" || rc=$?
  [ -f "$WORK/vitest-now.json" ] || { fail "ui-v2: vitest ($label) did not run" "$WORK/vitest.log"; return 0; }
  red_tests "$WORK/vitest-now.json" "$ROOT/$UI" > "$WORK/red-now.txt"
  if [ ! -s "$WORK/red-now.txt" ]; then
    # No test is red, yet vitest failed: an error outside any test (an unhandled rejection…) — the JSON
    # report does not carry it, `npm run test` is red on it.
    if [ "$rc" != 0 ]; then
      fail "ui-v2: vitest ($label) exited $rc with no failed test — an error outside a test:" "$WORK/vitest.log" 'Unhandled|Error|error'
    fi
    return 0
  fi
  # Something is red. Run the SAME test files on the merge-base tree and compare the lists (rules P2.2:
  # compare the list of red tests with a clean baseline, never the count; nothing is skipped or pinned).
  local base_tree="$WORK/basetree" files
  mkdir -p "$base_tree"
  git archive "$BASE" services contracts scripts | tar -x -C "$base_tree"
  mkdir -p "$base_tree/$UI/node_modules"
  for e in "$MAIN/$UI/node_modules"/* "$MAIN/$UI/node_modules"/.bin; do
    if [ -e "$e" ]; then ln -s "$e" "$base_tree/$UI/node_modules/$(basename "$e")"; fi
  done
  files="$(sed 's/ > .*//' "$WORK/red-now.txt" | sort -u | while IFS= read -r f; do if [ -f "$base_tree/$UI/$f" ]; then echo "$f"; fi; done)"
  : > "$WORK/red-base.txt"
  if [ -n "$files" ]; then
    # shellcheck disable=SC2086  # repo paths, no spaces
    (cd "$base_tree/$UI" && npx vitest run $files --reporter=json --outputFile="$WORK/vitest-base.json" >/dev/null 2>&1) || true
    [ -f "$WORK/vitest-base.json" ] && red_tests "$WORK/vitest-base.json" "$base_tree/$UI" > "$WORK/red-base.txt"
  fi
  LC_ALL=C comm -23 "$WORK/red-now.txt" "$WORK/red-base.txt" > "$WORK/red-new.txt"   # both lists are in code-point order (checklib)
  if [ -s "$WORK/red-new.txt" ]; then
    fail "ui-v2: vitest ($label) — red here and not on the merge-base:" "$WORK/red-new.txt"
    sed 's/^/    /' "$WORK/red-new.txt"
  else
    echo "  ui-v2: vitest ($label) — $(wc -l < "$WORK/red-now.txt" | tr -d ' ') red test(s), all already red on the merge-base $(git rev-parse --short "$BASE")"
  fi
}

if [ "$TOUCH_UI" = 1 ] && [ "$ACCEPT" = 0 ]; then
  REL="$(sgit diff --cached --name-only --no-renames --diff-filter=AM -- "$UI/src" | sed "s#^$UI/##" | grep -E '\.(ts|tsx)$' || true)"
  if [ -n "$REL" ]; then
    # shellcheck disable=SC2086  # repo paths, no spaces
    ui_vitest "files related to the diff" related --run $REL
  fi
fi
if [ "$TOUCH_UI" = 1 ] && [ "$ACCEPT" = 1 ]; then
  fe_check() { (cd "$UI" && npm run -s check:fe); }
  step "$WORK/fe.log" fe_check || fail "ui-v2: npm run check:fe" "$WORK/fe.log"
  ui_vitest "whole suite" run
fi

# ── 4. pytest on the files related to the diff, when the Job has Postgres (#2568) ──────────────────────
# The suite is PG-only (services/tests/conftest.py refuses to start without AGENTOPS_TEST_PG_URL), so the
# step runs only when dc gives the check a Postgres: the kit's sidecar (kit#445) exports DC_SERVICE_DIR and
# serves a unix socket in $DC_SERVICE_DIR/postgres — no TCP, the sandbox has no network. Without it the step
# is skipped, as before; test-eks runs the tests on the MR (ADR-0101).
# Files: every changed test_*.py, plus every services/tests file that names a changed module, unless that is
# more than DC_PYTEST_MAX_FILES (checklib pytest-related). Like vitest, only a test that is red here and
# not on the merge-base blocks. The harness keeps its template + per-worker DBs (agentos_flip_*) on the
# sidecar between runs of one Job, so the migration runs once per tree; the sidecar dies with the pod.
# Env: DC_PYTEST_MAX_FILES (default 30), DC_PYTEST_WORKERS (xdist workers, default 2: the Job's CPU).
PG_SOCK=""; PG_DB=""
pg_admin() {  # <sql> — one statement on the sidecar's postgres DB, as postgres (trust over the socket)
  PGHOST="$PG_SOCK" python3 -c 'import sys, psycopg
with psycopg.connect("postgresql://postgres@/postgres", connect_timeout=30, autocommit=True) as c:
    c.execute(sys.argv[1])' "$1"
}
pg_drop() { if [ -n "$PG_DB" ]; then pg_admin "DROP DATABASE IF EXISTS $PG_DB WITH (FORCE)" >/dev/null 2>&1 || true; PG_DB=""; fi; }
run_pytest() {  # <tree> <junit.xml> <log> — the files of $PY_TESTS that exist in <tree>; returns pytest's exit
  local tree="$1" junit="$2" log="$3" files rc=0
  files="$(while IFS= read -r f; do if [ -f "$tree/$f" ]; then echo "$f"; fi; done < "$PY_TESTS")"
  [ -n "$files" ] || return 5                      # pytest's own "no tests collected"
  # shellcheck disable=SC2086  # repo paths, no spaces
  step "$log" pytest_in "$tree" --junitxml="$junit" $files || rc=$?
  return "$rc"
}
pytest_in() {  # <tree> <pytest args…> — in <tree>, against the run's DB over the socket
  local tree="$1"; shift
  (cd "$tree" && PGHOST="$PG_SOCK" AGENTOPS_TEST_PG_URL="postgresql://postgres@/$PG_DB" \
    python3 -m pytest -p no:cacheprovider -q -n "${DC_PYTEST_WORKERS:-2}" "$@")
}
PY_TESTS="$WORK/pytest-files.txt"
if [ -z "${DC_SERVICE_DIR:-}" ]; then
  say "4/4 pytest — no Postgres in this run (DC_SERVICE_DIR unset): skipped, test-eks runs it on the MR"
else
  python3 scripts/dc/checklib.py pytest-related "$CHANGED" "$ROOT" "${DC_PYTEST_MAX_FILES:-30}" > "$PY_TESTS" \
    || { echo "[dc-check] could not list the test files related to the diff" >&2; exit 2; }
  if [ ! -s "$PY_TESTS" ]; then
    say "4/4 pytest — no test file related to the diff"
  else
    PG_SOCK="$DC_SERVICE_DIR/postgres"
    [ -S "$PG_SOCK/.s.PGSQL.5432" ] \
      || { echo "[dc-check] DC_SERVICE_DIR=$DC_SERVICE_DIR but no Postgres socket $PG_SOCK/.s.PGSQL.5432" >&2; exit 2; }
    # The kit's default Job image is a plain python base: the suite's packages (services/requirements.txt,
    # pytest-xdist) come only with a project base image. Without them nothing below can run — not the diff's fault.
    python3 -c 'import psycopg, pytest, xdist' 2> "$WORK/py-deps.err" \
      || { echo "[dc-check] this image has no test packages for pytest (psycopg, pytest, pytest-xdist): $(tail -n 1 "$WORK/py-deps.err")" >&2; exit 2; }
    PG_DB="dc_check_$(python3 -c 'import secrets; print(secrets.token_hex(6))')"
    trap 'pg_drop; rm -rf "$WORK"' EXIT
    trap 'exit 130' INT TERM
    pg_admin "CREATE DATABASE $PG_DB" 2> "$WORK/pg.err" \
      || { PG_DB=""; echo "[dc-check] Postgres at $PG_SOCK: cannot create a test DB: $(tail -n 3 "$WORK/pg.err")" >&2; exit 2; }
    say "4/4 pytest on $(wc -l < "$PY_TESTS" | tr -d ' ') file(s) related to the diff (Postgres $PG_SOCK, DB $PG_DB)"
    PY_START=$(date +%s); PY_RC=0
    run_pytest "$ROOT" "$WORK/pytest-now.xml" "$WORK/pytest.log" || PY_RC=$?
    echo "  pytest: exit $PY_RC after $(( $(date +%s) - PY_START )) s"
    PY_BASE="$WORK/pybase"
    py_base_tree() { if [ ! -d "$PY_BASE" ]; then mkdir -p "$PY_BASE"; git archive "$BASE" | tar -x -C "$PY_BASE"; fi; }
    if [ "$PY_RC" != 0 ] && [ "$PY_RC" != 5 ]; then
      if [ ! -f "$WORK/pytest-now.xml" ]; then
        # No report: the session died before any test (conftest, migration, collection). The diff did it only if
        # the merge-base tree starts on the same Postgres; otherwise the Postgres or the image is wrong.
        # The probe is one empty test in the base tree's suite dir: it loads the same conftest (migrations,
        # template DB) whether or not the diff's test files exist on the merge-base.
        py_base_tree
        printf 'def test_dc_check_probe():\n    pass\n' > "$PY_BASE/services/tests/test_zz_dc_check_probe.py"
        BASE_RC=0
        pytest_in "$PY_BASE" --junitxml="$WORK/pytest-base.xml" services/tests/test_zz_dc_check_probe.py \
          > "$WORK/pytest-base.log" 2>&1 || BASE_RC=$?
        if [ "$BASE_RC" != 0 ]; then
          echo "[dc-check] pytest cannot start on the merge-base $(git rev-parse --short "$BASE") either (exit $BASE_RC): the Postgres or the image is the problem, not the diff:" >&2
          grep -E '^E |Error' "$WORK/pytest-base.log" | tail -n 5 >&2 || true
          exit 2
        fi
        fail "pytest exited $PY_RC before running any test (it starts on the merge-base)" "$WORK/pytest.log" '^E |Error'
      else
        python3 scripts/dc/checklib.py pytest-red "$WORK/pytest-now.xml" > "$WORK/py-red-now.txt"
        if [ ! -s "$WORK/py-red-now.txt" ]; then
          # No failed testcase in the report, yet pytest failed: an error outside a test (a crashed worker,
          # an internal error, a usage error) — the report does not carry it.
          fail "pytest exited $PY_RC with no failed test in its report — an error outside a test:" "$WORK/pytest.log" 'Error|error|ERROR'
        else
          # Red: the SAME files on the whole merge-base tree (tests read docs/, infra/, qa-lab/ too).
          py_base_tree
          : > "$WORK/py-red-base.txt"
          run_pytest "$PY_BASE" "$WORK/pytest-base.xml" "$WORK/pytest-base.log" >/dev/null 2>&1 || true
          [ -f "$WORK/pytest-base.xml" ] && python3 scripts/dc/checklib.py pytest-red "$WORK/pytest-base.xml" > "$WORK/py-red-base.txt"
          LC_ALL=C comm -23 "$WORK/py-red-now.txt" "$WORK/py-red-base.txt" > "$WORK/py-red-new.txt"
          if [ -s "$WORK/py-red-new.txt" ]; then
            fail "pytest — red here and not on the merge-base:" "$WORK/py-red-new.txt"
            sed 's/^/    /' "$WORK/py-red-new.txt"
          else
            echo "  pytest: $(wc -l < "$WORK/py-red-now.txt" | tr -d ' ') red test(s), all already red on the merge-base $(git rev-parse --short "$BASE")"
          fi
        fi
      fi
    fi
    pg_drop
  fi
fi

if [ "$FAILED" = 1 ]; then
  printf '\n[dc-check] RED — what failed:\n'
  cat "$SUMMARY"
  exit 1
fi
printf '\n[dc-check] GREEN\n'
