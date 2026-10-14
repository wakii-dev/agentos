# Database Operations — AgentOps Production

| Field | Value |
|-------|-------|
| **Owner** | DBA + Platform Team |
| **Last updated** | 2026-05-20 |
| **Status** | ⚠️ STALE — describes fictional CNPG topology; see banner below |
| **Companion docs** | [stateful-infra-bootstrap.md](./stateful-infra-bootstrap.md), [disaster-recovery.md](./disaster-recovery.md), [env-and-secrets-matrix.md](./env-and-secrets-matrix.md), [secrets-architecture.md](./secrets-architecture.md), [production-deployment-runbook.md §2.3/§2.5](./production-deployment-runbook.md) |

---

> ## 🔴 STALE — DO NOT TRUST THE TOPOLOGY IN THIS DOC (flagged 2026-06-07)
>
> An architecture board reconciliation found this document describes a **fictional CloudNativePG (CNPG) cluster** (`cnpg-agentops`, primary + 2 replicas, PgBouncer pooler, Barman, WAL→Ceph S3, RPO 15m). **None of that is deployed.** The actual reality (verified against charts + live cluster):
>
> - **Single standalone Bitnami `postgresql` StatefulSet** (`postgres-postgresql-0`, 1 pod) on a custom image `agentops/postgresql-pgvector:16.4-pgvector0.8.2` (PG 16.4 + pgvector 0.8.2). **No CNPG, no operator, no replicas, no PgBouncer.**
> - **No WAL archiving and no PITR.** DR = logical `pg_dump` to object store and/or PVC/volume snapshot. **RPO = the dump/snapshot interval, NOT 15 minutes.**
> - Migrations run **on every api+worker boot** under Postgres advisory lock `0x41474F50` (idempotent, orphan-guarded) — there is **no Alembic** (the "migrate to Alembic" roadmap item below is withdrawn).
> - Hyperscaler envs (aws/gcp) use **managed RDS/CloudSQL — Track B** (`infra/helm/postgres/enable-pgvector.sql`), not a self-hosted cluster.
>
> **Authoritative topology/backup/migration source:** [`production-deployment-runbook.md` §2.3 / §2.5](./production-deployment-runbook.md) and [`production-readiness-checklist.md` v2.1](./production-readiness-checklist.md). Read those first. The body of this doc (§2 Topology, §4 Backup/WAL, §RPO) is retained for history but is **factually wrong** and is queued for a full reconciliation pass.

---

## 1. Mục đích

Tài liệu này mô tả toàn bộ quy trình vận hành PostgreSQL cho hệ thống AgentOps production, bao gồm:

- Topology và kết nối database.
- Schema migration strategy (hiện tại và lộ trình).
- Backup, restore, PITR.
- Off-AZ backup cho single-AZ deployment.
- Maintenance (vacuum, reindex, pooling).
- SQLite → Postgres migration runbook.
- Audit retention và compliance.
- Pre-deploy backup gate.

**Decisions áp dụng:** D4 (RPO 15ph, RTO 1h/2-4h), D5 (CNPG primary+2 replicas, single-AZ), D6 (Temporal chung CNPG), D7 (Ceph S3 WAL archive), D9 (off-AZ backup).

---

## 2. Database Topology

### 2.1 CNPG Cluster

| Attribute | Value |
|-----------|-------|
| Cluster name | `cnpg-agentops` |
| Namespace | `ho-agentops-infra` |
| Instances | 3 (1 primary + 2 replicas) |
| Sync replication | `synchronous_commit = remote_apply`, quorum `any 1` |
| PostgreSQL version | 16.x (latest stable) |
| Storage class | Ceph RBD (`csi-rbd-sc`) |
| Volume size | 50Gi (primary), 50Gi (replicas) |

### 2.2 Databases

| Database | Mục đích | Owner |
|----------|----------|-------|
| `agentops` | Application data (runs, agents, audit_events, sessions…) | `app_agentops` |
| `temporal` | Temporal persistence (workflow history, visibility) | `temporal_user` |

### 2.3 Connection Strings

```
# Read-Write (primary) — App dùng endpoint này
postgres://app_agentops:<password>@cnpg-agentops-rw.ho-agentops-infra.svc:5432/agentops?sslmode=require

# Read-Only (replicas) — cho reporting/analytics
postgres://app_agentops:<password>@cnpg-agentops-ro.ho-agentops-infra.svc:5432/agentops?sslmode=require

# Temporal
postgres://temporal_user:<password>@cnpg-agentops-rw.ho-agentops-infra.svc:5432/temporal?sslmode=require
```

**Lưu ý:** App (`AGENTOPS_DB_URL`) luôn trỏ vào `-rw` service. Không dùng `-ro` cho write workload.

### 2.4 PgBouncer (Connection Pooling Sidecar)

CNPG tích hợp PgBouncer sidecar trên mỗi pod:

| Parameter | Value |
|-----------|-------|
| Pool mode | `transaction` |
| Default pool size | 200 |
| Max client connections | 1000 |
| Service endpoint | `cnpg-agentops-pooler-rw.ho-agentops-infra.svc:5432` |

App nên kết nối qua pooler endpoint thay vì direct connection khi concurrent connections > 50.

---

## 3. Schema Migration

### 3.1 Current State — Auto-on-Startup

Hiện tại schema được apply tự động khi API khởi động:

- File: `services/runtime/migrations.py`
- Cơ chế: List `POSTGRES_SCHEMA` chứa các `CREATE TABLE IF NOT EXISTS` + `CREATE INDEX IF NOT EXISTS`.
- 14 tables: `runs`, `run_steps`, `approvals`, `audit_events`, `artifacts`, `sessions`, `agents`, `capabilities`, `agent_capabilities`, `agent_invocations`, `policy_decisions`, `idempotency_keys`, `handoff_events`, `evidence_refs`, `contributions`.
- **Không có version tracking** — không biết schema đang ở version nào.
- **Không hỗ trợ ALTER/DROP** — chỉ idempotent CREATE.

**Rủi ro:**
- Không rollback được schema change.
- Không detect drift giữa code và DB thực tế.
- Multiple API pods race condition khi apply cùng lúc (mitigated bởi IF NOT EXISTS nhưng không safe cho ALTER).

### 3.2 Future State — Alembic Migration Roadmap

#### Phase A: Migration Version Table (ngắn hạn)

Thêm bảng tracking mà không thay đổi flow hiện tại:

```sql
CREATE TABLE IF NOT EXISTS schema_migrations (
    version TEXT PRIMARY KEY,
    description TEXT,
    applied_at TIMESTAMPTZ DEFAULT NOW(),
    applied_by TEXT DEFAULT current_user
);

-- Ghi nhận schema hiện tại là version 001
INSERT INTO schema_migrations (version, description)
VALUES ('001', 'initial schema - 14 tables + indexes')
ON CONFLICT (version) DO NOTHING;
```

#### Phase B: Introduce Alembic

```ini
# alembic.ini (đặt tại services/runtime/alembic.ini)
[alembic]
script_location = migrations
sqlalchemy.url = env://AGENTOPS_DB_URL

[loggers]
keys = root,sqlalchemy,alembic

[handlers]
keys = console

[formatters]
keys = generic

[logger_root]
level = WARN
handlers = console

[logger_sqlalchemy]
level = WARN
handlers =
qualname = sqlalchemy.engine

[logger_alembic]
level = INFO
handlers =
qualname = alembic

[handler_console]
class = StreamHandler
args = (sys.stderr,)
level = NOTSET
formatter = generic

[formatter_generic]
format = %(levelname)-5.5s [%(name)s] %(message)s
datefmt = %H:%M:%S
```

```python
# migrations/env.py
import os
from alembic import context
from sqlalchemy import engine_from_config, pool

config = context.config
config.set_main_option("sqlalchemy.url", os.environ["AGENTOPS_DB_URL"])

def run_migrations_online():
    connectable = engine_from_config(
        config.get_section(config.config_ini_section),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=None)
        with context.begin_transaction():
            context.run_migrations()

run_migrations_online()
```

```python
# migrations/versions/001_initial_schema.py
"""Initial schema — port existing CREATE TABLE statements.

Revision ID: 001
Create Date: 2026-XX-XX
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "001"
down_revision = None

def upgrade():
    # Port toàn bộ POSTGRES_SCHEMA từ migrations.py
    op.create_table("runs",
        sa.Column("run_id", sa.Text, primary_key=True),
        sa.Column("workflow_id", sa.Text, nullable=False),
        sa.Column("workflow_version", sa.Text, nullable=False),
        sa.Column("status", sa.Text, nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("inputs_json", JSONB, nullable=False),
        sa.Column("outputs_json", JSONB),
        sa.Column("error", sa.Text),
        sa.Column("workspace", sa.Text, nullable=False),
        sa.Column("initiator", sa.Text),
    )
    # ... (port remaining tables tương tự)

def downgrade():
    op.drop_table("runs")
    # ... drop remaining tables
```

#### Phase C: Expand-Contract cho Breaking Changes

Quy trình cho mỗi breaking schema change:

1. **Expand**: Thêm column/table mới, giữ cũ → deploy code đọc cả hai.
2. **Migrate data**: Backfill data từ cũ sang mới.
3. **Contract**: Remove column/table cũ sau khi confirm code mới stable (≥1 release cycle).

```
Timeline: expand (deploy N) → backfill (job) → contract (deploy N+2, skip 1 release)
```

---

## 4. Backup Strategy

### 4.1 Tổng quan

| Parameter | Value |
|-----------|-------|
| RPO | 15 phút (WAL archive interval) |
| RTO | 1h (pod failure), 2-4h (AZ down) |
| Base backup | Daily 02:00 UTC+7 |
| PITR window | 7 ngày |
| WAL archive target | Ceph S3 bucket `agentops-wal-archive-prod` |
| Backup tool | Barman (tích hợp CNPG) |

### 4.2 WAL Archiving — Ceph S3

```yaml
# Trong CNPG Cluster spec
apiVersion: postgresql.cnpg.io/v1
kind: Cluster
metadata:
  name: cnpg-agentops
  namespace: ho-agentops-infra
spec:
  instances: 3
  postgresql:
    parameters:
      archive_timeout: "900"  # 15 phút = RPO target
      wal_level: "replica"
      max_wal_senders: "10"
      synchronous_commit: "remote_apply"
      synchronous_standby_names: "ANY 1 (*)"
  backup:
    barmanObjectStore:
      destinationPath: "s3://agentops-wal-archive-prod/cnpg-agentops/"
      endpointURL: "https://s3.fptcloud.com"
      s3Credentials:
        accessKeyId:
          name: ceph-s3-credentials
          key: ACCESS_KEY_ID
        secretAccessKey:
          name: ceph-s3-credentials
          key: SECRET_ACCESS_KEY
      wal:
        compression: gzip
        maxParallel: 4
      data:
        compression: gzip
    retentionPolicy: "7d"
```

**Ceph S3 config notes:**
- Authentication: SigV4
- Addressing style: `path` (không dùng virtual-hosted)
- Endpoint: `https://s3.fptcloud.com` (FPT Smart Cloud)

### 4.3 Scheduled Backup CRD

```yaml
apiVersion: postgresql.cnpg.io/v1
kind: ScheduledBackup
metadata:
  name: cnpg-agentops-daily
  namespace: ho-agentops-infra
spec:
  schedule: "0 19 * * *"  # 02:00 UTC+7 = 19:00 UTC
  backupOwnerReference: self
  cluster:
    name: cnpg-agentops
  method: barmanObjectStore
  immediate: false
  suspend: false
```

### 4.4 On-demand Backup CRD

```yaml
apiVersion: postgresql.cnpg.io/v1
kind: Backup
metadata:
  name: cnpg-agentops-manual-20260520
  namespace: ho-agentops-infra
spec:
  method: barmanObjectStore
  cluster:
    name: cnpg-agentops
```

### 4.5 Verify Backup Status

```bash
# List backups
kubectl get backup -n ho-agentops-infra

# Check WAL archive lag
kubectl cnpg status cnpg-agentops -n ho-agentops-infra | grep -i "wal\|archive"

# Expected: Last archived WAL < 15 phút so với current time
```

---

## 5. Off-AZ Backup (Single-AZ Tradeoff)

### 5.1 Bối cảnh

Deployment hiện tại là **single-AZ** (Decision D5/D9). Nếu AZ gặp sự cố toàn diện (storage failure, network partition), cả primary lẫn replicas đều mất. Do đó backup **phải** tồn tại ngoài AZ.

### 5.2 Option A: Ceph Cross-Bucket Replication (Ưu tiên)

| Aspect | Detail |
|--------|--------|
| Cơ chế | Ceph S3 bucket replication rule từ `agentops-wal-archive-prod` (AZ1) → `agentops-wal-archive-dr` (AZ2) |
| RPO | Near-realtime (async replication, thường < 5 phút) |
| Dependency | FPT Smart Cloud team phải enable cross-AZ replication |
| Cost | Storage × 2 + egress cross-AZ |

**Cấu hình yêu cầu (request FPT Cloud team):**
```
Source bucket: agentops-wal-archive-prod (AZ: HCM-01)
Dest bucket:   agentops-wal-archive-dr (AZ: HCM-02)
Replication:   Async, all objects, include delete markers
```

**Ưu điểm:** RPO gần như bằng primary backup, tự động, không cần job bổ sung.
**Nhược điểm:** Phụ thuộc cloud provider feature availability.

### 5.3 Option B: Daily Snapshot Export (Fallback)

| Aspect | Detail |
|--------|--------|
| Cơ chế | CronJob hàng ngày copy latest base backup + WAL sang bucket ở AZ khác |
| RPO | 24h (worst case) |
| Dependency | Chỉ cần S3 API access tới AZ2 bucket |
| Cost | Egress 1 lần/ngày |

```yaml
apiVersion: batch/v1
kind: CronJob
metadata:
  name: backup-offaz-sync
  namespace: ho-agentops-infra
spec:
  schedule: "0 20 * * *"  # 03:00 UTC+7, sau daily backup
  jobTemplate:
    spec:
      template:
        spec:
          containers:
          - name: s3-sync
            image: amazon/aws-cli:2.15
            command:
            - /bin/sh
            - -c
            - |
              aws s3 sync \
                s3://agentops-wal-archive-prod/cnpg-agentops/ \
                s3://agentops-wal-archive-dr/cnpg-agentops/ \
                --endpoint-url https://s3-az2.fptcloud.com \
                --source-region hcm-01 \
                --region hcm-02
            envFrom:
            - secretRef:
                name: ceph-s3-credentials-dr
          restartPolicy: OnFailure
```

**Ưu điểm:** Không phụ thuộc provider feature, tự kiểm soát.
**Nhược điểm:** RPO 24h — không đạt RPO 15ph cho AZ-down scenario.

### 5.4 Khuyến nghị

1. **Triển khai Option A** (cross-bucket replication) làm primary off-AZ strategy.
2. **Giữ Option B** làm fallback nếu Option A chưa available.
3. Khi Option A active: RPO = 15ph cho cả pod-fail và AZ-down.
4. Khi chỉ có Option B: RPO = 15ph (pod-fail), 24h (AZ-down) — document rõ trong SLA.

---

## 6. Restore Drill — Quarterly Procedure

### 6.1 Mục tiêu

- Verify backup integrity.
- Đo RTO thực tế → so sánh với target (1h pod-fail, 2-4h AZ-down).
- Train team quy trình restore.
- Phát hiện issues trước khi cần restore thật.

### 6.2 Procedure A: Cold Restore từ Latest Base Backup

```bash
# 1. Tạo restore cluster từ latest backup
kubectl apply -f - <<EOF
apiVersion: postgresql.cnpg.io/v1
kind: Cluster
metadata:
  name: cnpg-agentops-restore-drill
  namespace: ho-agentops-infra
spec:
  instances: 1
  bootstrap:
    recovery:
      source: cnpg-agentops
  externalClusters:
  - name: cnpg-agentops
    barmanObjectStore:
      destinationPath: "s3://agentops-wal-archive-prod/cnpg-agentops/"
      endpointURL: "https://s3.fptcloud.com"
      s3Credentials:
        accessKeyId:
          name: ceph-s3-credentials
          key: ACCESS_KEY_ID
        secretAccessKey:
          name: ceph-s3-credentials
          key: SECRET_ACCESS_KEY
      wal:
        maxParallel: 4
  storage:
    size: 50Gi
    storageClass: csi-rbd-sc
EOF

# 2. Chờ cluster ready
kubectl wait cluster/cnpg-agentops-restore-drill \
  -n ho-agentops-infra \
  --for=condition=Ready \
  --timeout=3600s

# 3. Ghi nhận thời gian restore
echo "Restore started: $(date)"
# ... (ghi lại khi cluster Ready)
echo "Restore completed: $(date)"
```

### 6.3 Procedure B: PITR to Specific Timestamp

```yaml
apiVersion: postgresql.cnpg.io/v1
kind: Cluster
metadata:
  name: cnpg-agentops-pitr-drill
  namespace: ho-agentops-infra
spec:
  instances: 1
  bootstrap:
    recovery:
      source: cnpg-agentops
      recoveryTarget:
        targetTime: "2026-05-19T10:00:00+07:00"  # Target timestamp
  externalClusters:
  - name: cnpg-agentops
    barmanObjectStore:
      destinationPath: "s3://agentops-wal-archive-prod/cnpg-agentops/"
      endpointURL: "https://s3.fptcloud.com"
      s3Credentials:
        accessKeyId:
          name: ceph-s3-credentials
          key: ACCESS_KEY_ID
        secretAccessKey:
          name: ceph-s3-credentials
          key: SECRET_ACCESS_KEY
      wal:
        maxParallel: 4
  storage:
    size: 50Gi
    storageClass: csi-rbd-sc
```

### 6.4 Verification Steps

```bash
# 4. Connect vào restored cluster
kubectl cnpg psql cnpg-agentops-restore-drill -n ho-agentops-infra -- -c "
  SELECT 'runs' AS tbl, COUNT(*) FROM runs
  UNION ALL SELECT 'agents', COUNT(*) FROM agents
  UNION ALL SELECT 'audit_events', COUNT(*) FROM audit_events
  UNION ALL SELECT 'sessions', COUNT(*) FROM sessions;
"

# 5. So sánh row counts với production
kubectl cnpg psql cnpg-agentops -n ho-agentops-infra -- -c "
  SELECT 'runs' AS tbl, COUNT(*) FROM runs
  UNION ALL SELECT 'agents', COUNT(*) FROM agents
  UNION ALL SELECT 'audit_events', COUNT(*) FROM audit_events
  UNION ALL SELECT 'sessions', COUNT(*) FROM sessions;
"

# 6. Checksum sample data (verify integrity)
kubectl cnpg psql cnpg-agentops-restore-drill -n ho-agentops-infra -- -c "
  SELECT md5(string_agg(run_id::text, ',' ORDER BY run_id))
  FROM (SELECT run_id FROM runs ORDER BY run_id LIMIT 1000) t;
"

# 7. Cleanup drill cluster
kubectl delete cluster cnpg-agentops-restore-drill -n ho-agentops-infra
kubectl delete cluster cnpg-agentops-pitr-drill -n ho-agentops-infra 2>/dev/null
```

### 6.5 Drill Report Template

```markdown
## Restore Drill Report — Q[X] 2026

| Metric | Value |
|--------|-------|
| Date | YYYY-MM-DD |
| Backup used | [backup name] |
| Restore type | Cold / PITR |
| Target time (PITR) | [timestamp] |
| Restore duration | [minutes] |
| RTO target | 60 min (pod-fail) |
| RTO achieved | [minutes] |
| Row count match | ✅ / ❌ |
| Checksum match | ✅ / ❌ |
| Issues found | [none / description] |
| Action items | [none / list] |
```

---

## 7. Vacuum & Maintenance

### 7.1 Autovacuum Tuning

```sql
-- Cấu hình trong CNPG Cluster spec → postgresql.parameters
-- Hoặc ALTER TABLE cho bảng cụ thể

-- Global settings (trong Cluster CRD spec.postgresql.parameters):
--   autovacuum_vacuum_scale_factor: "0.05"      # vacuum khi 5% rows dead (default 20%)
--   autovacuum_analyze_scale_factor: "0.02"     # analyze khi 2% rows changed
--   autovacuum_max_workers: "4"
--   autovacuum_naptime: "30s"
--   maintenance_work_mem: "512MB"

-- Per-table cho high-write tables:
ALTER TABLE audit_events SET (
    autovacuum_vacuum_scale_factor = 0.01,
    autovacuum_analyze_scale_factor = 0.005
);

ALTER TABLE agent_invocations SET (
    autovacuum_vacuum_scale_factor = 0.02,
    autovacuum_analyze_scale_factor = 0.01
);

ALTER TABLE run_steps SET (
    autovacuum_vacuum_scale_factor = 0.02
);
```

### 7.2 REINDEX Schedule

```bash
# Weekly REINDEX CONCURRENTLY cho các index lớn
# Chạy vào Sunday 04:00 UTC+7 (low traffic)

kubectl cnpg psql cnpg-agentops -n ho-agentops-infra -- -c "
  REINDEX INDEX CONCURRENTLY idx_audit_run;
  REINDEX INDEX CONCURRENTLY idx_agent_invocations_run;
  REINDEX INDEX CONCURRENTLY idx_agent_invocations_correlation;
  REINDEX INDEX CONCURRENTLY idx_contributions_run;
"
```

**CronJob cho automated reindex:**

```yaml
apiVersion: batch/v1
kind: CronJob
metadata:
  name: pg-weekly-reindex
  namespace: ho-agentops-infra
spec:
  schedule: "0 21 * * 0"  # Sunday 04:00 UTC+7
  jobTemplate:
    spec:
      template:
        spec:
          containers:
          - name: reindex
            image: bitnami/postgresql:16
            command:
            - psql
            - $(AGENTOPS_DB_URL)
            - -c
            - "REINDEX INDEX CONCURRENTLY idx_audit_run; REINDEX INDEX CONCURRENTLY idx_agent_invocations_run;"
            envFrom:
            - secretRef:
                name: cnpg-agentops-app
          restartPolicy: OnFailure
```

### 7.3 Statistics Update

```sql
-- Monthly full ANALYZE (ngoài autovacuum)
ANALYZE VERBOSE;

-- Kiểm tra statistics freshness
SELECT schemaname, relname, last_vacuum, last_autovacuum, last_analyze, last_autoanalyze
FROM pg_stat_user_tables
ORDER BY last_autoanalyze ASC NULLS FIRST;
```

---

## 8. Connection Pooling

### 8.1 Architecture

```
┌─────────────┐     ┌──────────────────────┐     ┌─────────────┐
│  API Pods   │────▶│  PgBouncer (sidecar) │────▶│  PostgreSQL │
│  (N pods)   │     │  transaction mode    │     │  Primary    │
└─────────────┘     └──────────────────────┘     └─────────────┘
┌─────────────┐     ┌──────────────────────┐     ┌─────────────┐
│  Workers    │────▶│  PgBouncer (sidecar) │────▶│  PostgreSQL │
│  (Temporal) │     │  transaction mode    │     │  Primary    │
└─────────────┘     └──────────────────────┘     └─────────────┘
```

### 8.2 Pool Size Derivation

```
max_pool_size = vCPU_count × 4

Ví dụ:
- PostgreSQL pod: 4 vCPU → max_connections = 100 (Postgres default safe)
- PgBouncer pool_size = 4 × 4 = 16 per database/user pair
- default_pool_size = 200 (tổng across all clients)
```

### 8.3 CNPG Pooler Configuration

```yaml
apiVersion: postgresql.cnpg.io/v1
kind: Pooler
metadata:
  name: cnpg-agentops-pooler-rw
  namespace: ho-agentops-infra
spec:
  cluster:
    name: cnpg-agentops
  instances: 2
  type: rw
  pgbouncer:
    poolMode: transaction
    parameters:
      default_pool_size: "200"
      max_client_conn: "1000"
      reserve_pool_size: "20"
      reserve_pool_timeout: "3"
      server_idle_timeout: "600"
      server_lifetime: "3600"
      query_wait_timeout: "30"
      log_connections: "1"
      log_disconnections: "1"
```

### 8.4 Workload Tuning

| Workload | Pool allocation | Lý do |
|----------|----------------|-------|
| API pods (8 replicas) | 120 connections | High concurrency, short transactions |
| Temporal workers | 50 connections | Long-running workflows, moderate concurrency |
| Background jobs | 20 connections | Batch processing, low priority |
| Reserve | 10 connections | Burst handling |
| **Total** | **200** | |

### 8.5 Monitoring Queries

```sql
-- Active connections by application
SELECT application_name, state, COUNT(*)
FROM pg_stat_activity
GROUP BY application_name, state;

-- PgBouncer stats (connect vào pgbouncer admin)
-- SHOW POOLS;
-- SHOW STATS;
```

---

## 9. SQLite → Postgres Migration Runbook (D14 Phase 4A)

### 9.1 Bối cảnh

- Dev/test hiện dùng SQLite tại `.agentops/dev.db`.
- Production dùng Postgres qua `AGENTOPS_DB_URL`.
- Runbook này cho trường hợp migrate data từ SQLite (staging/pilot) sang Postgres production.

### 9.2 Pre-requisites

- [ ] Postgres cluster `cnpg-agentops` đã running.
- [ ] Database `agentops` đã tạo với schema (auto-applied by API startup).
- [ ] Có access vào SQLite file (copy từ pod hoặc PVC).
- [ ] Maintenance window scheduled (API downtime).

### 9.3 Step-by-Step

#### Step 1: Identify và Copy SQLite File

```bash
# Locate SQLite file
SQLITE_PATH=".agentops/dev.db"

# Nếu file trên pod:
kubectl cp <namespace>/<pod>:/app/.agentops/dev.db ./dev.db

# Verify file integrity
sqlite3 ./dev.db "PRAGMA integrity_check;"
# Expected: ok
```

#### Step 2: Export Schema + Data

```bash
# Full dump
sqlite3 ./dev.db .dump > sqlite_dump.sql

# Hoặc export từng table (recommended cho type translation):
for table in runs run_steps approvals audit_events artifacts sessions \
             agents capabilities agent_capabilities agent_invocations \
             policy_decisions idempotency_keys handoff_events evidence_refs contributions; do
  sqlite3 ./dev.db ".mode insert $table" ".output ${table}.sql" "SELECT * FROM $table;"
done
```

#### Step 3: Type Translation

```bash
# Script translate SQLite types → Postgres types
cat > translate_types.sh << 'SCRIPT'
#!/bin/bash
# Input: sqlite INSERT statements
# Output: Postgres-compatible INSERT statements

sed -i '' \
  -e "s/INSERT INTO/INSERT INTO/g" \
  -e "s/X'\\([0-9A-Fa-f]*\\)'/E'\\\\\\\\x\\1'/g" \
  "$1"

# Manual review needed for:
# - TEXT fields that should be UUID → validate format
# - TEXT fields that should be JSONB → ensure valid JSON
# - BLOB → BYTEA (hex encoding above)
# - INTEGER timestamps → TIMESTAMPTZ (if any)
SCRIPT
chmod +x translate_types.sh
```

**Type mapping reference:**

| SQLite Type | Postgres Type | Notes |
|-------------|---------------|-------|
| TEXT (UUID format) | TEXT | Giữ nguyên, Postgres dùng TEXT cho IDs |
| TEXT (JSON) | JSONB | Validate JSON trước import |
| TEXT (timestamp) | TIMESTAMPTZ | Format: ISO 8601 |
| BLOB | BYTEA | Hex encode: `E'\\x...'` |
| INTEGER | BIGINT / INTEGER | Giữ nguyên |
| REAL | DOUBLE PRECISION | Giữ nguyên |

#### Step 4: Import to Postgres Staging

```bash
# Connect string cho staging (hoặc dùng restored drill cluster)
PG_STAGING="postgres://app_agentops:xxx@cnpg-agentops-rw.ho-agentops-infra.svc:5432/agentops_staging"

# Import từng table
for table in runs run_steps approvals audit_events artifacts sessions \
             agents capabilities agent_capabilities agent_invocations \
             policy_decisions idempotency_keys handoff_events evidence_refs contributions; do
  echo "Importing $table..."
  psql "$PG_STAGING" -f "${table}.sql"
done

# Reset sequences (BIGSERIAL columns)
psql "$PG_STAGING" -c "
  SELECT setval(pg_get_serial_sequence('run_steps', 'id'), COALESCE(MAX(id), 1)) FROM run_steps;
  SELECT setval(pg_get_serial_sequence('audit_events', 'id'), COALESCE(MAX(id), 1)) FROM audit_events;
  SELECT setval(pg_get_serial_sequence('artifacts', 'id'), COALESCE(MAX(id), 1)) FROM artifacts;
  SELECT setval(pg_get_serial_sequence('policy_decisions', 'id'), COALESCE(MAX(id), 1)) FROM policy_decisions;
  SELECT setval(pg_get_serial_sequence('handoff_events', 'id'), COALESCE(MAX(id), 1)) FROM handoff_events;
  SELECT setval(pg_get_serial_sequence('evidence_refs', 'id'), COALESCE(MAX(id), 1)) FROM evidence_refs;
  SELECT setval(pg_get_serial_sequence('contributions', 'id'), COALESCE(MAX(id), 1)) FROM contributions;
"
```

#### Step 5: Verify Row Counts

```bash
# So sánh row counts
echo "=== SQLite ==="
for table in runs run_steps approvals audit_events artifacts sessions agents; do
  echo "$table: $(sqlite3 ./dev.db "SELECT COUNT(*) FROM $table;")"
done

echo "=== Postgres ==="
psql "$PG_STAGING" -c "
  SELECT 'runs', COUNT(*) FROM runs
  UNION ALL SELECT 'run_steps', COUNT(*) FROM run_steps
  UNION ALL SELECT 'approvals', COUNT(*) FROM approvals
  UNION ALL SELECT 'audit_events', COUNT(*) FROM audit_events
  UNION ALL SELECT 'artifacts', COUNT(*) FROM artifacts
  UNION ALL SELECT 'sessions', COUNT(*) FROM sessions
  UNION ALL SELECT 'agents', COUNT(*) FROM agents;
"
```

#### Step 6: Cutover

```bash
# 1. Stop API pods
kubectl scale deployment agentops-api -n ho-agentops --replicas=0

# 2. Final SQLite dump (capture any last writes)
kubectl cp <namespace>/<pod>:/app/.agentops/dev.db ./dev_final.db
# Re-run import steps 2-5 with dev_final.db

# 3. Update environment variable
kubectl set env deployment/agentops-api -n ho-agentops \
  AGENTOPS_DB_URL="postgres://app_agentops:xxx@cnpg-agentops-rw.ho-agentops-infra.svc:5432/agentops"

# 4. Restart API
kubectl scale deployment agentops-api -n ho-agentops --replicas=8

# 5. Verify API healthy
kubectl rollout status deployment/agentops-api -n ho-agentops --timeout=300s
curl -s https://agentops.internal/health | jq .
```

#### Step 7: Rollback Path

```bash
# Nếu cần rollback về SQLite:
# 1. SQLite file vẫn tồn tại (read-only) trên PVC
# 2. Revert env var:
kubectl set env deployment/agentops-api -n ho-agentops \
  AGENTOPS_DB_URL="sqlite:///app/.agentops/dev.db"

# 3. Restart
kubectl rollout restart deployment/agentops-api -n ho-agentops

# Lưu ý: Data written to Postgres sau cutover sẽ KHÔNG có trong SQLite.
# Chỉ rollback trong < 1h sau cutover để minimize data loss.
```

---

## 10. Audit Retention

### 10.1 Yêu cầu Compliance

| Parameter | Value |
|-----------|-------|
| Table | `audit_events` |
| Retention | 7 năm (compliance requirement) |
| Hot storage | 1 năm (Postgres, queryable) |
| Cold storage | 6 năm (Ceph S3 archive) |
| Partitioning | Monthly (`audit_events_YYYYMM`) |

### 10.2 Table Partitioning

```sql
-- Convert audit_events sang partitioned table (one-time migration)
-- Chạy trong maintenance window

-- 1. Rename existing table
ALTER TABLE audit_events RENAME TO audit_events_legacy;

-- 2. Create partitioned table
CREATE TABLE audit_events (
    id BIGSERIAL,
    run_id TEXT,
    actor TEXT,
    event_type TEXT NOT NULL,
    payload_json JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (id, created_at)
) PARTITION BY RANGE (created_at);

-- 3. Create partitions (script generate monthly)
CREATE TABLE audit_events_202605 PARTITION OF audit_events
    FOR VALUES FROM ('2026-05-01') TO ('2026-06-01');
CREATE TABLE audit_events_202606 PARTITION OF audit_events
    FOR VALUES FROM ('2026-06-01') TO ('2026-07-01');
-- ... generate 12 months ahead

-- 4. Migrate data from legacy
INSERT INTO audit_events SELECT * FROM audit_events_legacy;

-- 5. Recreate indexes
CREATE INDEX idx_audit_run_part ON audit_events(run_id);
CREATE INDEX idx_audit_created ON audit_events(created_at);

-- 6. Drop legacy after verification
-- DROP TABLE audit_events_legacy;  -- sau khi confirm data OK
```

### 10.3 Partition Management CronJob

```bash
# Monthly: tạo partition cho tháng tiếp theo + archive partition cũ > 1 year
# Chạy ngày 25 hàng tháng

# Create next month partition
NEXT_MONTH=$(date -d "+1 month" +%Y%m)
NEXT_START=$(date -d "+1 month" +%Y-%m-01)
NEXT_END=$(date -d "+2 months" +%Y-%m-01)

psql "$AGENTOPS_DB_URL" -c "
  CREATE TABLE IF NOT EXISTS audit_events_${NEXT_MONTH}
  PARTITION OF audit_events
  FOR VALUES FROM ('${NEXT_START}') TO ('${NEXT_END}');
"
```

### 10.4 Cold Storage Archive

```bash
# Archive partitions > 1 year sang Ceph S3
ARCHIVE_MONTH=$(date -d "-13 months" +%Y%m)
ARCHIVE_TABLE="audit_events_${ARCHIVE_MONTH}"

# 1. Export to CSV
psql "$AGENTOPS_DB_URL" -c "
  COPY ${ARCHIVE_TABLE} TO STDOUT WITH (FORMAT csv, HEADER true)
" | gzip > "${ARCHIVE_TABLE}.csv.gz"

# 2. Upload to Ceph S3
aws s3 cp "${ARCHIVE_TABLE}.csv.gz" \
  "s3://agentops-audit-archive-prod/${ARCHIVE_TABLE}.csv.gz" \
  --endpoint-url https://s3.fptcloud.com

# 3. Verify upload
aws s3 ls "s3://agentops-audit-archive-prod/${ARCHIVE_TABLE}.csv.gz" \
  --endpoint-url https://s3.fptcloud.com

# 4. Detach partition (keeps data accessible via S3, frees Postgres storage)
ALTER TABLE audit_events DETACH PARTITION ${ARCHIVE_TABLE};
DROP TABLE ${ARCHIVE_TABLE};
```

---

## 11. Pre-deploy Backup Gate (G9)

### 11.1 Mục đích

Trước mỗi deployment có schema change hoặc data migration, **bắt buộc** tạo backup mới và confirm status `completed`.

### 11.2 Commands

```bash
# 1. Trigger on-demand backup
kubectl cnpg backup cnpg-agentops -n ho-agentops-infra \
  --backup-name "pre-$(date +%Y%m%d-%H%M)"

# 2. Wait for completion (timeout 10 phút)
BACKUP_NAME="pre-$(date +%Y%m%d-%H%M)"
echo "Waiting for backup ${BACKUP_NAME}..."
kubectl wait backup/${BACKUP_NAME} \
  -n ho-agentops-infra \
  --for=jsonpath='{.status.phase}'=completed \
  --timeout=600s

# 3. Verify
kubectl get backup -n ho-agentops-infra | tail -5
```

### 11.3 Gate Criteria

| Check | Pass condition |
|-------|---------------|
| Backup status | `completed` |
| Backup age | < 15 phút |
| WAL archive lag | < 15 phút |

### 11.4 Handoff

Ghi vào deployment handoff document:

```markdown
## Pre-deploy Backup Gate (G9)
- Backup name: pre-YYYYMMDD-HHMM
- Status: completed
- Timestamp: [ISO 8601]
- Verified by: [operator name]
```

**Nếu backup FAIL:** STOP deployment. Investigate backup failure trước khi proceed.

---

## 12. Verification Checklist

### 12.1 Daily Checks (automated monitoring)

| Check | Command | Expected |
|-------|---------|----------|
| Cluster healthy | `kubectl cnpg status cnpg-agentops -n ho-agentops-infra` | All instances `Running` |
| Replica lag | `SELECT pg_wal_lsn_diff(pg_current_wal_lsn(), replay_lsn) FROM pg_stat_replication;` | < 1MB |
| WAL archive lag | `kubectl cnpg status ... \| grep archive` | Last archive < 15 phút |
| Connection count | `SELECT count(*) FROM pg_stat_activity;` | < 80% max_connections |
| Dead tuples | `SELECT relname, n_dead_tup FROM pg_stat_user_tables WHERE n_dead_tup > 10000;` | Autovacuum handling |

### 12.2 Weekly Checks

| Check | Action |
|-------|--------|
| Backup list | `kubectl get backup -n ho-agentops-infra` — verify 7 daily backups exist |
| Disk usage | `SELECT pg_size_pretty(pg_database_size('agentops'));` |
| Index bloat | Check `pg_stat_user_indexes` for unused indexes |
| Slow queries | Review `pg_stat_statements` top 10 by mean_exec_time |

### 12.3 Quarterly Checks

| Check | Action |
|-------|--------|
| Restore drill | Execute §6 procedure, file report |
| RTO validation | Compare drill time vs target (1h/2-4h) |
| Capacity planning | Project storage growth, plan resize if > 70% |
| Off-AZ backup verify | Restore from AZ2 bucket, verify data integrity |

---

## 13. Cross-references

| Document | Liên quan |
|----------|-----------|
| [stateful-infra-bootstrap.md](./stateful-infra-bootstrap.md) | CNPG cluster provisioning, initial setup |
| [disaster-recovery.md](./disaster-recovery.md) | DR procedures, failover, RTO/RPO targets |
| [env-and-secrets-matrix.md](./env-and-secrets-matrix.md) | `AGENTOPS_DB_URL`, `ceph-s3-credentials` secret |
| [secrets-architecture.md](./secrets-architecture.md) | Database credentials rotation, Vault integration |
| [production-deployment-runbook.md](./production-deployment-runbook.md) | Pre-deploy gate G9 trong deployment flow |
| [healthcheck-and-smoke-tests.md](./healthcheck-and-smoke-tests.md) | Database connectivity health checks |

---

*Document generated: 2026-05-20. Review cycle: quarterly hoặc khi có schema/infra change.*

---

## 14. Ad-hoc Data Backfills

One-time SQL fixes for known data bugs. Each entry records what it fixes, why it is safe, and how to verify.

---

### 14.1 Fix stale "activated" AI team sessions (2026-06-08)

**Problem:** AI team sessions whose linked workflow was deleted still show status `activated` in the Teams list. This happened because the `activated_by_session` column was added after those workflows were created, so the push-on-delete path had no session ID to update.

**Schema change that ships with this fix:** `workflows.activated_by_session TEXT` — added automatically on API startup (advisory-locked idempotent DDL, runs every boot, safe to re-run).

**Safety:** The UPDATE only targets sessions where the linked workflow is confirmed `archived`. Read-only verification query is included. Idempotent — re-running is harmless.

**Is this required?** No. The API self-heals each session automatically the first time its detail page is opened (GET `/v1/teams/{id}` writes `status=deactivated` back when it detects the stale state). The SQL is only needed if you want to bulk-fix all sessions immediately without waiting for users to navigate to each one.

**Run if desired (exec into the API pod or use psql directly):**

```sql
-- Preview: how many sessions will be fixed?
SELECT COUNT(*)
FROM team_sessions
WHERE (data->>'status') = 'activated'
  AND (data->'activation'->>'workflow_id') IS NOT NULL
  AND EXISTS (
      SELECT 1 FROM workflows
      WHERE id = (data->'activation'->>'workflow_id')
        AND status = 'archived'
  );

-- Apply fix:
UPDATE team_sessions
SET data        = data || '{"status": "deactivated", "activation": null}'::jsonb,
    updated_at  = NOW()
WHERE (data->>'status') = 'activated'
  AND (data->'activation'->>'workflow_id') IS NOT NULL
  AND EXISTS (
      SELECT 1 FROM workflows
      WHERE id = (data->'activation'->>'workflow_id')
        AND status = 'archived'
  );

-- Verify: should return 0 after fix
SELECT COUNT(*)
FROM team_sessions
WHERE (data->>'status') = 'activated'
  AND (data->'activation'->>'workflow_id') IS NOT NULL
  AND EXISTS (
      SELECT 1 FROM workflows
      WHERE id = (data->'activation'->>'workflow_id')
        AND status = 'archived'
  );
```

**Via kubectl (no direct DB access needed):**

```bash
kubectl exec -n ho-agentops deployment/agentops-api -- \
  python -c "
import os, psycopg
conn = psycopg.connect(os.environ['AGENTOPS_DB_URL'])
cur = conn.cursor()
cur.execute(\"\"\"
  UPDATE team_sessions
  SET data = data || '{\"status\": \"deactivated\", \"activation\": null}'::jsonb,
      updated_at = NOW()
  WHERE (data->>'status') = 'activated'
    AND (data->'activation'->>'workflow_id') IS NOT NULL
    AND EXISTS (
        SELECT 1 FROM workflows
        WHERE id = (data->'activation'->>'workflow_id')
          AND status = 'archived'
    )
\"\"\")
print('Fixed rows:', cur.rowcount)
conn.commit()
conn.close()
"
```

**Post-fix:** No restart needed. Sessions read the corrected value immediately on next GET.
