#!/usr/bin/env bash
# ci_remediation.sh — bring a deployed environment (CI/UAT/PROD) back to a clean
# state after the "RunWorkflow.run() missing 2 required positional arguments" crash.
#
# 5 steps, SAFE (idempotent + dry-run first):
#   0) Pre-flight (read-only)
#   1) Migrate schema  (idempotent, gated — harmless if already current)
#   2) Clean Temporal  (DRY-RUN -> APPLY when you confirm):
#        - terminate LEGACY RunWorkflow executions (started with <3 args)
#        - delete broken schedules (fire "RunWorkflow" directly, not "ScheduledRunWorkflow")
#      Only legacy items are touched; valid runs (3-arg) / schedules (ScheduledRunWorkflow) KEPT.
#   3) Restart worker  (only when APPLY=1)
#   4) Verify
#
# REQUIRES: run from a machine with kubectl pointed at the target cluster, with
#           ci_temporal_cleanup.py in the SAME directory as this script.
#
# USAGE:
#   ./ci_remediation.sh            # default: migrate + DRY-RUN cleanup (deletes nothing)
#   APPLY=1 ./ci_remediation.sh    # actually terminate/delete + restart worker
#   NS=<ns> APPLY=1 ./ci_remediation.sh   # if the namespace differs
set -euo pipefail

# ===== CONFIG — verify these match the target cluster =====
NS="${NS:-ho-agentops}"                       # app namespace
API_DEPLOY="${API_DEPLOY:-agentops-api}"
WORKER_DEPLOY="${WORKER_DEPLOY:-agentops-worker}"
APPLY="${APPLY:-0}"                            # 0 = dry-run cleanup only · 1 = real terminate/delete + restart
HERE="$(cd "$(dirname "$0")" && pwd)"
CLEANUP_PY="${CLEANUP_PY:-$HERE/ci_temporal_cleanup.py}"

say(){ printf '\n\033[1;36m==> %s\033[0m\n' "$*"; }
err(){ printf '\033[1;31m!! %s\033[0m\n' "$*" >&2; }

[ -f "$CLEANUP_PY" ] || { err "missing $CLEANUP_PY (keep it in the same directory)"; exit 2; }

# ===== 0. PRE-FLIGHT (read-only) =====
say "0. Pre-flight — context: $(kubectl config current-context)  ns: $NS  APPLY=$APPLY"
kubectl get pods -n "$NS" 2>/dev/null | grep -E "NAME|agentops-(api|worker)" || true
echo "-- arity-error lines in worker (last 200):"
kubectl logs -n "$NS" deploy/"$WORKER_DEPLOY" --tail=200 2>/dev/null \
  | grep -c "missing 2 required positional" || true

# ===== 1. MIGRATE SCHEMA (idempotent, gated; exit!=0 -> abort via set -e) =====
say "1. Migrate schema (python -m services.runtime.migrate)"
kubectl exec -n "$NS" deploy/"$API_DEPLOY" -- python -m services.runtime.migrate

# ===== 2a. TEMPORAL CLEANUP — DRY-RUN (list, delete nothing) =====
say "2a. Temporal cleanup — DRY-RUN (list legacy items only)"
kubectl exec -i -n "$NS" deploy/"$WORKER_DEPLOY" -- python - < "$CLEANUP_PY"

# ===== 2b. APPLY (only when APPLY=1) =====
if [ "$APPLY" = "1" ]; then
  say "2b. Temporal cleanup — APPLY (terminate + delete legacy items)"
  kubectl exec -i -n "$NS" deploy/"$WORKER_DEPLOY" -- python - --apply < "$CLEANUP_PY"

  say "3. Restart worker (pick up clean state)"
  kubectl rollout restart deploy/"$WORKER_DEPLOY" -n "$NS"
  kubectl rollout status  deploy/"$WORKER_DEPLOY" -n "$NS" --timeout=180s
else
  say "2b. SKIPPED apply (APPLY=0). Review the LEGACY list above, then re-run: APPLY=1 ./ci_remediation.sh"
fi

# ===== 4. VERIFY =====
say "4. Verify"
kubectl get pods -n "$NS" 2>/dev/null | grep -E "agentops-(api|worker)" || true
if [ "$APPLY" = "1" ]; then
  echo "-- wait 25s then count NEW arity errors (expect 0):"
  sleep 25
  kubectl logs -n "$NS" deploy/"$WORKER_DEPLOY" --tail=300 --since=60s 2>/dev/null \
    | grep -c "missing 2 required positional" || echo 0
fi
echo "-- schema version stamped (latest 3):"
kubectl exec -n "$NS" deploy/"$API_DEPLOY" -- python -c "
import os, psycopg
with psycopg.connect(os.environ['AGENTOPS_DB_URL']) as c:
    cur = c.cursor()
    cur.execute('select version, applied_by, applied_at from schema_migrations order by applied_at desc limit 3')
    [print('   ', *r) for r in cur.fetchall()]
" 2>/dev/null || echo "   (could not read schema_migrations — check manually)"

say "DONE (APPLY=$APPLY)"
[ "$APPLY" = "1" ] || echo "-> This was a DRY-RUN. When the LEGACY list looks right, run: APPLY=1 ./ci_remediation.sh"
