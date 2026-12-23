# scripts/lib/repo-python.sh — ONE place that picks the Python interpreter for the
# local gates (pre-commit step F, lint-guardrails legacy-name gate). TD-0066 / TD-1501.
#
# Source it, then: PY="$(repo_python)" || <fail loudly>.  Run from the repo root.
#
# Order (unchanged from the TD-0066 hook block):
#   .venv/bin/python          macOS / Linux venv
#   .venv/Scripts/python.exe  Windows venv (git-bash)
#   python3, python           whatever is on PATH
# Each candidate must actually START (`-c 'import sys'`), not merely exist: on
# Windows `python3`/`python` on PATH are often the WindowsApps App-execution-alias
# stubs, which `command -v` finds but which exit non-zero ("Python was not found").
# On macOS/Linux a real interpreter passes the probe, so behaviour there is the same
# as before — the probe only skips interpreters that cannot run anyway.
#
# bash 3.2 safe (macOS default bash).

repo_python() { # → prints the interpreter path/name; exit 1 when none can run
  for _rp_cand in .venv/bin/python .venv/Scripts/python.exe python3 python; do
    case "$_rp_cand" in
      .venv/*) [ -x "$_rp_cand" ] || continue ;;
      *) command -v "$_rp_cand" >/dev/null 2>&1 || continue ;;
    esac
    if "$_rp_cand" -c 'import sys' >/dev/null 2>&1; then
      printf '%s\n' "$_rp_cand"
      return 0
    fi
  done
  return 1
}
