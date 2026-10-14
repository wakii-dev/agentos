# Runbook — Data-HA tier on local kind (PgBouncer · PG read replica · Redis Sentinel)

> **Owner:** Backend + DevOps · **Spec:** `docs/specs/enterprise-scale-25k.html` (R-9/R-10/R-11, T-3/T-4/T-5) · **Agent:** E1-data (Stage 1)
>
> **Goal:** stand up the enterprise-scale data tier on the local `ho-agentops` kind cluster —
> a transaction pooler in front of Postgres, a streaming read replica, and a Sentinel-managed
> HA Redis — **additively**, without touching the existing primary or the existing single
> `redis` pod. Stage 2 flips the app config over.

---

## 0. What this installs & why (decisions)

| Component | What | Why this shape (lightest / portable / k8s-standard) |
|---|---|---|
| **PgBouncer** (R-9) | 1 Deployment, `pool_mode=transaction`, in front of the primary | A KB turn releases its DB connection before the LLM wait (TD-0315), so transaction pooling multiplexes many turns onto a small server pool — lets the API scale horizontally without exhausting `max_connections`. Standalone `edoburu/pgbouncer` (pure k8s, no chart/licensing); on AWS swap for RDS Proxy by config. |
| **PG read replica** (R-10) | 1 StatefulSet, streaming hot standby of the EXISTING primary | The primary is a `standalone` bitnami release with live data + a custom pgvector image; converting it to `architecture: replication` would re-init it. ADD a standby instead — the primary already supports streaming (`wal_level=replica`, `max_wal_senders=16`, `hot_standby=on`), so only a replication role + pg_hba line are added, **no primary restart**. Same pgvector image ⇒ HNSW indexes + `vector` extension replicate for free. |
| **Redis Sentinel** (R-11) | StatefulSet (1 master + 1 replica) + Deployment (3 sentinels, quorum 2) | Exactly the specced topology; `redis:7-alpine` + raw k8s (lightest, no bitnami licensing). The bootstrap asks Sentinel "who is master?" on every start, so a rejoining old master returns as a replica (no split brain). On AWS use ElastiCache (managed failover) — the client is sentinel-aware so either works by config. |

**PgBouncer auth = SCRAM pass-through:** the userlist holds the agentops **SCRAM verifier**
copied verbatim from `pg_authid` (not plaintext, not md5), and the same secret authenticates
both the client→PgBouncer and PgBouncer→Postgres legs. Nothing secret is committed — the
install script generates the userlist Secret from the live cluster.

**Prepared statements:** the app disables psycopg server-side prepared statements behind the
pooler (`prepare_threshold=None`, `services/runtime/db_scaling.py`) — the portable fix for
"prepared statement does not exist" under transaction pooling. Stage 2 appends `?pgbouncer=true`
to the app DSN so `db_pool` strips it + flips the flag.

Files: `infra/k8s/local/{pgbouncer,postgres-replica,redis-ha}.yaml`,
`infra/helm/bootstrap/install-data-ha.sh`.

---

## 1. Install

```bash
# Prereq: install-all.sh has created the cluster + ns ho-agentops-infra + the primary.
bash infra/helm/bootstrap/install-data-ha.sh          # full install (idempotent)
bash infra/helm/bootstrap/install-data-ha.sh check    # validate manifests only, no mutation
```

The script (idempotent, re-runnable):
1. reuses or generates the replication password (Secret `postgres-replica-auth`);
2. ensures the `replicator` role + the role-level `idle_in_transaction_session_timeout`;
3. appends a `host replication replicator 10.244.0.0/16 scram-sha-256` line to the primary's
   `pg_hba.conf` and reloads (no restart);
4. writes the PgBouncer userlist Secret (`pgbouncer-userlist`) from the live SCRAM verifier;
5. `kubectl apply`s the three manifests and waits for rollouts;
6. prints the replication + Sentinel verification.

---

## 2. Verify

```bash
NS=ho-agentops-infra

# ── Pods ──
kubectl get pods -n $NS -l app=pgbouncer
kubectl get pods -n $NS -l app=postgres-replica
kubectl get pods -n $NS -l 'app in (redis-ha,redis-sentinel)'

# ── PgBouncer reachable + pooling ──
kubectl exec -n $NS deploy/pgbouncer -- sh -c 'nc -z 127.0.0.1 6432 && echo pgbouncer-up'
# (optional) SHOW POOLS via psql to the admin console — see edoburu docs.

# ── Streaming replication (on the PRIMARY) ──
PW=$(kubectl get secret -n $NS postgres-postgresql -o jsonpath='{.data.postgres-password}' | base64 -d)
kubectl exec -n $NS postgres-postgresql-0 -- env PGPASSWORD="$PW" psql -U postgres -x -c \
  "SELECT application_name, state, sync_state, write_lag, flush_lag, replay_lag,
          pg_wal_lsn_diff(pg_current_wal_lsn(), replay_lsn) AS bytes_behind
     FROM pg_stat_replication;"
# EXPECT: one row, state=streaming, bytes_behind small (≈0 when idle).

# ── Replication LAG (on the REPLICA) ──
kubectl exec -n $NS postgres-replica-0 -- env PGPASSWORD="$PW" psql -U postgres -tAc \
  "SELECT pg_is_in_recovery(), COALESCE(EXTRACT(EPOCH FROM (now() - pg_last_xact_replay_timestamp())),0) AS lag_seconds;"
# EXPECT: t | <small>   (t = is a standby serving reads)

# ── Retrieval actually reads committed KB content on the replica (sanity) ──
kubectl exec -n $NS postgres-replica-0 -- env PGPASSWORD="$PW" psql -U postgres -d agentops -tAc \
  "SELECT count(*) FROM kb_chunk;"   # same count as primary once caught up

# ── Redis Sentinel sees the master + 1 replica + 2 peers ──
SENT=$(kubectl get pod -n $NS -l app=redis-sentinel -o jsonpath='{.items[0].metadata.name}')
kubectl exec -n $NS "$SENT" -- redis-cli -p 26379 sentinel master mymaster | \
  grep -E 'name|num-slaves|num-other-sentinels|flags'
# EXPECT: num-slaves:1, num-other-sentinels:2, flags:master
kubectl exec -n $NS "$SENT" -- redis-cli -p 26379 sentinel get-master-addr-by-name mymaster
# EXPECT: redis-ha-0.redis-ha.<ns>.svc.cluster.local  6379
```

---

## 3. Failover drills

### 3a. Postgres — read continuity + manual promote (R-10)

On a **single kind node** auto-failover is not meaningful (one node); the drill proves (a) reads
continue on the replica while the primary is down, and (b) a replica can be promoted to accept
writes.

```bash
NS=ho-agentops-infra
# Simulate primary outage.
kubectl scale statefulset/postgres-postgresql -n $NS --replicas=0
# READS still work on the replica (this is what AGENTOPS_DB_READ_URL points at):
kubectl exec -n $NS postgres-replica-0 -- env PGPASSWORD="$PW" psql -U postgres -d agentops -tAc \
  "SELECT count(*) FROM kb_chunk;"            # ✓ retrieval keeps answering

# To restore WRITES, promote the replica (local = manual; prod = operator auto-promote):
kubectl exec -n $NS postgres-replica-0 -- env PGPASSWORD="$PW" psql -U postgres -tAc \
  "SELECT pg_promote();"                      # replica becomes read-write
kubectl exec -n $NS postgres-replica-0 -- env PGPASSWORD="$PW" psql -U postgres -tAc \
  "SELECT pg_is_in_recovery();"               # EXPECT f (now a primary)

# Recover: bring the old primary back; re-seed the standby relationship (see §4 / re-run install).
kubectl scale statefulset/postgres-postgresql -n $NS --replicas=1
```

> App behaviour during the outage: `read_connection()` targets the replica; if the replica itself
> is briefly unreachable it **degrades to the primary** (metric `agentops_db_read_replica_degrade_total`),
> and `hybrid_search` falls back to the caller's connection — retrieval never hard-fails.

### 3b. Redis — Sentinel auto-failover (R-11)

```bash
NS=ho-agentops-infra
SENT=$(kubectl get pod -n $NS -l app=redis-sentinel -o jsonpath='{.items[0].metadata.name}')
# Kill the master; Sentinel (quorum 2/3) promotes redis-ha-1 within ~down-after (5s)+failover.
kubectl delete pod -n $NS redis-ha-0
sleep 12
kubectl exec -n $NS "$SENT" -- redis-cli -p 26379 sentinel get-master-addr-by-name mymaster
# EXPECT: redis-ha-1.redis-ha.<ns>.svc.cluster.local  6379   (failed over)

# redis-ha-0 is recreated by the StatefulSet; its bootstrap asks Sentinel who the master is
# and rejoins as a REPLICA (no split brain). Verify:
kubectl exec -n $NS redis-ha-0 -- redis-cli info replication | grep -E 'role:|master_host:'
# EXPECT: role:slave, master_host:redis-ha-1...
```

> App behaviour: the client (E1-redis, `services/runtime/cache.py`) is sentinel-aware and follows
> the new master; losing Redis entirely degrades safely to Postgres (cache/singleflight/quota are
> fail-safe, correctness unchanged — R-11).

---

## 4. Rollback (all additive — the primary + existing `redis` are untouched)

```bash
NS=ho-agentops-infra
# 1. Point app config back at the primary + single redis (Stage-2 overlay revert) and redeploy.
# 2. Remove the HA additions:
kubectl delete -n $NS -f infra/k8s/local/redis-ha.yaml
kubectl delete -n $NS -f infra/k8s/local/postgres-replica.yaml
kubectl delete -n $NS -f infra/k8s/local/pgbouncer.yaml
kubectl delete -n $NS secret postgres-replica-auth pgbouncer-userlist
kubectl delete -n $NS pvc -l app=postgres-replica    # standby data (re-basebackups on reinstall)
# 3. (optional) drop the replication grant on the primary:
kubectl exec -n $NS postgres-postgresql-0 -- env PGPASSWORD="$PW" psql -U postgres -c \
  "DROP ROLE IF EXISTS replicator;"
#    and remove the 'host replication replicator ...' line from
#    /opt/bitnami/postgresql/conf/pg_hba.conf, then SELECT pg_reload_conf();
```

---

## 5. Stage-2 app config wiring (what flips the app over)

Set on the **api + worker** charts (overlay / `env.ci`), then redeploy:

| Env | Value | Consumer |
|---|---|---|
| `AGENTOPS_DB_URL` | `postgresql://agentops:<pw>@pgbouncer.ho-agentops-infra.svc.cluster.local:6432/agentops` | all writes/reads via the pooler. The **host "pgbouncer" is auto-detected** by `db_scaling.split_pgbouncer_marker` ⇒ pooled connections get `prepare_threshold=None`. NO `?pgbouncer=true` marker needed — so the DSN stays a plain, valid libpq string that the **direct** consumers (`migrate.py`, `session_vault`, `worker_activities`, …) also accept. |
| `AGENTOPS_DB_READ_URL` | `postgresql://agentops:<pw>@postgres-replica.ho-agentops-infra.svc.cluster.local:5432/agentops` | retrieval + audit reads (`db_scaling.read_connection`, `hybrid_search`) |
| `AGENTOPS_REDIS_SENTINELS` | `redis-sentinel.ho-agentops-infra.svc.cluster.local:26379` | sentinel-aware Redis client (E1-redis) |
| `AGENTOPS_REDIS_SENTINEL_MASTER` | `mymaster` | — |

> **Why host-detection, not a `?pgbouncer=true` marker, for `AGENTOPS_DB_URL`:** several callers
> connect to that DSN with `psycopg.connect()` **directly** (not through `db_pool.pooled_connection`),
> e.g. `services/runtime/migrate.py`. libpq rejects an unknown `pgbouncer` keyword, so a marked DSN
> there would break migrations. The pgbouncer **hostname** carries the signal instead — valid for
> everyone. Migrations run their DDL once per statement, so they never reach psycopg's prepare
> threshold ⇒ safe through the transaction pooler. The explicit `?pgbouncer=true` marker is reserved
> for a prod pooler whose hostname is NOT obvious (e.g. AWS RDS Proxy); there, run migrations against
> a **direct primary DSN** (bypassing the pooler) since direct consumers can't strip the marker.

> ⚠️ **Only set `AGENTOPS_DB_READ_URL` on serving pods** that retrieve already-committed KB content
> (api/worker chat path). Do **not** set it in a context that ingests then retrieves in one
> uncommitted transaction — that path needs read-your-writes and must stay on the primary.

---

## 6. Production migration path (FPT Cloud / AWS)

- **Postgres HA:** replace the ADD-a-standby pattern with a managed operator for **automatic
  failover** — **CloudNativePG** (k8s-native, portable across FPT Cloud/AWS; streaming replication
  + automated failover + backups) or a managed service (AWS RDS Multi-AZ + a read replica). Point
  `AGENTOPS_DB_READ_URL` at the managed reader endpoint. Use a **replication slot** (prod) so the
  standby never misses recycled WAL.
- **Pooler:** PgBouncer as a chart/sidecar, or **AWS RDS Proxy** (also transaction-pooling — keep
  the `?pgbouncer=true` marker so prepared statements stay disabled). Add TLS + `requirepass`-grade
  auth and scope `pg_hba`/security-groups to the pooler only.
- **Redis:** **ElastiCache** (Multi-AZ, automatic failover) or a managed Sentinel/cluster; keep the
  sentinel-aware client. Add `requirepass` + `sentinel auth-pass` + TLS.

## 7. Caveats (local only)

- The `pg_hba.conf` line is appended to the running primary's file; a bitnami **chart upgrade** of
  the primary could regenerate `pg_hba.conf` and drop it — re-run `install-data-ha.sh` to re-add
  (idempotent). Prod uses the operator/chart values, not a runtime append.
- No auth on Redis (parity with the existing `redis.yaml`); add `requirepass` for any shared/prod env.
- Single kind node ⇒ no real AZ spread; multi-AZ anti-affinity/PDB are handled separately (T-9).
