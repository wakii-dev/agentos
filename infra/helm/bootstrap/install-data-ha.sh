#!/usr/bin/env bash
# Idempotent install of the data-HA tier (R-9/R-10/R-11) onto the local kind sandbox:
#   • PgBouncer (transaction pooling) in front of the Postgres PRIMARY   (R-9/T-3)
#   • a streaming read-replica standby of the existing primary           (R-10/T-4)
#   • Redis Sentinel HA (1 master + 1 replica + 3 sentinels)             (R-11/T-5)
#
# It does NOT touch the app charts or the existing single `redis` pod — Stage 2 switches
# app config over (AGENTOPS_DB_READ_URL, AGENTOPS_DB_URL→pgbouncer, AGENTOPS_REDIS_SENTINELS).
# Everything here is additive and idempotent: re-running reuses the generated replication
# password (so the standby never breaks on re-run), re-creates roles/pg_hba/secrets only
# when needed, and `kubectl apply`s manifests (declarative, safe to repeat).
#
# USAGE:
#   bash infra/helm/bootstrap/install-data-ha.sh          # full install (Stage 2)
#   bash infra/helm/bootstrap/install-data-ha.sh check    # validate manifests only (no mutation)
#
# PREREQ: the kind cluster + ns ho-agentops-infra + the primary postgres-postgresql-0 are up
# (infra/helm/bootstrap/install-all.sh). Runbook: docs/runbook/data-ha-local.md.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
K8S_LOCAL="$REPO_ROOT/infra/k8s/local"
INFRA_NS="ho-agentops-infra"
PRIMARY_POD="postgres-postgresql-0"
PRIMARY_SECRET="postgres-postgresql"
HBA_FILE="/opt/bitnami/postgresql/conf/pg_hba.conf"
POD_CIDR="10.244.0.0/16"   # kind pod network (single-node /24 ⊂ /16)
MODE="${1:-apply}"

say() { echo -e "\033[1;36m==>\033[0m $*"; }
die() { echo -e "\033[1;31mERROR:\033[0m $*" >&2; exit 1; }

# ── preflight ────────────────────────────────────────────────────────────────
command -v kubectl >/dev/null || die "kubectl not found"
kubectl get ns "$INFRA_NS" >/dev/null 2>&1 || die "namespace $INFRA_NS missing — run install-all.sh first"

# psql helper on the primary (superuser). Password via env (same pattern as install-all.sh);
# generated secrets are passed over STDIN, never argv.
SUPER_PW="$(kubectl get secret -n "$INFRA_NS" "$PRIMARY_SECRET" -o jsonpath='{.data.postgres-password}' | base64 -d)"
pg_super() { kubectl exec -n "$INFRA_NS" "$PRIMARY_POD" -- env PGPASSWORD="$SUPER_PW" psql -U postgres -v ON_ERROR_STOP=1 "$@"; }
pg_super_stdin() { kubectl exec -i -n "$INFRA_NS" "$PRIMARY_POD" -- env PGPASSWORD="$SUPER_PW" psql -U postgres -v ON_ERROR_STOP=1 -f -; }

# ── check mode: validate manifests only, mutate nothing ───────────────────────
if [ "$MODE" = "check" ]; then
  say "Validating manifests (kubectl apply --dry-run=client)"
  for f in pgbouncer.yaml postgres-replica.yaml redis-ha.yaml; do
    kubectl apply -n "$INFRA_NS" --dry-run=client -f "$K8S_LOCAL/$f" >/dev/null \
      && say "  OK  $f" || die "invalid manifest: $f"
  done
  say "check OK (no changes applied)"
  exit 0
fi

kubectl get pod -n "$INFRA_NS" "$PRIMARY_POD" >/dev/null 2>&1 \
  || die "primary pod $PRIMARY_POD not found — run install-all.sh first"

# ── 1. replication password (REUSE on re-run so the live standby never breaks) ─
if kubectl get secret -n "$INFRA_NS" postgres-replica-auth >/dev/null 2>&1; then
  say "Reusing existing replication password (postgres-replica-auth)"
  REPL_PW="$(kubectl get secret -n "$INFRA_NS" postgres-replica-auth -o jsonpath='{.data.replication-password}' | base64 -d)"
else
  say "Generating a new replication password"
  REPL_PW="$(openssl rand -hex 24)"
fi

# ── 2. replicator role + idle-in-txn guard (idempotent; password over STDIN) ───
say "Ensure 'replicator' role + idle_in_transaction guard on the primary"
pg_super_stdin <<SQL
DO \$do\$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'replicator') THEN
    CREATE ROLE replicator WITH REPLICATION LOGIN PASSWORD '${REPL_PW}';
  ELSE
    ALTER ROLE replicator WITH REPLICATION LOGIN PASSWORD '${REPL_PW}';
  END IF;
END \$do\$;
-- Keep the TD-0315 idle-in-transaction guard effective BEHIND the pooler (where the
-- app's libpq ``options`` startup param is ignored). Role-level default, server-side.
ALTER ROLE agentops SET idle_in_transaction_session_timeout = '60000';
SQL

# ── 3. pg_hba replication rule + reload (idempotent) ──────────────────────────
say "Ensure pg_hba allows replication from the pod network, then reload"
kubectl exec -n "$INFRA_NS" "$PRIMARY_POD" -- bash -ec \
  "grep -q 'replication[[:space:]]\+replicator' '$HBA_FILE' || \
   echo 'host replication replicator ${POD_CIDR} scram-sha-256' >> '$HBA_FILE'"
pg_super -tAc "SELECT pg_reload_conf();" >/dev/null

# ── 4. secrets (declarative apply = idempotent) ───────────────────────────────
say "Apply Secret postgres-replica-auth"
kubectl create secret generic postgres-replica-auth -n "$INFRA_NS" \
  --from-literal=replication-password="$REPL_PW" \
  --from-literal=postgres-password="$SUPER_PW" \
  --dry-run=client -o yaml | kubectl apply -f -

say "Apply Secret pgbouncer-userlist (SCRAM verifier copied from pg_authid — pass-through)"
VERIFIER="$(pg_super -tAc "SELECT rolpassword FROM pg_authid WHERE rolname='agentops';")"
[ -n "$VERIFIER" ] || die "could not read agentops SCRAM verifier from pg_authid"
kubectl create secret generic pgbouncer-userlist -n "$INFRA_NS" \
  --from-literal=userlist.txt="\"agentops\" \"${VERIFIER}\"" \
  --dry-run=client -o yaml | kubectl apply -f -

# ── 5. apply manifests ────────────────────────────────────────────────────────
say "Apply PgBouncer / read-replica / Redis-Sentinel manifests"
kubectl apply -n "$INFRA_NS" -f "$K8S_LOCAL/pgbouncer.yaml"
kubectl apply -n "$INFRA_NS" -f "$K8S_LOCAL/postgres-replica.yaml"
kubectl apply -n "$INFRA_NS" -f "$K8S_LOCAL/redis-ha.yaml"

# ── 6. wait for rollouts ──────────────────────────────────────────────────────
say "Wait for rollouts"
kubectl rollout status deploy/pgbouncer         -n "$INFRA_NS" --timeout=120s
kubectl rollout status statefulset/postgres-replica -n "$INFRA_NS" --timeout=360s
kubectl rollout status statefulset/redis-ha     -n "$INFRA_NS" --timeout=180s
kubectl rollout status deploy/redis-sentinel    -n "$INFRA_NS" --timeout=120s

# ── 7. verify ─────────────────────────────────────────────────────────────────
say "Verify streaming replication (expect one 'streaming' row)"
pg_super -tAc "SELECT application_name, state, sync_state FROM pg_stat_replication;" || true
say "Verify Sentinel sees the master (expect redis-ha-0 + num-slaves≥1)"
SENTINEL_POD="$(kubectl get pod -n "$INFRA_NS" -l app=redis-sentinel -o jsonpath='{.items[0].metadata.name}')"
kubectl exec -n "$INFRA_NS" "$SENTINEL_POD" -- redis-cli -p 26379 \
  sentinel master mymaster | grep -E 'name|ip|num-slaves|num-other-sentinels|flags' || true

say "DONE. Stage 2 switches app config (host 'pgbouncer' is auto-detected — NO ?pgbouncer=true"
say "marker needed; keeps the DSN valid for direct consumers like migrate.py):"
say "  AGENTOPS_DB_URL      → pgbouncer.$INFRA_NS.svc.cluster.local:6432/agentops"
say "  AGENTOPS_DB_READ_URL → postgres-replica.$INFRA_NS.svc.cluster.local:5432/agentops"
say "  AGENTOPS_REDIS_SENTINELS → redis-sentinel.$INFRA_NS.svc.cluster.local:26379 (master mymaster)"
