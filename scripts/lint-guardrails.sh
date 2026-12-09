#!/usr/bin/env bash
# scripts/lint-guardrails.sh — Hard enforcement of code health rules.
#
# Two modes:
#   (default, no args)  Whole-repo scan of services/ + scripts/ — used by CI.
#   --staged            Scan ONLY files in the staged diff (--diff-filter=ACMR)
#                       — used by the local pre-commit hook (.githooks/pre-commit).
#   --fix               Reserved (currently a no-op flag accepted for compat).
#
# Staged-mode severity nuance (so incremental edits to legacy files don't block):
#   • over-budget files BLOCK when new or when they grow beyond the checked-in
#     legacy ceiling. Unchanged/reduced legacy debt is permitted by the ratchet.
#   • os.environ/os.getenv outside the config allowlist in a staged .py = BLOCK.
#   • CORS wildcard / sqlite / unsanitized file.filename in a staged file = BLOCK.
#   • bare `except Exception:` = WARN.
#   • raw psycopg.connect( outside db_pool = BLOCK when a file's count grows past
#     scripts/.raw-psycopg-baseline.tsv (hold-or-shrink ratchet — TD-0274).
#   • .rs files join the size ratchet; their LOC excludes the #[cfg(test)] item
#     (scripts/rs-code-loc.awk — TD-0518).
#
# Exit 1 on any BLOCK (ERRORS>0). Prints the "FAILED" token the hook greps for.
#
# bash 3.2 safe (no associative arrays / mapfile / ${var^^}).
set -uo pipefail

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[0;33m'
NC='\033[0m'

ERRORS=0
WARNINGS=0

fail() { echo -e "${RED}BLOCKED${NC}: $1"; ERRORS=$((ERRORS + 1)); }
warn() { echo -e "${YELLOW}WARNING${NC}: $1"; WARNINGS=$((WARNINGS + 1)); }
pass() { echo -e "${GREEN}  PASS${NC}: $1"; }

# Config homes are shared with the Python SoT tests. Keep test harness exceptions local.
CONFIG_HOMES=()
if ! while IFS= read -r path; do
  CONFIG_HOMES+=("$path")
done < scripts/config-homes.txt; then
  echo "FAILED: cannot read scripts/config-homes.txt" >&2
  exit 1
fi

is_config_file() {
  case "$1" in
    *conftest*|services/tests/*config.py) return 0 ;;
  esac
  local path
  for path in "${CONFIG_HOMES[@]}"; do
    [ "${1#./}" = "$path" ] && return 0
  done
  return 1
}

SIZE_BASELINE="scripts/.code-health-size-baseline.tsv"
RS_LOC_AWK="scripts/rs-code-loc.awk"
RAW_PG_BASELINE="scripts/.raw-psycopg-baseline.tsv"

is_test_file() {
  case "$1" in
    */tests/*|*/test_*|*.test.ts|*.test.tsx|*.spec.ts|*.spec.tsx|*/e2e/*|*_tests.rs) return 0 ;;
  esac
  return 1
}

# Machine-generated output: its size is decided by the generator, not by a person,
# and its drift already has a dedicated gate (`make contracts-check` regenerates and
# diffs). A ratchet baseline would be WRONG here — generated output is allowed to grow
# when the contract grows, so a baseline would turn every new endpoint into a red gate.
is_generated_file() {
  case "$1" in
    contracts/generated/*|*/contracts/generated/*) return 0 ;;
    *.gen.ts|*.gen.tsx|*_gen.py|*.generated.ts|*.generated.d.ts) return 0 ;;
  esac
  return 1
}

# Third-party / tooling trees that are not this repo's source: vendored deps and the
# task-local virtualenvs (e.g. scripts/contracts/.venv from the codegen toolchain).
# Scanning them produced ~150 phantom size BLOCKs in whole-repo mode, which made the
# gate permanently red and therefore useless as a signal for real files.
is_vendor_path() {
  case "$1" in
    */node_modules/*|*/.venv/*|*/__pycache__/*|*/.pytest_cache/*|*/.ruff_cache/*) return 0 ;;
    */dist/*|*/build/*|*/target/*|*.min.js|*.min.css|*.map) return 0 ;;
  esac
  return 1
}

size_budget_for() {
  if is_test_file "$1"; then
    echo 800
  else
    case "$1" in *routes_*.py) echo 400 ;; *.tsx) echo 300 ;; *) echo 500 ;; esac
  fi
}

baseline_loc_for() {
  [ -f "$SIZE_BASELINE" ] || return 1
  awk -F '\t' -v path="$1" '$1 == path { print $3; found=1; exit } END { if (!found) exit 1 }' "$SIZE_BASELINE"
}

# LOC the size ratchet measures. Rust keeps unit tests in the same file, so a .rs
# file counts its code only (everything except the #[cfg(test)] item) — TD-0518.
code_loc_for() {
  case "$1" in
    *.rs) awk -f "$RS_LOC_AWK" "$1" ;;
    *)    wc -l < "$1" | tr -d ' ' ;;
  esac
}

check_file_size() {
  file="$1"
  [ -f "$file" ] || return 0
  is_generated_file "$file" && return 0
  is_vendor_path "$file" && return 0
  lines=$(code_loc_for "$file")
  budget=$(size_budget_for "$file")
  [ "$lines" -le "$budget" ] && return 0
  baseline=$(baseline_loc_for "$file" 2>/dev/null || true)
  if [ -n "$baseline" ] && [ "$lines" -le "$baseline" ]; then return 0; fi
  if [ -n "$baseline" ]; then
    fail "$file ($lines LOC > legacy ceiling $baseline; budget $budget)"
  else
    fail "$file ($lines LOC > $budget budget; no legacy baseline)"
  fi
  return 1
}


# ── T-20 legacy-name gate (R-2b) ─────────────────────────────────────────────
# 0 v2 identifiers left in services/ + apps/, and 0 SQL renames in the migration
# tree. Token list / allowlist / excluded trees all come from contracts/naming-map.json
# (ONE source) via scripts/legacy_name_gate.py — see that file's docstring for the
# `naming-ignore` escape hatch.
# Interpreter comes from the shared resolver (TD-1501): a bare `python3` hit the
# WindowsApps alias stub under git-bash and blocked every commit on Windows.
. "$(dirname "${BASH_SOURCE[0]}")/lib/repo-python.sh"
naming_gate() {
  if ! gate_py="$(repo_python)"; then
    fail "legacy name gate: no runnable Python interpreter (.venv/bin/python, .venv/Scripts/python.exe, python3, python)"
    return 1
  fi
  gate_out="$("$gate_py" scripts/legacy_name_gate.py "$@" 2>&1)" && gate_rc=0 || gate_rc=$?
  if [ "$gate_rc" -eq 0 ]; then
    pass "No v2 identifiers in services/ + apps/; no SQL rename in migrations"
    return 0
  fi
  while IFS= read -r line; do
    [ -n "$line" ] && fail "legacy name: $line"
  done <<EOF
$gate_out
EOF
}

# ── Raw psycopg.connect ratchet (TD-0274) ─────────────────────────────────────
# Connections that bypass services/runtime/db_pool.py get none of its session
# safety (idle_in_transaction_session_timeout / statement_timeout). The legacy
# sites are frozen in $RAW_PG_BASELINE (path<TAB>count); a file may only shrink.
# Allowed outright: the pool itself, the migration runner, offline eval tools.
# Docstring/comment mentions (``psycopg.connect(`` / # …) are not calls.
is_raw_pg_allowed() {
  case "$1" in
    */runtime/db_pool.py|*/runtime/migrate.py|*/ai/eval/*) return 0 ;;
    */tests/*|*/test_*.py|test_*.py|scripts/*) return 0 ;;
  esac
  return 1
}

raw_pg_count() {
  n="$(grep -E 'psycopg\.connect\(' "$1" 2>/dev/null \
    | grep -vE '^[[:space:]]*#|`psycopg\.connect|# guardrail-ignore' | grep -c . || true)"
  echo "${n:-0}"
}

raw_pg_baseline_for() {
  [ -f "$RAW_PG_BASELINE" ] || { echo 0; return; }
  awk -F '\t' -v path="$1" '$1 == path { print $2; found=1; exit } END { if (!found) print 0 }' "$RAW_PG_BASELINE"
}

# Returns 1 (and calls fail) when a file has more raw connects than its baseline.
check_raw_pg() {
  file="$1"
  [ -f "$file" ] || return 0
  is_raw_pg_allowed "$file" && return 0
  cur="$(raw_pg_count "$file")"
  base="$(raw_pg_baseline_for "$file")"
  [ "$cur" -le "$base" ] && return 0
  fail "raw psycopg.connect( outside db_pool: $file has $cur (baseline $base) — use services/runtime/db_pool.py"
  return 1
}

MODE="repo"
case "${1:-}" in
  --staged) MODE="staged" ;;
  --fix)    MODE="repo" ;;          # accepted for backward compat
  "")       MODE="repo" ;;
  *)        echo "unknown flag: $1" >&2; exit 2 ;;
esac

echo "═══ Code Health Guardrails (${MODE}) ═══"
echo ""

# ─────────────────────────────────────────────────────────────────────────────
# STAGED MODE — diff-scoped pre-commit gate.
# ─────────────────────────────────────────────────────────────────────────────
if [ "$MODE" = "staged" ]; then
  # Newly-added files (full new content → size budget is a hard BLOCK). A rename
  # (R) is NOT a brand-new file, so it stays out of this set and gets a size WARN,
  # not a hard BLOCK, on its existing LOC.
  # All staged source files (added/copied/modified/renamed) for size rules. R MUST
  # be included for parity with secret-scan.sh: a `git mv a.py b.py` + edit is
  # classified R and would otherwise skip every content guardrail.
  STAGED_SOURCE="$(git diff --cached --name-only --diff-filter=ACMR | grep -E '\.(py|ts|tsx|rs)$' || true)"
  STAGED_PY="$(printf '%s\n' "$STAGED_SOURCE" | grep -E '\.py$' || true)"

  if [ -z "$STAGED_SOURCE" ]; then
    pass "No staged .py/.ts/.tsx/.rs files — code-health gate skipped."
    echo ""
    echo "═══════════════════════════════"
    echo -e "${GREEN}ALL CLEAN${NC}"
    exit 0
  fi

  # ── 1. File size (language-aware budget + legacy ratchet) ─────────────────
  echo "── File Size ──"
  size_issues=0
  while IFS= read -r file; do
    [ -z "$file" ] && continue
    [ -f "$file" ] || continue
    if ! check_file_size "$file"; then size_issues=$((size_issues + 1)); fi
  done <<EOF
$STAGED_SOURCE
EOF
  [ "$size_issues" -eq 0 ] && pass "All staged files within size budget"

  # ── 2. Config scatter (os.environ/os.getenv outside allowlist) = BLOCK ─────
  echo "── Config Scatter ──"
  scatter_found=0
  while IFS= read -r file; do
    [ -z "$file" ] && continue
    [ -f "$file" ] || continue
    is_config_file "$file" && continue
    # Tests legitimately read test-harness env (AGENTOPS_TEST_PG_URL, LLM_MOCK, …);
    # the rule targets PRODUCTION config centralization. Anchored so a non-test file
    # like latest_sync.py is NOT skipped (avoids a false-negative).
    case "$file" in */tests/*|*/test_*.py|test_*.py) continue ;; esac
    # Match the documented rule (os.getenv / os.environ.get READS) — NOT a bare
    # os.environ["X"]=... write (legit, e.g. a test setting LLM_MOCK). Mirrors the
    # whole-repo pattern below so the two modes agree.
    hits="$(grep -nE 'os\.environ\.get|os\.getenv' "$file" | grep -v '# guardrail-ignore' || true)"
    if [ -n "$hits" ]; then
      printf '%s\n' "$hits" | while IFS= read -r h; do
        echo -e "${RED}BLOCKED${NC}: env access outside config: $file:$h"
      done
      scatter_found=1
    fi
  done <<EOF
$STAGED_PY
EOF
  if [ "$scatter_found" -eq 1 ]; then
    # Count BLOCK lines we just printed by re-scanning (keeps ERRORS accurate).
    while IFS= read -r file; do
      [ -z "$file" ] && continue
      [ -f "$file" ] || continue
      is_config_file "$file" && continue
      case "$file" in */tests/*|*/test_*.py|test_*.py) continue ;; esac
      n="$(grep -nE 'os\.environ\.get|os\.getenv' "$file" | grep -vc '# guardrail-ignore' || true)"
      [ -n "$n" ] && [ "$n" -gt 0 ] && ERRORS=$((ERRORS + n))
    done <<EOF
$STAGED_PY
EOF
  else
    pass "No os.environ/os.getenv outside config allowlist in staged files"
  fi

  # ── 3. CORS wildcard = BLOCK ───────────────────────────────────────────────
  echo "── CORS ──"
  cors_found=0
  while IFS= read -r file; do
    [ -z "$file" ] && continue
    [ -f "$file" ] || continue
    hits="$(grep -nE 'allow_methods=\["\*"\]|allow_headers=\["\*"\]' "$file" || true)"
    if [ -n "$hits" ]; then
      printf '%s\n' "$hits" | while IFS= read -r h; do echo -e "${RED}BLOCKED${NC}: CORS wildcard: $file:$h"; done
      cors_found=$((cors_found + $(printf '%s\n' "$hits" | grep -c .)))
    fi
  done <<EOF
$STAGED_PY
EOF
  if [ "$cors_found" -gt 0 ]; then ERRORS=$((ERRORS + cors_found)); else pass "No CORS wildcards in staged files"; fi

  # ── 4. SQLite = BLOCK ──────────────────────────────────────────────────────
  echo "── No SQLite ──"
  sqlite_found=0
  while IFS= read -r file; do
    [ -z "$file" ] && continue
    [ -f "$file" ] || continue
    case "$file" in */tests/*|*/test_*.py|test_*.py) continue ;; esac
    # Config modules legitimately DETECT the DB dialect / hold the default dev URL
    # (e.g. get_db_url().startswith("sqlite://")) — that is declaration/branching,
    # not using sqlite as a prod datastore. Exclude them like config-scatter does.
    is_config_file "$file" && continue
    # Match REAL sqlite usage (module/driver/URL) — not the bare word "sqlite" in
    # a comment (e.g. "works on the sqlite TestStore"). The old `sqlite3?` made the
    # digit optional, so it matched plain "sqlite" prose. Requiring sqlite3 / a
    # sqlite:// URL targets actual usage.
    hits="$(grep -nE 'sqlite3|sqlite://' "$file" | grep -v '# guardrail-ignore' | grep -viE 'comment|docstring|removed|no.*sqlite' || true)"
    if [ -n "$hits" ]; then
      printf '%s\n' "$hits" | while IFS= read -r h; do echo -e "${RED}BLOCKED${NC}: SQLite reference: $file:$h"; done
      sqlite_found=$((sqlite_found + $(printf '%s\n' "$hits" | grep -c .)))
    fi
  done <<EOF
$STAGED_PY
EOF
  if [ "$sqlite_found" -gt 0 ]; then ERRORS=$((ERRORS + sqlite_found)); else pass "No SQLite in staged files"; fi

  # ── 5. Unsanitized file.filename = BLOCK ───────────────────────────────────
  echo "── Security: Path Traversal ──"
  path_found=0
  while IFS= read -r file; do
    [ -z "$file" ] && continue
    [ -f "$file" ] || continue
    case "$file" in */tests/*|*test_*) continue ;; esac
    if grep -q "file\.filename" "$file" && ! grep -qE 'Path.*\.name|_sanitize_filename' "$file"; then
      hits="$(grep -n "file\.filename" "$file" | grep -v '# sanitized' || true)"
      if [ -n "$hits" ]; then
        printf '%s\n' "$hits" | while IFS= read -r h; do echo -e "${RED}BLOCKED${NC}: Unsanitized file.filename: $file:$h"; done
        path_found=$((path_found + $(printf '%s\n' "$hits" | grep -c .)))
      fi
    fi
  done <<EOF
$STAGED_PY
EOF
  if [ "$path_found" -gt 0 ]; then ERRORS=$((ERRORS + path_found)); else pass "All staged file.filename usages sanitized"; fi

  # ── 6. Bare except Exception = WARN ────────────────────────────────────────
  echo "── Error Handling ──"
  bare_found=0
  while IFS= read -r file; do
    [ -z "$file" ] && continue
    [ -f "$file" ] || continue
    case "$file" in */tests/*|*test_*) continue ;; esac
    hits="$(grep -nE 'except Exception.*:[[:space:]]*$' "$file" | grep -v '# guardrail-ignore' || true)"
    if [ -n "$hits" ]; then
      printf '%s\n' "$hits" | while IFS= read -r h; do echo -e "${YELLOW}WARNING${NC}: bare except Exception: $file:$h"; done
      bare_found=$((bare_found + $(printf '%s\n' "$hits" | grep -c .)))
    fi
  done <<EOF
$STAGED_PY
EOF
  if [ "$bare_found" -gt 0 ]; then WARNINGS=$((WARNINGS + bare_found)); else pass "No bare except Exception in staged files"; fi

  # ── 7. One canonical file reader (D-1) = BLOCK ─────────────────────────────
  # docs/architecture/recurring-defect-classes.html D-1: divergent CSV/Excel readers
  # (first-non-error vs max-column, assume-utf8/comma) caused the column PICKER to
  # disagree with the RUN on the same upload (garbled / UnicodeDecodeError). Every
  # uploaded-file → DataFrame read MUST go through services/runtime/csv_io.py
  # (read_csv_robust + the shared excel helper). Escape for a genuinely-fixed-format
  # non-upload reader: append "# guardrail-ignore" with a reason on the line.
  echo "── One File Reader (D-1) ──"
  reader_found=0
  while IFS= read -r file; do
    [ -z "$file" ] && continue
    [ -f "$file" ] || continue
    # csv_io = one public module + its private helpers (_csv_io_*.py, split for §6.2).
    case "$file" in */csv_io.py|*/_csv_io_*.py|*/tests/*|*test_*) continue ;; esac
    hits="$(grep -nE 'pd\.read_csv\(|pd\.read_excel\(|pandas\.read_csv\(|pandas\.read_excel\(' "$file" | grep -v '# guardrail-ignore' || true)"
    if [ -n "$hits" ]; then
      printf '%s\n' "$hits" | while IFS= read -r h; do echo -e "${RED}BLOCKED${NC}: raw pandas reader outside csv_io — use csv_io.read_csv_robust / the shared excel helper (or '# guardrail-ignore: <reason>'): $file:$h"; done
      reader_found=$((reader_found + $(printf '%s\n' "$hits" | grep -c .)))
    fi
  done <<EOF
$STAGED_PY
EOF
  if [ "$reader_found" -gt 0 ]; then ERRORS=$((ERRORS + reader_found)); else pass "No raw file readers outside csv_io (D-1)"; fi

  # ── 8. Boot DB connect via store_with_retry (D-2) = WARN ───────────────────
  # docs/architecture/recurring-defect-classes.html D-2: a module-level Store() at boot
  # that connects without retry crash-loops the pod when Postgres flaps. A staged file
  # introducing a top-level `Store(` should route through store_boot.store_with_retry.
  echo "── Boot DB Retry (D-2) ──"
  boot_found=0
  while IFS= read -r file; do
    [ -z "$file" ] && continue
    [ -f "$file" ] || continue
    case "$file" in */store_boot.py|*/store.py|*/tests/*|*test_*) continue ;; esac
    # A line that constructs Store(...) at the LEFT margin (module level) and the file
    # does NOT import store_with_retry → likely an unguarded boot connect.
    if grep -qE '^_?[a-z_]*store[a-z_]* *= *Store\(' "$file" && ! grep -q 'store_with_retry' "$file"; then
      echo -e "${YELLOW}WARNING${NC}: module-level Store() without store_with_retry (D-2 boot-retry): $file"
      boot_found=$((boot_found + 1))
    fi
  done <<EOF
$STAGED_PY
EOF
  [ "$boot_found" -gt 0 ] && WARNINGS=$((WARNINGS + boot_found)) || pass "Boot DB connects guarded (D-2)"

  # ── 8b. Raw psycopg.connect ratchet (TD-0274) = BLOCK on growth ────────────
  echo "── DB Connections via db_pool ──"
  rawpg_found=0
  while IFS= read -r file; do
    [ -z "$file" ] && continue
    check_raw_pg "$file" || rawpg_found=$((rawpg_found + 1))
  done <<EOF
$STAGED_PY
EOF
  [ "$rawpg_found" -eq 0 ] && pass "No new raw psycopg.connect( outside db_pool"

  # ── 9. T-20 legacy-name gate (staged scope) ────────────────────────────────
  echo "── Legacy Names (T-20) ──"
  # No file list: the gate resolves the staged set itself (ACMR), so a staged
  # .yaml/.json/.sh — which STAGED_SOURCE deliberately filters out — is still gated.
  naming_gate --staged

  echo ""
  echo "═══════════════════════════════"
  if [ "$ERRORS" -gt 0 ]; then
    echo -e "${RED}FAILED${NC}: $ERRORS error(s), $WARNINGS warning(s)"
    exit 1
  elif [ "$WARNINGS" -gt 0 ]; then
    echo -e "${YELLOW}PASSED WITH WARNINGS${NC}: $WARNINGS warning(s)"
    exit 0
  else
    echo -e "${GREEN}ALL CLEAN${NC}"
    exit 0
  fi
fi

# ─────────────────────────────────────────────────────────────────────────────
# REPO MODE (default) — whole-tree scan for CI. Original behaviour preserved.
# ─────────────────────────────────────────────────────────────────────────────

# ── 1. File size (language-aware budget + legacy ratchet) ────────────────────
echo "── File Size ──"
oversized=0
while IFS= read -r file; do
  if ! check_file_size "$file"; then oversized=$((oversized + 1)); fi
done < <(find services/ scripts/ -type f \( -name "*.py" -o -name "*.ts" -o -name "*.tsx" \) \
         -not -path "*/__pycache__/*" -not -path "*/node_modules/*" -not -path "*/.venv/*" \
         -not -path "*/dist/*" -not -path "*/build/*"
         find services/ apps/ -type f -name "*.rs" -not -path "*/target/*" -not -path "*/node_modules/*")
[ "$oversized" -eq 0 ] && pass "All source files are within budget or legacy ceiling"

# ── 2. Config scatter (os.environ.get outside config.py) ─────────────────────
echo "── Config Scatter ──"
# Route through the SINGLE `is_config_file` allowlist that staged mode already
# uses, instead of a second hand-rolled `grep -v` chain. The duplicate list
# drifted once (MR !394 Package 4P added config_llm.py / config_integrations.py
# to `is_config_file` only), which made this whole-tree CI check report the
# config home itself as scattered config — the exact inversion the guardrail
# exists to prevent. One allowlist, one place to register a config module.
scatter=$(grep -rn "os\.environ\.get\|os\.getenv" services/ --include="*.py" \
  | grep -v "__pycache__" \
  | grep -v "# guardrail-ignore" \
  | while IFS= read -r line; do
      file="${line%%:*}"
      is_config_file "$file" && continue
      printf '%s\n' "$line"
    done \
  || true)
if [ -n "$scatter" ]; then
  while IFS= read -r line; do
    warn "env access outside config: $line"
  done <<EOF
$scatter
EOF
else
  pass "No os.environ.get outside config allowlist"
fi

# ── 3. CORS wildcards ────────────────────────────────────────────────────────
echo "── CORS ──"
cors_wild=$(grep -rn 'allow_methods=\["\*"\]\|allow_headers=\["\*"\]' services/ --include="*.py" || true)
if [ -n "$cors_wild" ]; then
  while IFS= read -r line; do
    fail "CORS wildcard: $line"
  done <<EOF
$cors_wild
EOF
else
  pass "No CORS wildcards"
fi

# ── 4. Bare except Exception ─────────────────────────────────────────────────
echo "── Error Handling ──"
bare_except=$(grep -rn "except Exception.*:\s*$" services/ --include="*.py" \
  | grep -v "__pycache__" \
  | grep -v "tests/" \
  | grep -v "# guardrail-ignore" \
  || true)
if [ -n "$bare_except" ]; then
  # Print the EXACT total first (TD-0560): the list is truncated for readability,
  # but the count is the net-new yardstick and must not be.
  bare_total=$(printf '%s\n' "$bare_except" | grep -c .)
  echo -e "${YELLOW}WARNING${NC}: bare except Exception: ${bare_total} total (first 10 listed)"
  printf '%s\n' "$bare_except" | head -10 | sed 's/^/    /'
  WARNINGS=$((WARNINGS + bare_total))
else
  pass "No bare except Exception in production code"
fi

# ── 5. Path traversal risk (user input → file path without sanitize) ─────────
echo "── Security: Path Traversal ──"
path_risk=""
while IFS= read -r file; do
  if grep -q "file\.filename" "$file" && ! grep -q "Path.*\.name\|_sanitize_filename" "$file"; then
    matches=$(grep -n "file\.filename" "$file" | grep -v "# sanitized")
    if [ -n "$matches" ]; then
      path_risk="$matches"
    fi
  fi
done < <(grep -rl "file\.filename" services/ --include="*.py" | grep -v __pycache__ | grep -v tests/)
if [ -n "$path_risk" ]; then
  while IFS= read -r line; do
    fail "Unsanitized file.filename: $line"
  done <<EOF
$path_risk
EOF
else
  pass "All file.filename usages are sanitized"
fi

# ── 6. SQLite usage ──────────────────────────────────────────────────────────
echo "── No SQLite ──"
# Config modules legitimately DETECT the DB dialect / hold the default dev URL
# (e.g. is_test_mode() → get_db_url().startswith("sqlite://")). Route each hit
# through the SINGLE is_config_file allowlist that staged mode + config-scatter
# already use, instead of scattering per-file "# guardrail-ignore" comments into
# config.py (one predicate, one place to register a config module — TD-0108 DRY).
sqlite_use=$(grep -rnE "sqlite3|sqlite://" services/ --include="*.py" \
  | grep -v "__pycache__" \
  | grep -v "tests/" \
  | grep -v "# guardrail-ignore" \
  | grep -v "comment\|docstring\|removed\|no.*sqlite" \
  | while IFS= read -r line; do
      file="${line%%:*}"
      is_config_file "$file" && continue
      printf '%s\n' "$line"
    done \
  || true)
if [ -n "$sqlite_use" ]; then
  while IFS= read -r line; do
    fail "SQLite reference: $line"
  done <<EOF
$sqlite_use
EOF
else
  pass "No SQLite in production code"
fi

# ── 7. Hardcoded secrets pattern ─────────────────────────────────────────────
# NOTE: deep secret/PII scanning now lives in scripts/secret-scan.sh (staged-diff
# aware, full provider catalog). This light check stays for CI defense-in-depth.
echo "── Secrets ──"
secrets=$(grep -rn "sk-ant-\|sk-proj-\|AKIA[0-9A-Z]\{16\}\|ghp_[A-Za-z0-9]\{36\}" services/ --include="*.py" \
  | grep -v "__pycache__" \
  | grep -v "tests/" \
  || true)
if [ -n "$secrets" ]; then
  while IFS= read -r line; do
    fail "Possible secret: $line"
  done <<EOF
$secrets
EOF
else
  pass "No hardcoded secrets detected"
fi

# ── 7b. Raw psycopg.connect ratchet (TD-0274) ────────────────────────────────
echo "── DB Connections via db_pool ──"
rawpg_found=0
while IFS= read -r file; do
  [ -z "$file" ] && continue
  check_raw_pg "$file" || rawpg_found=$((rawpg_found + 1))
done < <(grep -rlE 'psycopg\.connect\(' services/ --include="*.py" | grep -v __pycache__)
[ "$rawpg_found" -eq 0 ] && pass "No raw psycopg.connect( growth outside db_pool ($RAW_PG_BASELINE)"

# ── 8. T-20 legacy-name gate (whole repo) ────────────────────────────────────
echo "── Legacy Names (T-20) ──"
naming_gate

# ── Summary ──────────────────────────────────────────────────────────────────
echo ""
echo "═══════════════════════════════"
if [ "$ERRORS" -gt 0 ]; then
  echo -e "${RED}FAILED${NC}: $ERRORS error(s), $WARNINGS warning(s)"
  exit 1
elif [ "$WARNINGS" -gt 0 ]; then
  echo -e "${YELLOW}PASSED WITH WARNINGS${NC}: $WARNINGS warning(s)"
  exit 0
else
  echo -e "${GREEN}ALL CLEAN${NC}"
  exit 0
fi
