#!/usr/bin/env bash
# Postgres Streaming Replication Setup Script
# [DEFERRED-INFRA] Actual execution requires provisioned clusters.
# Default: --dry-run (outputs SQL + pg_hba.conf needed)
set -euo pipefail

DRY_RUN=true
ACTION="setup"
PRIMARY_HOST="postgres-vn-primary.agentops.internal"
PRIMARY_PORT=5432
REPLICATOR_USER="replicator"

usage() {
  cat <<EOF
Usage: $0 [OPTIONS]

Options:
  --dry-run         Show what would be done (default)
  --execute         Actually run commands (requires DB access)
  --promote REGION  Promote standby in REGION to primary
  --status          Show replication status
  -h, --help        Show this help

Examples:
  $0 --dry-run
  $0 --promote jp --dry-run
  $0 --status --dry-run
EOF
  exit 0
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run) DRY_RUN=true; shift ;;
    --execute) DRY_RUN=false; shift ;;
    --promote) ACTION="promote"; PROMOTE_REGION="${2:-}"; shift 2 ;;
    --status) ACTION="status"; shift ;;
    -h|--help) usage ;;
    *) echo "Unknown option: $1"; usage ;;
  esac
done

print_setup_sql() {
  cat <<'SQL'
-- Step 1: Create replication user on primary
CREATE ROLE replicator WITH REPLICATION LOGIN PASSWORD 'INJECT-VIA-SECRET';

-- Step 2: Configure primary postgresql.conf
-- wal_level = replica
-- max_wal_senders = 10
-- wal_keep_size = '2GB'
-- synchronous_standby_names = ''

-- Step 3: pg_hba.conf entries for standby connections
-- host replication replicator 10.0.0.0/8 scram-sha-256
-- host replication replicator 172.16.0.0/12 scram-sha-256
SQL
}

print_standby_setup() {
  local region=$1
  cat <<EOF
-- Standby setup for region: ${region}
-- 1. pg_basebackup from primary:
--    pg_basebackup -h ${PRIMARY_HOST} -p ${PRIMARY_PORT} -U ${REPLICATOR_USER} -D /var/lib/postgresql/data -Fp -Xs -P -R
-- 2. Verify standby.signal exists in data directory
-- 3. Verify primary_conninfo in postgresql.auto.conf:
--    primary_conninfo = 'host=${PRIMARY_HOST} port=${PRIMARY_PORT} user=${REPLICATOR_USER} application_name=agentops-${region}'
-- 4. Start PostgreSQL on standby
EOF
}

print_promote_sql() {
  local region=$1
  cat <<EOF
-- Promote standby in region: ${region}
-- Step 1: Verify replication lag is acceptable
--   SELECT now() - pg_last_xact_replay_timestamp() AS lag;
-- Step 2: Promote standby
--   SELECT pg_promote(wait_seconds => 60);
-- Step 3: Update DNS to point to new primary
-- Step 4: Reconfigure other standbys to replicate from new primary
-- Step 5: Demote old primary to standby (when recovered)
EOF
}

print_status_sql() {
  cat <<'SQL'
-- Check replication status on primary:
SELECT client_addr, application_name, state, sent_lsn, write_lsn, flush_lsn, replay_lsn,
       now() - write_lag AS write_lag,
       now() - flush_lag AS flush_lag,
       now() - replay_lag AS replay_lag
FROM pg_stat_replication;

-- Check standby status (run on standby):
SELECT pg_is_in_recovery(), pg_last_wal_receive_lsn(), pg_last_wal_replay_lsn(),
       now() - pg_last_xact_replay_timestamp() AS replication_lag;
SQL
}

echo "=== AgentOps Postgres Streaming Replication ==="
echo "Mode: $([ "$DRY_RUN" = true ] && echo 'DRY-RUN' || echo 'EXECUTE')"
echo "Action: ${ACTION}"
echo ""

case "$ACTION" in
  setup)
    echo "--- Primary Setup SQL ---"
    print_setup_sql
    echo ""
    for region in jp eu us; do
      echo "--- Standby Setup: ${region} ---"
      print_standby_setup "$region"
      echo ""
    done
    ;;
  promote)
    echo "--- Promote Region: ${PROMOTE_REGION} ---"
    print_promote_sql "${PROMOTE_REGION}"
    ;;
  status)
    echo "--- Replication Status Queries ---"
    print_status_sql
    ;;
esac

if [ "$DRY_RUN" = true ]; then
  echo ""
  echo "[DRY-RUN] No changes made. Use --execute to apply (requires DB connectivity)."
else
  echo "[DEFERRED-INFRA] Execute mode requires provisioned Postgres clusters."
  exit 1
fi
