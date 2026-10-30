#!/usr/bin/env bash
# connectors/agentos-mcps-template/run-tests.sh — the ONE way to run this template's suite
# (sdk + conformance checker + every servers/<x>/tests), locally and in agentos CI
# (job `mcps-template-tests`, GitLab #1600).
#
#   bash connectors/agentos-mcps-template/run-tests.sh            # every system
#   bash connectors/agentos-mcps-template/run-tests.sh example-hr # one system
#
# Each system is its own image with its own requirements, so each gets its OWN venv and its
# OWN pytest process — exactly like the per-system jobs in this template's .gitlab-ci.yml.
# Systems are discovered from servers/*/requirements-dev.txt, so a new system is covered
# without touching agentos CI. Pure: servers bind 127.0.0.1 only, no infra, no network
# except pip (G13 allows it on the machine).
#
# Env: PYTHON (default python3, needs >=3.12), MCPS_VENV_ROOT (default: a fresh temp dir,
#      removed on exit; set it to reuse venvs between runs). Exit 0 only when every system
#      passed; zero systems found is a failure, never a pass. bash 3.2-safe.
set -uo pipefail

TEMPLATE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY="${PYTHON:-python3}"

if [ -n "${MCPS_VENV_ROOT:-}" ]; then
  VENV_ROOT="$MCPS_VENV_ROOT"
  mkdir -p "$VENV_ROOT"
else
  VENV_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/mcps-template-venvs.XXXXXX")"
  trap 'rm -rf "$VENV_ROOT"' EXIT
fi

systems=()
if [ "$#" -gt 0 ]; then
  for s in "$@"; do
    if [ ! -f "$TEMPLATE/servers/$s/requirements-dev.txt" ]; then
      echo "run-tests: unknown system '$s' (no servers/$s/requirements-dev.txt)" >&2
      exit 2
    fi
    systems+=("$s")
  done
else
  for req in "$TEMPLATE"/servers/*/requirements-dev.txt; do
    [ -f "$req" ] || continue
    systems+=("$(basename "$(dirname "$req")")")
  done
fi
if [ "${#systems[@]}" -eq 0 ]; then
  echo "run-tests: no servers/*/requirements-dev.txt found — refusing to report a pass" >&2
  exit 2
fi

failed=()
for s in "${systems[@]}"; do
  echo "=== $s"
  venv="$VENV_ROOT/$s"
  if [ ! -x "$venv/bin/python" ]; then
    "$PY" -m venv "$venv" || { failed+=("$s(venv)"); continue; }
  fi
  if ! "$venv/bin/python" -m pip install -q --disable-pip-version-check \
      -r "$TEMPLATE/servers/$s/requirements-dev.txt"; then
    failed+=("$s(pip)"); continue
  fi
  # cd so the template's own pytest.ini (not agentos pyproject addopts) is the rootdir config.
  if ! (cd "$TEMPLATE" && "$venv/bin/python" -m pytest -p no:cacheprovider "servers/$s"); then
    failed+=("$s")
  fi
done

if [ "${#failed[@]}" -gt 0 ]; then
  echo "run-tests: FAILED: ${failed[*]} (of ${#systems[@]} systems)" >&2
  exit 1
fi
echo "run-tests: all ${#systems[@]} systems green: ${systems[*]}"
