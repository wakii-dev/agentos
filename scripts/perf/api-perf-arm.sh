#!/usr/bin/env bash
# R-37 / T-39 — one arm of the Granian before/after capacity measurement.
#
# Runs the CANONICAL closed-loop driver (services/runtime/ai/eval/kb_load_test.py, the
# tool that produced the ~5.3 rps/pod baseline in
# docs/_handoff/enterprise-scale-25k-stage-2-perf-done.md) through the kind ingress, and
# records the api pod's CPU alongside it. No measurement logic lives here: this script
# only guarantees that the "before" (uvicorn) and "after" (granian) arms see IDENTICAL
# conditions, which is the whole point of an A/B.
#
#   scripts/perf/api-perf-arm.sh before
#   scripts/perf/api-perf-arm.sh after-w1
#   scripts/perf/api-perf-arm.sh after-w3
#
# Env overrides: LEVELS, DURATION_S, OUT_ROOT, BASE_URL, WARMUP_S.
#
# Why a warm-up: the first KB turn on a fresh pod pays a one-off cost (embedding model
# load + pool/JIT warm) — the smoke run measured 5.9 s for turn #1 then 0.8 s for turn
# #2. Without a warm-up that cost lands inside concurrency level 1 and shifts the whole
# ramp, differently in each arm depending on when the pod restarted.
set -euo pipefail

LABEL="${1:-}"
if [ -z "$LABEL" ]; then
  echo "usage: $(basename "$0") <label>   # e.g. before | after-w1 | after-w3" >&2
  exit 2
fi

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$REPO_ROOT"

# Guard: this repo only, this cluster only (wave-1 brief — a sibling v2 repo/cluster
# exists on this machine and must never be touched).
ORIGIN="$(git remote get-url origin)"
case "$ORIGIN" in
  */aix-bo/agentos.git) : ;;
  *) echo "REFUSING: origin is '$ORIGIN', expected */aix-bo/agentos.git" >&2; exit 1 ;;
esac

CTX="kind-agentos"
NS="agentos"
PY="${PY:-$REPO_ROOT/.venv/bin/python}"
BASE_URL="${BASE_URL:-https://agentos.test:8443/api}"
QUESTIONS="${QUESTIONS:-scripts/perf/kb-load-questions.jsonl}"
LEVELS="${LEVELS:-1,2,4,8,12,16}"
DURATION_S="${DURATION_S:-45}"
WARMUP_S="${WARMUP_S:-20}"
OUT_ROOT="${OUT_ROOT:-/tmp/agentos-perf}"
OUT="$OUT_ROOT/$LABEL"
mkdir -p "$OUT"

kc() { kubectl --context "$CTX" -n "$NS" "$@"; }

# --field-selector: the chart also leaves COMPLETED migrate/seed pods carrying this
# label, and `items[0]` picked one of those once ("cannot exec into a container in a
# completed pod"). Only a Running pod is the server under test.
POD="$(kc get pods -l app=agentos-api --field-selector status.phase=Running \
        -o jsonpath='{.items[0].metadata.name}')"
echo "== arm '$LABEL' =="
echo "pod:      $POD"
echo "server:   $(kc exec "$POD" -c api -- sh -c 'tr "\0" " " < /proc/1/cmdline' 2>/dev/null)"
echo "workers:  GRANIAN_WORKERS=$(kc exec "$POD" -c api -- sh -c 'echo $GRANIAN_WORKERS' 2>/dev/null)"
echo "limits:   $(kc get pod "$POD" -o jsonpath='{.spec.containers[0].resources.limits}')"
echo "restarts: $(kc get pod "$POD" -o jsonpath='{.status.containerStatuses[0].restartCount}')"

# Record the environment of this arm so a later reader can tell the arms apart without
# trusting prose.
{
  echo "label=$LABEL"
  echo "pod=$POD"
  echo "cmdline=$(kc exec "$POD" -c api -- sh -c 'tr "\0" " " < /proc/1/cmdline' 2>/dev/null)"
  echo "granian_workers=$(kc exec "$POD" -c api -- sh -c 'echo $GRANIAN_WORKERS' 2>/dev/null)"
  echo "limits=$(kc get pod "$POD" -o jsonpath='{.spec.containers[0].resources.limits}')"
  echo "llm_base_url_standard=$(kc exec "$POD" -c api -- sh -c 'echo $LLM_BASE_URL_STANDARD' 2>/dev/null)"
  echo "levels=$LEVELS duration_s=$DURATION_S warmup_s=$WARMUP_S"
  echo "started_at=$(date -Iseconds)"
} > "$OUT/arm.env"

echo "-- warm-up (${WARMUP_S}s @ c1, discarded) --"
"$PY" scripts/perf/kb_load_local.py --base-url "$BASE_URL" --levels 1 \
  --duration-s "$WARMUP_S" --questions "$QUESTIONS" --out "$OUT/warmup" >/dev/null 2>&1 || {
  echo "WARN: warm-up failed; continuing so the real error surfaces in the measured run" >&2
}

# Sample the container's own CPU accounting through the run. The baseline's limiter
# claim came from `kubectl top`, but this cluster has NO metrics-server (verified
# 2026-10-16: `kubectl top pod` → "Metrics API not available"), so read the cgroup v2
# counter inside the pod instead — same quantity (cumulative CPU-µs), no add-on needed.
( while :; do
    printf '%s %s\n' "$(date +%H:%M:%S)" \
      "$(kc exec "$POD" -c api -- sh -c 'grep ^usage_usec /sys/fs/cgroup/cpu.stat' 2>/dev/null)"
    sleep 5
  done ) > "$OUT/pod-cpu.txt" 2>&1 &
TOP_PID=$!
trap 'kill "$TOP_PID" 2>/dev/null || true' EXIT

echo "-- measured ramp levels=$LEVELS x ${DURATION_S}s --"
"$PY" scripts/perf/kb_load_local.py --base-url "$BASE_URL" --levels "$LEVELS" \
  --duration-s "$DURATION_S" --questions "$QUESTIONS" --out "$OUT" 2>&1 | tee "$OUT/driver.log"

kill "$TOP_PID" 2>/dev/null || true
trap - EXIT

echo "-- restarts after run: $(kc get pod "$POD" -o jsonpath='{.status.containerStatuses[0].restartCount}') --"
# Peak cores = max delta between consecutive usage_usec samples / sample interval.
echo "-- peak CPU over the run (cores, from cgroup deltas) --"
awk '/usage_usec/ {u=$3; if (p) {d=(u-p)/5e6; if (d>m) m=d} p=u} END {printf "%.2f cores\n", m}' \
  "$OUT/pod-cpu.txt"
echo "results: $OUT  (load_test.json, load_test.html, turns.jsonl, pod-cpu.txt, arm.env)"
