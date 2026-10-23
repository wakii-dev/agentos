#!/usr/bin/env bash
# Preflight for measurements on the LOCAL kind cluster `agentos`: make the
# Temporal worker idle before a timed run (FAQ golden, latency/cost probes), so
# a backlog of kb-ingest / scheduled runs does not skew the numbers.
#
# Usage:
#   ./scripts/kind-drain-temporal.sh                              # dry-run (default): list only
#   ./scripts/kind-drain-temporal.sh --terminate \
#       --reason "faq golden preflight" [--keep-prefix kb-ingest-,sched-run-]
#   ./scripts/kind-drain-temporal.sh --pause-schedules tmp/paused-schedules.txt
#   ./scripts/kind-drain-temporal.sh --unpause-schedules tmp/paused-schedules.txt
#
# Modes:
#   (none)                  list Running workflows + unpaused schedules; change nothing.
#   --terminate             terminate every Running workflow except ids starting with a
#                           --keep-prefix entry (comma-separated, flag repeatable).
#                           Every id terminated is printed and written to
#                           tmp/kind-drain-terminated-<UTC timestamp>.txt.
#   --reason TEXT           reason recorded on terminate / pause (default below).
#   --pause-schedules FILE  pause every unpaused schedule; write their ids to FILE
#                           (refuses to overwrite a non-empty FILE — it is the restore list).
#   --unpause-schedules FILE  unpause exactly the ids listed in FILE.
#   --pause-schedules runs before --terminate, so no new run starts mid-drain.
#
# Exit codes: 0 ok · 1 usage / runtime error · 2 refused context · 3 admintools pod not found.
#
# ⚠ AgentOps v2 is LIVE on this machine (cluster/ns `ho-agentops`). This script
#   runs ONLY against kube context `kind-agentos` and never against CI.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
KCTX="${KUBE_CONTEXT:-kind-agentos}"
INFRA_NS="agentos-infra"
TEMPORAL_NS="default"
POD_PREFIX="temporal-admintools"
REASON="kind-drain-temporal preflight (idle worker before measurement)"

say()  { printf "\033[1;36m==>\033[0m %s\n" "$*" >&2; }
ok()   { printf "\033[1;32m ✓\033[0m %s\n" "$*" >&2; }
warn() { printf "\033[1;33m !\033[0m %s\n" "$*" >&2; }
err()  { printf "\033[1;31m ✗\033[0m %s\n" "$*" >&2; }

usage() { sed -n '2,25p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//' >&2; }

# ─── args ─────────────────────────────────────────────────────────────────────
DO_TERMINATE=0
PAUSE_FILE=""
UNPAUSE_FILE=""
KEEP_PREFIXES=()

while [ $# -gt 0 ]; do
  case "$1" in
    --terminate) DO_TERMINATE=1; shift ;;
    --reason) [ $# -ge 2 ] || { err "--reason needs a value"; exit 1; }; REASON="$2"; shift 2 ;;
    --keep-prefix)
      [ $# -ge 2 ] || { err "--keep-prefix needs a value"; exit 1; }
      IFS=',' read -r -a _kp <<< "$2"
      for p in "${_kp[@]}"; do [ -n "$p" ] && KEEP_PREFIXES+=("$p"); done
      shift 2 ;;
    --pause-schedules) [ $# -ge 2 ] || { err "--pause-schedules needs FILE"; exit 1; }; PAUSE_FILE="$2"; shift 2 ;;
    --unpause-schedules) [ $# -ge 2 ] || { err "--unpause-schedules needs FILE"; exit 1; }; UNPAUSE_FILE="$2"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) err "unknown argument: $1"; usage; exit 1 ;;
  esac
done

if [ -n "$UNPAUSE_FILE" ] && { [ -n "$PAUSE_FILE" ] || [ "$DO_TERMINATE" -eq 1 ]; }; then
  err "--unpause-schedules cannot be combined with --pause-schedules or --terminate"; exit 1
fi

# ─── HARD GUARD: kind-agentos only, never AgentOps v2, never CI ──────────────
# Same pattern as deploy-fast.sh::assert_v3_target: pin the context by name AND
# by the cluster it resolves to, so a `use-context` elsewhere cannot redirect us.
assert_kind_target() {
  local blob="${KCTX}|${INFRA_NS}"
  case "$blob" in
    *agentops*)
      err "refusing to run: a target contains 'agentops' (AgentOps v2) → $blob"; exit 2 ;;
  esac
  if [ "$KCTX" != "kind-agentos" ]; then
    err "refusing to run: kube context must be exactly 'kind-agentos', got '$KCTX'."; exit 2
  fi
  local ctx_cluster
  ctx_cluster="$(kubectl config view -o jsonpath="{.contexts[?(@.name==\"$KCTX\")].context.cluster}" 2>/dev/null || true)"
  if [ "$ctx_cluster" != "kind-agentos" ]; then
    err "refusing to run: context '$KCTX' resolves to cluster '${ctx_cluster:-<none>}', expected kind-agentos."
    exit 2
  fi
}
assert_kind_target

command -v jq >/dev/null 2>&1 || { err "jq is required on the host"; exit 1; }

# Every cluster call goes through kc, so the context is never implicit.
kc() { kubectl --context "$KCTX" "$@"; }

POD="$(kc get pods -n "$INFRA_NS" -o name 2>/dev/null \
  | sed 's#^pod/##' | grep "^${POD_PREFIX}" | head -n 1 || true)"
if [ -z "$POD" ]; then
  err "no pod with prefix '$POD_PREFIX' in namespace $INFRA_NS (context $KCTX)"; exit 3
fi
case "$POD" in *agentops*) err "refusing to run: pod name contains 'agentops' → $POD"; exit 2 ;; esac

# </dev/null: never let kubectl exec swallow the stdin of the read loops below.
tctl() { kc exec -n "$INFRA_NS" "$POD" -- temporal "$@" --namespace "$TEMPORAL_NS" </dev/null; }

# "<workflowId> <runId> <type>" per Running workflow.
list_running() {
  tctl workflow list --query 'ExecutionStatus="Running"' -o jsonl \
    | jq -r 'select(.execution) | "\(.execution.workflowId) \(.execution.runId) \(.type.name // "-")"'
}
# scheduleId per unpaused schedule.
list_unpaused_schedules() {
  tctl schedule list -o jsonl | jq -r 'select(.scheduleId) | select((.info.paused // false) | not) | .scheduleId'
}

is_kept() {
  local id="$1" p
  for p in "${KEEP_PREFIXES[@]+"${KEEP_PREFIXES[@]}"}"; do
    case "$id" in "$p"*) return 0 ;; esac
  done
  return 1
}

say "target: context=$KCTX pod=$INFRA_NS/$POD temporal-namespace=$TEMPORAL_NS"

# ─── unpause (restore) ───────────────────────────────────────────────────────
if [ -n "$UNPAUSE_FILE" ]; then
  [ -f "$UNPAUSE_FILE" ] || { err "no such file: $UNPAUSE_FILE"; exit 1; }
  n=0
  while IFS= read -r sid || [ -n "$sid" ]; do
    [ -z "$sid" ] && continue
    tctl schedule toggle --schedule-id "$sid" --unpause --reason "$REASON (restore)" >/dev/null
    echo "$sid"; n=$((n + 1))
  done < "$UNPAUSE_FILE"
  ok "unpaused $n schedule(s) listed in $UNPAUSE_FILE"
  exit 0
fi

# ─── pause schedules (before terminate, so nothing new starts) ───────────────
if [ -n "$PAUSE_FILE" ]; then
  if [ -s "$PAUSE_FILE" ]; then
    err "refusing to overwrite non-empty $PAUSE_FILE (it is a restore list; unpause it first)"; exit 1
  fi
  mkdir -p "$(dirname "$PAUSE_FILE")"
  : > "$PAUSE_FILE"
  n=0
  while IFS= read -r sid; do
    [ -z "$sid" ] && continue
    tctl schedule toggle --schedule-id "$sid" --pause --reason "$REASON" >/dev/null
    echo "$sid" >> "$PAUSE_FILE"; echo "$sid"; n=$((n + 1))
  done < <(list_unpaused_schedules)
  ok "paused $n schedule(s); restore list: $PAUSE_FILE"
fi

# ─── terminate ───────────────────────────────────────────────────────────────
if [ "$DO_TERMINATE" -eq 1 ]; then
  mkdir -p "$REPO_ROOT/tmp"
  out="$REPO_ROOT/tmp/kind-drain-terminated-$(date -u +%Y%m%dT%H%M%SZ).txt"
  : > "$out"
  n=0; kept=0
  while read -r wid rid _type; do
    [ -z "$wid" ] && continue
    if is_kept "$wid"; then kept=$((kept + 1)); continue; fi
    tctl workflow terminate --workflow-id "$wid" --run-id "$rid" --reason "$REASON" >/dev/null
    echo "$wid" | tee -a "$out"; n=$((n + 1))
  done < <(list_running)
  ok "terminated $n workflow(s), kept $kept; ids written to $out"
fi

# ─── dry-run report ──────────────────────────────────────────────────────────
if [ "$DO_TERMINATE" -eq 0 ] && [ -z "$PAUSE_FILE" ]; then
  say "Running workflows (workflowId runId type):"
  running="$(list_running)"
  if [ -n "$running" ]; then printf '%s\n' "$running"; else echo "  (none)"; fi
  say "Unpaused schedules:"
  sched="$(list_unpaused_schedules)"
  if [ -n "$sched" ]; then printf '%s\n' "$sched"; else echo "  (none)"; fi
  ok "dry-run: nothing changed (use --terminate / --pause-schedules FILE to act)"
fi
