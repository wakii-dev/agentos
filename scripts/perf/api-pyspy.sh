#!/usr/bin/env bash
# R-37 / T-39 — py-spy flamegraph of the api pod WHILE it is under the perf load.
#
#   scripts/perf/api-pyspy.sh before
#   scripts/perf/api-pyspy.sh after-w3
#
# ADR-0067 §2.5 puts "profile first, optimise second" ahead of any serialiser swap, so
# this captures where api CPU actually goes before and after the server change. A
# profile of an IDLE pod is worthless, so the script drives the same closed-loop load
# as the measured arm and samples during it.
#
# py-spy is in services/requirements.txt, i.e. present in images built after T-39. For
# an older image (the "before" arm) pass PYSPY=/tmp/py-spy after copying a linux
# binary in with `kubectl cp` — no network is needed, and the api pod cannot reach PyPI
# anyway (NetworkPolicy; see values-perf.yaml).
#
# Sampling flags are MEASURED, not guessed: at the py-spy default blocking mode with
# --rate 100 the sampler fell "122.20s behind in sampling" inside a 40 s window on this
# arm64 pod and produced a degenerate 2-stack profile (only idle frames). With
# --nonblocking --rate 10 the same pod yielded 432 samples / 68 distinct stacks and real
# leaves (torch/spaCy/psycopg). Keep both flags.
#
# Env: CONCURRENCY (default 4 = the measured saturation point), SAMPLE_S, RATE, OUT_ROOT.
set -euo pipefail

LABEL="${1:-}"
if [ -z "$LABEL" ]; then
  echo "usage: $(basename "$0") <label>" >&2
  exit 2
fi

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$REPO_ROOT"

ORIGIN="$(git remote get-url origin)"
case "$ORIGIN" in
  */aix-bo/agentos.git) : ;;
  *) echo "REFUSING: origin is '$ORIGIN', expected */aix-bo/agentos.git" >&2; exit 1 ;;
esac

CTX="kind-agentos"; NS="agentos"
PY="${PY:-$REPO_ROOT/.venv/bin/python}"
BASE_URL="${BASE_URL:-https://agentos.test:8443/api}"
QUESTIONS="${QUESTIONS:-scripts/perf/kb-load-questions.jsonl}"
CONCURRENCY="${CONCURRENCY:-4}"
SAMPLE_S="${SAMPLE_S:-40}"
RATE="${RATE:-10}"
OUT_ROOT="${OUT_ROOT:-/tmp/agentos-perf}"
OUT="$OUT_ROOT/$LABEL"
PYSPY="${PYSPY:-py-spy}"
mkdir -p "$OUT"

kc() { kubectl --context "$CTX" -n "$NS" "$@"; }
# --field-selector: the chart also leaves COMPLETED migrate/seed pods carrying this
# label, and `items[0]` picked one of those once ("cannot exec into a container in a
# completed pod"). Only a Running pod is the server under test.
POD="$(kc get pods -l app=agentos-api --field-selector status.phase=Running \
        -o jsonpath='{.items[0].metadata.name}')"
echo "== pyspy '$LABEL' on $POD (c=$CONCURRENCY, sample=${SAMPLE_S}s, bin=$PYSPY) =="

# Load for long enough to cover BOTH sampling passes plus ramp-up slack.
LOAD_S=$(( SAMPLE_S * 2 + 30 ))
"$PY" scripts/perf/kb_load_local.py --base-url "$BASE_URL" --levels "$CONCURRENCY" \
  --duration-s "$LOAD_S" --questions "$QUESTIONS" --out "$OUT/pyspy-load" \
  >"$OUT/pyspy-load.log" 2>&1 &
LOAD_PID=$!
trap 'kill "$LOAD_PID" 2>/dev/null || true' EXIT
sleep 10  # let the load reach steady state before sampling

# --subprocesses: granian's workers are CHILD processes of pid 1, so without this the
# profile of a multi-worker pod would show only the idle supervisor.
echo "-- flamegraph (${SAMPLE_S}s) --"
kc exec "$POD" -c api -- "$PYSPY" record --pid 1 --subprocesses --nonblocking \
  --duration "$SAMPLE_S" --rate "$RATE" --format flamegraph \
  --output "/tmp/flame-$LABEL.svg" 2>&1 | tail -3
echo "-- folded stacks (${SAMPLE_S}s) --"
kc exec "$POD" -c api -- "$PYSPY" record --pid 1 --subprocesses --nonblocking \
  --duration "$SAMPLE_S" --rate "$RATE" --format raw \
  --output "/tmp/flame-$LABEL.folded" 2>&1 | tail -3

kc cp "$NS/$POD:/tmp/flame-$LABEL.svg" "$OUT/flame-$LABEL.svg" -c api >/dev/null 2>&1 || true
kc cp "$NS/$POD:/tmp/flame-$LABEL.folded" "$OUT/flame-$LABEL.folded" -c api >/dev/null 2>&1 || true

kill "$LOAD_PID" 2>/dev/null || true
trap - EXIT
wait "$LOAD_PID" 2>/dev/null || true

echo "-- top 15 self-time frames (from folded stacks) --"
if [ -s "$OUT/flame-$LABEL.folded" ]; then
  awk -F' ' '{n=$NF; $NF=""; split($0,p,";"); leaf=p[length(p)];
              gsub(/^ +| +$/,"",leaf); tot[leaf]+=n; all+=n}
             END {for (k in tot) printf "%7.2f%%  %s\n", 100*tot[k]/all, k}' \
    "$OUT/flame-$LABEL.folded" | sort -rn | head -15 | tee "$OUT/flame-$LABEL.top.txt"
else
  echo "NO FOLDED OUTPUT — see the py-spy stderr above (recorded as a real failure)"
fi
echo "artifacts: $OUT/flame-$LABEL.svg  $OUT/flame-$LABEL.folded  $OUT/flame-$LABEL.top.txt"
