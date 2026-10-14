# Production Deployment Runbook — HO AgentOps

> **Owner:** DevOps Lead + Technical Architect
> **Audience:** DevOps engineers thực hiện deploy production, SRE on-call rollback, Security/Audit reviewers
> **Pre-requisites:** Đã đọc [Deployment hub](./README.md), có production Kubernetes context, Helm 3, kubectl, cosign
> **Version:** 2.1 (+ amendment 2026-10-13: §1/§2.2/§2.4 API replicas — SSE is Redis-backed, HPA owns the count)
> **Last reviewed:** 2026-10-13
> **Next review:** 2026-08-20
> **Companion docs:** [`env-and-secrets-matrix.md`](./env-and-secrets-matrix.md), [`production-readiness-checklist.md`](./production-readiness-checklist.md), [`healthcheck-and-smoke-tests.md`](./healthcheck-and-smoke-tests.md), [`secrets-architecture.md`](./secrets-architecture.md) *(new in P3)*, [`ingress-and-tls.md`](./ingress-and-tls.md) *(P3)*, [`network-and-egress.md`](./network-and-egress.md) *(P3)*, [`database-operations.md`](./database-operations.md) *(P4)*, [`disaster-recovery.md`](./disaster-recovery.md) *(P4)*, [`stateful-infra-bootstrap.md`](./stateful-infra-bootstrap.md) *(P4)*, [`../devops/observability-standard.md`](./observability-standard.md), [`../devops/observability-stack.md`](./observability-stack.md) *(P5)*, [`../devops/image-build-and-promotion.md`](./image-build-and-promotion.md) *(P5)*

---

> ## ⚠️ v2.1 RECONCILIATION NOTICE (2026-06-07)
>
> An architecture board found v2.0 (reviewed 2026-05-20) described a **fictional
> topology**. v2.1 reconciles every claim against the actual Helm charts, code,
> and the live cluster (`ho-agentops` / `ho-agentops-infra`). What changed, and
> where reality is **worse** than v2.0 claimed:
>
> | v2.0 claimed | Reality (verified) | Where |
> |---|---|---|
> | PostgreSQL **CNPG cluster** (`cnpg-agentops`, primary + 2 replicas, Barman, WAL→Ceph S3, RPO 15m) | **Single standalone Bitnami `postgresql` StatefulSet** (`postgres-postgresql-0`, 1 pod, custom pgvector image). **No CNPG, no operator, no WAL archiving, no replicas.** | §1, §2.3 |
> | API runs **2 replicas** (`API_REPLICAS=2`) | API **MUST stay at 1 replica** — the SSE bus is in-process; >1 replica = silent event loss. Per-env overlays (2/2/3/3/3) are **WRONG**. *(History: true on 2026-06-07. **SUPERSEDED 2026-10-13** — SSE is now Redis-backed and the HPA owns the count; see §2.4.)* | §1, §2.2, §2.4 |
> | Browser worker is **in-process, no HTTP** (`AGENTOPS_BROWSER_WORKER_URL` "DEAD CONFIG") | Browser worker is a **separate Deployment** (`agentops-worker-browser`) making **HTTP callbacks** to the API. Its callback token + API-base are **not wired** → finance live-fetch breaks. | §1, §2.7 |
> | DB migration "auto-apply, no version control, migrate to Alembic" | Migrations **run on every api+worker boot, serialized by a Postgres advisory lock `0x41474F50`**, idempotent, orphan-guarded. No Alembic; this is the intended mechanism. | §2.5 |
> | RPO 15m, RTO 2–4h via WAL archive | **No WAL archive exists.** DR = PVC snapshot / scheduled `pg_dump` only — OR deploy CNPG as a hard go-live gate. Single-PG SPOF needs explicit sign-off. | §2.3, §6.2 |
> | Temporal "optional / shared CNPG db" | Temporal is a **hard prereq**; if `AGENTOPS_TEMPORAL_HOST` is unset/unreachable the API **silently falls back to a non-durable in-process executor** (governance gates differ). | §2.6 |
> | RBAC `operator/approver/auditor` (3 roles) | **17 roles / 28 permissions** DB-SoT matrix, fail-safe DENY, admin-floor. Keycloak realm must be provisioned **before** first API boot. | §2.8 |

---

## §1 Phạm vi hệ thống

| Component | Type | Namespace | Health endpoint | Ghi chú |
|---|---|---|---|---|
| **API** (`agentops-api`) | Deployment | `ho-agentops` | `GET /health` (port 8000), `GET /healthz` (port 8000) | FastAPI. **Scales horizontally** — SSE is Redis-backed and the HPA owns the replica count (base chart min 2 / max 10) under the §2.4 conditions. Migrations apply on boot under advisory lock (§2.5). |
| **UI** (`agentops-ui`) | Deployment | `ho-agentops` | HTTP 200 tại `/` | Vite SPA, serve qua nginx container. Stateless — scaling OK. |
| **Worker** (`agentops-worker`) | Deployment | `ho-agentops` | `GET /health` (port 9101, aiohttp) | Temporal worker, task queue `agentops-default`. Also runs migrations on boot (same advisory lock). |
| **Browser worker** (`agentops-worker-browser`) | **Separate Deployment** | `ho-agentops` | Log-based (`browser_mode=real` trong stdout) | `python -m services.runtime.browser_worker`. Playwright headless. **Makes HTTP callbacks to the API** (`/api/internal/agent-invocations/{id}/progress` + `/finish`). **No probes / securityContext / PDB → SPOF.** |
| **PostgreSQL** (Bitnami `postgresql`) | **StatefulSet — standalone, 1 pod** | `ho-agentops-infra` | `pg_isready` / Bitnami `/metrics` | `postgres-postgresql-0`. Custom image `agentops/postgresql-pgvector:16.4-pgvector0.8.2` (PG 16.4 + pgvector 0.8.2). **No CNPG, no operator, no replicas, no WAL archiving.** Single-AZ. **SPOF — see §2.3.** |
| **Temporal** | Deployment (PG-backed) | `ho-agentops-infra` | `temporal operator cluster health` | **Hard prereq** (§2.6). Uses the same standalone Postgres, database `temporal`. |
| **Keycloak** | Deployment | `ho-agentops-infra` | `/health/ready` | Realm `ho-agentops`. **Must be provisioned (`provision-keycloak.sh`) before first API boot** — §2.8. |
| **Ceph S3 / MinIO** (object store) | External service / Deployment | `ho-agentops-infra` | `aws s3 ls` với endpoint | S3-compat, sigv4, `addressing_style=path`. Local/on-prem = MinIO; FPT Smart Cloud = Ceph RGW. |
| **Redis** | Deployment | `ho-agentops-infra` | `redis-cli ping` | Serving-tier SoT cache (fail-safe: degrades to direct Postgres read if down). |
| **OTel Collector → Tempo/Loki/Mimir** | DaemonSet + Deployments | `ho-agentops-infra` | Collector `/healthz` | Chi tiết: [`observability-stack.md`](./observability-stack.md) *(P5)*. |
| **Cloudflare** | Edge CDN/WAF | n/a | CF dashboard | Flexible mode (CF↔origin = HTTP). IP allowlist mandatory. |

> **⚠️ Browser worker (CORRECTED v2.1)**: It is **NOT in-process** and **NOT dead config**. It is a separate Deployment (`agentops-worker-browser`) running `python -m services.runtime.browser_worker`, which polls/processes browser jobs and **calls back to the API over HTTP** (`{API_BASE}/api/internal/agent-invocations/{id}/progress` and `/finish`). Those callbacks need (a) the API base URL and (b) a shared `BROWSER_WORKER_INTERNAL_TOKEN` — **neither is wired in the chart today** (Gaps #9/#10). Without them, callbacks 401 / hit `localhost:8000` and invocations stick in `running` → **finance MVP live-fetch breaks**. These are **go-live blockers**. The deployment has **no liveness/readiness probe, no securityContext, no PDB** → it is a single point of failure (Gap #4). Verify operation via log line `browser_mode=real`.

---

## §2 Assumptions & Production Placeholders

### 2.1 Assumptions

- Cluster single-AZ (D9). AZ-down RTO thực tế 2–4h.
- **Postgres = single standalone Bitnami `postgresql` StatefulSet, 1 pod (no CNPG).** This is a SPOF with no streaming replica and no WAL archive — see §2.3. Either accept the documented PVC-snapshot/`pg_dump` DR posture with explicit sign-off, OR make CNPG-deployment a hard go-live gate.
- Cloudflare Flexible (D10): origin chỉ nhận HTTP port 80. TLS terminate tại CF edge.
- Secrets inject qua External Secrets Operator (ESO) + HashiCorp Vault `kv/agentops/*` (D2).
- Image registry placeholder: `registry.example.fpt.com.vn/agentops/*` (D8) — DevOps thay bằng path thật. The pgvector Postgres image (§2.3) must be built + pushed to that registry first.
- **DB migrations run on every api + worker boot**, serialized by a Postgres advisory lock, idempotent (§2.5). This is the intended mechanism — there is **no Alembic** and none is planned; the v2.0 "migrate to Alembic" item is **withdrawn**.
- Temporal is a hard prereq (§2.6); Keycloak realm must be provisioned before first API boot (§2.8).
- `deploy-prod.sh` hiện tại dùng tmpfile cho secret values → **TECH DEBT** phải migrate sang ESO-only injection.
- `scripts/deploy-fast.sh` defaults to `kubectl rollout restart` and only **re-renders charts when `--helm` is passed** — see §2.9. A probe/env/replica change in `values.yaml` will NOT ship without `--helm`.

### 2.2 Environment variables (export trước khi chạy scripts)

```bash
# --- Cluster & namespace ---
export KUBE_CONTEXT="prod-fpt-smartcloud"
export APP_NAMESPACE="ho-agentops"
export INFRA_NAMESPACE="ho-agentops-infra"

# --- Host & ingress ---
export PROD_HOST="agentops.fpt.com.vn"          # FQDN production
export INGRESS_CLASS="nginx"

# --- Images (immutable tag hoặc digest, KHÔNG dùng :dev/:latest/:main) ---
export API_IMAGE="registry.example.fpt.com.vn/agentops/api@sha256:<DIGEST>"
export UI_IMAGE="registry.example.fpt.com.vn/agentops/ui@sha256:<DIGEST>"
export WORKER_IMAGE="registry.example.fpt.com.vn/agentops/worker@sha256:<DIGEST>"
export BROWSER_WORKER_IMAGE="registry.example.fpt.com.vn/agentops/browser-worker@sha256:<DIGEST>"

# --- Replicas ---
# ┌──────────────────────────────────────────────────────────────────────────┐
# │ UPDATED 2026-10-13 — the old "API_REPLICAS MUST BE 1" pin is LIFTED.      │
# │ SSE is Redis-backed (services/api/sse_bus.py + sse_bus_redis.py mirror    │
# │ every event onto sse:v1:<tenant>:<stream_id>), so an event published on   │
# │ pod A reaches a subscriber on pod B. The Deployment guards `replicas`     │
# │ under {{- if not .Values.hpa.enabled }}, so with hpa.enabled=true the     │
# │ HPA owns the count (base chart: min 2, max 10) and API_REPLICAS applies   │
# │ ONLY when the HPA is off.                                                 │
# │                                                                           │
# │ >1 replica requires ALL of: AGENTOPS_SSE_BUS_MODE=redis (fail-loud; the   │
# │ 'auto' default silently degrades to the in-process bus) + Redis HA live   │
# │ + TD-0320 deployed + TD-0315 committed. Any one missing ⇒ hpa.enabled=    │
# │ false + replicaCount=1. See §2.4 and kb-selfhost-deploy-runbook STEP 5.4. │
# │ NOTE: the per-env overlays still pin replicaCount=1 with HPA off (§2.4    │
# │ open gap) — they override this export.                                    │
# └──────────────────────────────────────────────────────────────────────────┘
export API_REPLICAS="2"        # only effective when hpa.enabled=false — see §2.4
export UI_REPLICAS="2"         # UI is stateless — safe to scale
export WORKER_REPLICAS="2"     # Temporal workers are stateless pollers — safe
export BROWSER_WORKER_REPLICAS="1"
export BROWSER_WORKER_MODE="real"

# --- Middleware endpoints (non-secret) ---
# DB = single standalone Bitnami postgresql StatefulSet (NO CNPG). The service is
# postgres-postgresql.<infra-ns> (NOT cnpg-rw). There is only one R/W endpoint —
# there is no read-replica/-ro service.
export AGENTOPS_DB_URL="postgresql://agentops:***@postgres-postgresql.ho-agentops-infra.svc.cluster.local:5432/agentops"
# Temporal is a HARD PREREQ — if unset/unreachable the API silently falls back to
# the NON-DURABLE in-process executor (§2.6). MUST be set in prod.
export AGENTOPS_TEMPORAL_HOST="temporal-frontend.ho-agentops-infra.svc.cluster.local:7233"
export AGENTOPS_TEMPORAL_NAMESPACE="default"
# --- Connection pool (code-default; NOT wired into any chart yet — Gap #11) ---
# (api_pods + worker_pods) × AGENTOPS_DB_POOL_MAX_SIZE MUST stay < Postgres
# max_connections (live value = 100). See §2.5.
export AGENTOPS_DB_POOL_ENABLED="true"
export AGENTOPS_DB_POOL_MAX_SIZE="10"
export AGENTOPS_DB_POOL_TIMEOUT_S="10.0"
# --- Browser-worker callback wiring (Gaps #9/#10 — go-live blockers) ---
export AGENTOPS_API_INTERNAL_URL="http://agentops-api.ho-agentops.svc.cluster.local:8000"
export BROWSER_WORKER_INTERNAL_TOKEN="<FROM_VAULT>"
export AGENTOPS_KEYCLOAK_ISSUER="https://sso.example.fpt.com.vn/realms/ho-agentops"
export AGENTOPS_KEYCLOAK_JWKS_URL="https://sso.example.fpt.com.vn/realms/ho-agentops/protocol/openid-connect/certs"
export AGENTOPS_S3_ENDPOINT="https://s3.fpt-smartcloud.example/"
export AGENTOPS_S3_EXTERNAL_URL="https://s3.agentops.fpt.com.vn"
export AGENTOPS_S3_BUCKET="agentops-artifacts-prod"

# --- Secrets (inject qua ESO, KHÔNG hard-code ở đây trong production thật) ---
export AGENTOPS_S3_ACCESS_KEY="<FROM_VAULT>"
export AGENTOPS_S3_SECRET_KEY="<FROM_VAULT>"
export AGENTOPS_VAULT_KEY="<FROM_VAULT>"

# --- Deploy control ---
export AGENTOPS_DEV_AUTH="0"
export HELM_TIMEOUT="10m"
export ROLLOUT_TIMEOUT="5m"
export STRICT="1"
export DRY_RUN="0"

# --- Smoke (G7) ---
export SMOKE_USERNAME="finance.operator.prod"
export SMOKE_PASSWORD="<FROM_VAULT>"
export SMOKE_WORKFLOW_ID="finance.tax_reconciliation.v1"
export SMOKE_UPLOAD_FILE="/secure/samples/tax-smoke.xlsx"
export RUN_BUSINESS_SMOKE="1"
```

> Chi tiết từng biến: [`env-and-secrets-matrix.md`](./env-and-secrets-matrix.md).

### 2.3 Database topology (CORRECTED — single standalone Postgres + pgvector)

**Reality (verified on the live cluster):**

```bash
kubectl get sts postgres-postgresql -n ho-agentops-infra
# NAME                  READY   AGE
# postgres-postgresql   1/1     23d        ← single pod, standalone

kubectl get cluster -A
# error: the server doesn't have a resource type "cluster"   ← NO CNPG operator

kubectl get sts postgres-postgresql -n ho-agentops-infra \
  -o jsonpath='{.spec.template.spec.containers[0].image}'
# docker.io/agentops/postgresql-pgvector:16.4-pgvector0.8.2  ← custom pgvector image
```

- **Chart:** Bitnami `postgresql` (NOT CloudNativePG). Per-env overlays in `infra/helm/postgres/` (`pgvector.base.values.yaml` + `values-<env>.yaml`). Hyperscaler envs (aws/gcp) use **managed RDS / CloudSQL — Track B**, not this chart.
- **Image:** `agentops/postgresql-pgvector:16.4-pgvector0.8.2` — Bitnami PG 16.4 base + pgvector v0.8.2 compiled in (`infra/postgres/pgvector.Dockerfile`). **Prod must pin by `@sha256` digest.**
- **Topology:** standalone, 1 pod, single R/W service `postgres-postgresql`. **No replicas, no `-ro` service, no PgBouncer sidecar, no Barman, no WAL archive.**

> **🔴 SPOF — accepted risk requiring sign-off (DBA + Product + Architect).** A single Postgres pod means: pod/node loss → full outage until reschedule + PVC reattach; no point-in-time recovery (no WAL archive); RPO is bounded by the **last PVC snapshot or scheduled `pg_dump`**, NOT 15 minutes. v2.0's "RPO 15m / WAL→Ceph S3 / RTO 2–4h via replica failover" claims are **fictional**. Two acceptable go-live paths:
> 1. **Accept standalone** with documented DR = volume-snapshot + scheduled `pg_dump` to object store; state RPO honestly (= snapshot/dump interval) and get explicit risk sign-off; OR
> 2. **Make CNPG (or Bitnami `architecture: replication`) deployment a HARD go-live gate** before serving production traffic.
> Either way, the DR/RPO numbers in the checklist (§6) and [`disaster-recovery.md`](./disaster-recovery.md) must be corrected to match what is actually deployed.

**pgvector image prereq (do BEFORE first DB deploy):**

```bash
# Track A (self-hosted Bitnami): build + push, pin by digest in prod
docker build -f infra/postgres/pgvector.Dockerfile \
  -t <registry>/agentops/postgresql-pgvector:16.4-pgvector0.8.2 infra/postgres
docker push <registry>/agentops/postgresql-pgvector:16.4-pgvector0.8.2
# Then set image.registry in the env overlay and pin @sha256 for prod.

# Track B (managed RDS/CloudSQL): run once as a privileged role
psql "$RDS_ADMIN_URL" -f infra/helm/postgres/enable-pgvector.sql

# VERIFY (both tracks) — knowledge-layer KB tables need pgvector >= 0.5.0 (HNSW):
psql "$AGENTOPS_DB_URL" -tAc "SELECT extversion FROM pg_extension WHERE extname='vector'"
# Expected: 0.8.2 (self-hosted) or the provider's >=0.5.0 version (managed)
```

> If the extension is absent the KB/semantic-memory migration **skips and logs** (it does not crash boot) — KB features stay dark until the extension is enabled and the pod restarts.

### 2.4 API replicas — SSE is Redis-backed, HPA owns the count

> **📌 UPDATED 2026-10-13 — the "API MUST stay at 1 replica" constraint is LIFTED.**
> The text below replaces the v2.1 hard constraint. The v2.1 reconciliation notice
> above is kept as **history** (it was accurate on 2026-06-07); this section is the
> current state, verified against the charts and the code on 2026-10-13.

**Why it lifted.** The SSE fan-out bus is no longer in-process only: `services/api/sse_bus.py` mirrors every event onto a per-stream Redis pub/sub channel (`sse:v1:<tenant>:<stream_id>`) via `services/api/sse_bus_redis.py`, so an event published on replica A reaches a subscriber on replica B. Mode is selected by **`AGENTOPS_SSE_BUS_MODE`** (`auto` | `redis` | `memory`), read in `services/api/kb_serving_settings.py`. The ADR-0005 single-replica invariant is explicitly retired in `infra/helm/agentops-api/values.yaml`.

**Who owns the replica count now — the HPA, not `replicaCount`.** `infra/helm/agentops-api/templates/deployment.yaml` guards the field:

```yaml
spec:
  {{- if not .Values.hpa.enabled }}
  replicas: {{ .Values.replicaCount }}
  {{- end }}
```

So with `hpa.enabled: true` the Deployment ships **no** `replicas` field and the HPA is authoritative. Base chart (verified): `hpa.enabled: true`, `minReplicas: 2`, `maxReplicas: 10`, CPU 70% / memory 80%, plus an **opt-in** Pods metric (`agentops_llm_inflight_calls`, `customMetric.enabled: false` until prometheus-adapter is wired). `replicaCount: 2` only takes effect when the HPA is off.

> **⚠️ Multi-replica is safe ONLY under all of these.** Authoritative list: [`kb-selfhost-deploy-runbook.md`](./kb-selfhost-deploy-runbook.md) **STEP 5.4** (Phase 5) + its troubleshooting rows.
> 1. **`AGENTOPS_SSE_BUS_MODE=redis`** — fails loud at startup when Redis is unreachable. `auto` **silently degrades** to the in-process bus (metric `agentops_sse_bus_fallback_total`), and in that state >1 replica loses events again, so `auto` requires 1 replica.
> 2. **Redis HA live** (Sentinel: `AGENTOPS_REDIS_SENTINELS` / `_SENTINEL_MASTER`, or a HA endpoint) + `REDIS_URL` / `AGENTOPS_REDIS_PUBSUB_URL` set on api **and** worker.
> 3. **TD-0320** (admission slot leak) deployed and **TD-0315** committed.
>
> Any one missing ⇒ pin back: `hpa.enabled=false` + `replicaCount=1`. Sticky sessions are **not** a substitute — SSE fan-out is cross-pod by nature.
>
> Watch `agentops_sse_bus_fallback_total` in the post-deploy soak: if it rises with >1 replica, Redis is flapping and clients are losing events → scale api back to 1 until Redis HA is stable.

> **🔴 OPEN GAP (2026-10-13) — the per-env overlays are now the stale side.** They were patched to `replicaCount: 1` under the old invariant and still carry the "HARD CONSTRAINT: API replicaCount MUST be 1" banner plus "Autoscaling DISABLED":
> | Overlay | Current | Needed for the HPA story |
> |---|---|---|
> | `infra/helm/values-on-prem.yaml` | `replicaCount: 1`, hpa off | reconcile to HPA-owned (min 2) once the 3 conditions hold |
> | `infra/helm/values-fpt-cloud.yaml` | `replicaCount: 1`, hpa off | same |
> | `infra/helm/values-fpt-ai-factory.yaml` | `replicaCount: 1`, hpa off | same |
> | `infra/helm/values-hyperscaler-aws.yaml` | `replicaCount: 1`, hpa off | same |
> | `infra/helm/values-hyperscaler-gcp.yaml` | `replicaCount: 1`, hpa off | same |
>
> Deploying any of these today holds the API at a single pod regardless of the base chart. Reconcile the overlay comments + HPA flags **in the same change** that turns multi-replica on for an environment — do not flip one without the other. Tracked as `AGENTOPS-SSE-001` (§8, re-scoped) and in the tech-debt ledger.

The rate limiter is now Redis-backed quota (`AGENTOPS_QUOTA_*`); UI and Temporal workers remain stateless and scale freely (worker chart: `hpa` min 2 / max 5).

### 2.5 Migration mechanism (boot-time, advisory-lock serialized)

There is **no Alembic**. Migrations live in `services/runtime/migrations/` (a package, not the old single `migrations.py`) and run **on every api AND worker boot**:

- All DDL is wrapped in a Postgres **advisory lock `0x41474F50`** (`pg_advisory_lock(0x41474F50)` → run → `pg_advisory_unlock`). This serializes concurrent migrators (api + multiple workers booting together) so they cannot deadlock or double-apply. *(Verified: `_MIGRATION_ADVISORY_LOCK = 0x41474F50` in `services/runtime/migrations/__init__.py`.)*
- Migrations are **idempotent** (`CREATE ... IF NOT EXISTS`, additive columns).
- **Orphan-guarded FKs:** audit-chain foreign keys are added **conditionally** — each FK checks for orphan rows first and **skips + logs** if any exist (never breaks boot on a dirty DB). See §5.5 of the checklist: there are currently **5 `policy_decisions` orphans blocking the audit-chain FK** — reconcile these (delete/repair) so the FK can be installed.

**Connection pool (code-default, NOT wired into any chart — Gap #11):**

`services/api/config.py` reads `AGENTOPS_DB_POOL_ENABLED` (default true), `AGENTOPS_DB_POOL_MAX_SIZE` (default **10**), `AGENTOPS_DB_POOL_TIMEOUT_S` (default 10.0). These are **not set in any Helm chart** — pods use the code defaults.

> **⚠️ Connection budget:** `(api_pods + worker_pods) × AGENTOPS_DB_POOL_MAX_SIZE` MUST stay below Postgres `max_connections`. Live `max_connections = 100` (verified). With API=1 and worker=2 at pool size 10 that is 30 — fine. **Re-size this for the HPA (§2.4):** at `maxReplicas: 10` the API alone can reach 10 × pool size, so an HPA-owned API MUST be budgeted against `max_connections` (and against PgBouncer) before scale-up, not after. Raising worker replicas or pool size without raising `max_connections` will exhaust connections. Wire these into the charts (Gap #11) and size them against the real `max_connections` before scaling workers.

**Domain-pack apply on boot:**

After seeds, the API runs `apply_all_packs()` (`services/runtime/domain_packs/loader.py`, invoked from `services/api/app.py`) — **fail-safe** (a bad pack logs and is skipped, it does not crash boot). To add a new vertical: drop the builtin pack JSON into `infra/domain_packs/<vertical>.json` **and add its roles to `VALID_ROLES` first** (the loader refuses to write any role not present in `VALID_ROLES`). Ref [`docs/specs/domain-pack-onboarding.html`](../specs/domain-pack-onboarding.html) + Keycloak provisioning (`infra/keycloak/...`, §2.8).

### 2.6 Temporal is a HARD prerequisite

`AGENTOPS_TEMPORAL_HOST` (and `AGENTOPS_TEMPORAL_NAMESPACE`, default `default`) **MUST** be set. When the API cannot obtain a Temporal client, `routes_runs.py` **silently falls back to the in-process executor** (`# Fallback: in-process executor`) — runs still start, but they are **non-durable** (lost on pod restart) and **governance gates differ** from the durable Temporal path. Treat a missing/unreachable Temporal as a **hard failure**, not a degraded mode.

- Worker connects to `$AGENTOPS_TEMPORAL_HOST`, registers `RunWorkflow`, polls task queue **`agentops-default`**, exposes health on **`:9101`** (aiohttp).
- Verify: `nc -vz temporal-frontend.ho-agentops-infra.svc.cluster.local 7233` and confirm at least one worker is polling `agentops-default`.

### 2.7 Browser worker callback wiring (Gaps #9/#10 — go-live blockers)

> **⚠️ SUPERSEDED for the multi-user isolation feature (2026-06-15, MR !218–!223).**
> The `agentops-worker-browser` Deployment has been **repurposed into a Playwright
> `run-server` browser pool** — see [`browser-pool-isolation-handoff.md`](./browser-pool-isolation-handoff.md).
> The callback path described below was on the **vestigial** queue-consumer entrypoint
> that no production code fed (a 5-agent code audit + live observation found the pod
> idle; the recording **replay** for finance live-fetch actually runs **in the
> Temporal worker pod** via `activities/recording_fetch.py`, NOT this pod). The pod
> now runs `playwright run-server` (Service + tcpSocket probes + NetworkPolicy, no
> shared secret). For any environment running the isolation feature, follow the
> handoff; the callback-wiring gaps below do not gate it.

The browser worker (`services/runtime/browser_worker.py`) issues HTTP callbacks to:
- `{api_base}/api/internal/agent-invocations/{invocation_id}/progress`
- `{api_base}/api/internal/agent-invocations/{invocation_id}/finish`

`api_base` comes from `get_api_base()` (`services/api/config_infra.py`) which **defaults to `http://localhost:8000`** — wrong when API and worker are separate pods. The callbacks authenticate with `BROWSER_WORKER_INTERNAL_TOKEN` (`config_infra.get_internal_token()`), which the API verifies (`auth.verify_internal_token`).

> **🔴 Go-live blockers (both must be wired before finance MVP):**
> - **Gap #10:** set the API base on the worker pod (`AGENTOPS_API_INTERNAL_URL=http://agentops-api.ho-agentops.svc.cluster.local:8000`). *(Note: the worker `values.yaml` sets `AGENTOPS_API_INTERNAL_URL` for the runtime, but `get_api_base()` resolution for the browser worker must be confirmed end-to-end — see Gap #10.)*
> - **Gap #9:** provision `BROWSER_WORKER_INTERNAL_TOKEN` in Vault (`kv/agentops/browser-worker`), sync via ExternalSecret, and bind the **same** token into BOTH the API pod and the browser-worker pod. Without it, every callback returns 401 → the invocation never leaves `running`.
> The browser-worker Deployment also has **no liveness/readiness probe, no securityContext, no PDB** (Gap #4 / SPOF). Add probes + a securityContext + a PDB before prod.

### 2.8 RBAC (17 roles / 28 permissions) + Keycloak provisioning

The RBAC model is **NOT** the old `operator/approver/auditor` triad. It is a **DB-SoT permission matrix**: **28 permissions** (`PERMISSIONS` in `services/api/permissions.py`), each guarded by `require_permission(...)` (`services/api/auth.py`) with **fail-safe DENY** and an admin-floor. Allowed roles per permission are resolved from a Postgres override layer with the in-code default as fail-safe.

**17 roles** (`VALID_ROLES` in `services/api/auth.py`): `platform.admin`, `finance.tax_lead`, `finance.operator`, `finance.approver`, `finance.auditor`, `finance.bank_ops`, `workflow.publish`, `builder.finance`, `builder.tax`, `hr.lead`, `hr.operator`, `hr.approver`, `hr.auditor`, `legal.lead`, `legal.operator`, `legal.approver`, `legal.auditor`. A drift test asserts `VALID_ROLES == Keycloak realm roles` — they must match exactly.

**Keycloak provisioning prereq (run BEFORE first API boot):**

```bash
# Provision realm, roles (== VALID_ROLES), users, and the per-chain confidential
# clients. Pull all client secrets from Vault — never inline.
infra/keycloak/provision-keycloak.sh
```

> Per-chain confidential clients (`agentops-runtime-<chain>`) **must exist** before the API/worker boot — the runtime mints a token whose `chain` claim is verified server-side; if the client is missing the token mint **fails closed** (no session = no live-fetch).

**Multi-tenant invariant (server-authoritative):** tenant = the JWT `chain` claim, resolved via `tenant_of(p)` (`services/api/auth.py`). The tenant registry and the FE chain selector are **inputs, NOT the security boundary** — the boundary is the verified `chain` claim. Every tenant-scoped read MUST filter by `tenant_of(p)` (admins pass `None` to see all). See the SSE/inbox/approvals tenant-leak finding in the checklist §5.5 — `/runs/{id}/events`, `/runs/stream`, `/approvals/stream` are gated on **role only, NOT tenant** today → a go-live blocker.

### 2.9 `deploy-fast.sh` gotcha

`scripts/deploy-fast.sh` (verified) **defaults to `kubectl rollout restart`** — it restarts pods to pick up a new image but does **NOT** re-render the Helm chart. It only runs `helm upgrade --install` (re-template) when **`--helm`** is passed:

```bash
./scripts/deploy-fast.sh api          # rollout restart only — values.yaml NOT applied
./scripts/deploy-fast.sh --helm api    # helm upgrade — re-renders chart
```

> **⚠️ A change to probes, env vars, or `replicaCount` in `values.yaml` will silently NOT ship** if you run `deploy-fast.sh` without `--helm`. After editing any chart/values (e.g. patching the replica overlays in §2.4, adding browser-worker probes in §2.7, or wiring pool env in §2.5), you **must** redeploy with `--helm` (or use the gated `deploy-prod.sh` path). For production, prefer the §5 gated flow over `deploy-fast.sh`.


---

## §3 Pre-requisites

### 3.1 Operator tools

| Tool | Version tối thiểu | Mục đích |
|---|---|---|
| `kubectl` | 1.28+ | Cluster access, rollout status |
| `helm` | 3.14+ | Chart deploy/rollback |
| `cosign` | 2.2+ | Image signature verify |
| `jq` | 1.7+ | JSON parse (strict mode) |
| `yq` | 4.40+ | YAML parse |
| `psql` | 16+ | DB connectivity verify |
| `aws` (CLI v2) | 2.15+ | Ceph S3 operations (sigv4) |
| `curl` | 8.x | HTTP probes |
| `nc` (netcat) | any | TCP port probe |
| `temporal` (CLI) | 0.13+ | Temporal namespace/workflow verify |

### 3.2 Cluster & infra pre-conditions

- [ ] RBAC: operator có `get/list/create/update/delete` trên `deployments`, `services`, `secrets`, `configmaps`, `ingresses` trong namespace `ho-agentops` + `ho-agentops-infra`.
- [ ] External Secrets Operator deployed, `ClusterSecretStore` `vault-prod` healthy.
- [ ] HashiCorp Vault unsealed, paths `kv/agentops/db`, `kv/agentops/s3`, `kv/agentops/vault`, `kv/agentops/fptchat` populated.
- [ ] **Postgres ready (single standalone Bitnami StatefulSet — NOT CNPG):** `kubectl get sts postgres-postgresql -n ho-agentops-infra` → `1/1`. pgvector present: `psql "$AGENTOPS_DB_URL" -tAc "SELECT extversion FROM pg_extension WHERE extname='vector'"` → `0.8.2` (or managed provider's ≥0.5.0). SPOF risk signed off OR CNPG go-live gate met (§2.3).
- [ ] pgvector image built + pushed + pinned `@sha256` (Track A) OR `enable-pgvector.sql` run on the managed instance (Track B) — §2.3.
- [ ] **Temporal frontend reachable** (HARD prereq — §2.6): `nc -vz temporal-frontend.ho-agentops-infra.svc.cluster.local 7233`; a worker is polling task queue `agentops-default`.
- [ ] Ceph S3 user + bucket `agentops-artifacts-prod` created. `addressing_style=path`, sigv4.
- [ ] Cloudflare zone configured: DNS A/CNAME → cluster ingress LB IP. Flexible mode. IP allowlist ranges synced.
- [ ] **Keycloak realm `ho-agentops` provisioned (`infra/keycloak/provision-keycloak.sh`) BEFORE first API boot** — §2.8: realm roles == `VALID_ROLES` (17), per-chain confidential clients `agentops-runtime-<chain>` exist, secrets from Vault.
- [ ] Ingress-nginx controller deployed với annotation support `whitelist-source-range`.
- [ ] OTel Collector DaemonSet running (endpoint `otel-collector.ho-agentops-infra.svc.cluster.local:4317`).

### 3.3 Cloudflare IP allowlist (bắt buộc)

Cluster ingress PHẢI chỉ accept traffic từ Cloudflare. Annotation trên Ingress resource:

```yaml
nginx.ingress.kubernetes.io/whitelist-source-range: "173.245.48.0/20,103.21.244.0/22,103.22.200.0/22,..."
```

Sync CF ranges: `curl -s https://api.cloudflare.com/client/v4/ips | jq -r '.result.ipv4_cidrs + .result.ipv6_cidrs | join(",")'`

> **Debug**: dùng CF Ray ID header (`cf-ray`) + nginx access log để trace request. `X-Forwarded-Proto: https` trust từ CF.

### 3.3a `/api` prefix rewrite (go-live prereq)

> **⚠️ Go-live blocker if misconfigured.** The SPA calls every backend route under a **`/api` prefix** (`/api/runs`, `/api/workflows`, `/api/auth/login`, …) and the browser worker calls back to `/api/internal/agent-invocations/{id}/progress` + `/finish` (§2.7). The **FastAPI app mounts its routers at ROOT** — there is **no `/api` prefix and no `root_path`** in `services/api/app.py` (routers are `include_router`'d as `/runs`, `/workflows`, `/auth/...`, `/internal/...`). Therefore the ingress **MUST strip the `/api` prefix** before forwarding to the `agentops-api` Service. If it forwards the prefix verbatim (or fails to route `/api` to the API at all), **every API call 404s** and the SPA shows a blank/error shell while login itself fails.

**Required ingress rule** — path prefix `/api` → `agentops-api:8000` **with rewrite that removes the `/api` segment** (ingress-nginx):

```yaml
# ingress-nginx — strip the /api prefix before forwarding to the API service
metadata:
  annotations:
    nginx.ingress.kubernetes.io/rewrite-target: /$2
spec:
  rules:
    - host: <APP_HOST>
      http:
        paths:
          - path: /api(/|$)(.*)        # /api/runs → forwarded as /runs
            pathType: ImplementationSpecific
            backend:
              service:
                name: agentops-api
                port:
                  number: 8000
          - path: /                      # SPA static assets → UI service
            pathType: Prefix
            backend:
              service:
                name: agentops-ui
                port:
                  number: 80
```

**Do NOT** add a `/api` prefix to the FastAPI routers or set `root_path="/api"` as a workaround — that double-prefixes the OpenAPI schema and the in-cluster browser-worker callbacks (which already target `{api_base}/api/internal/...` via `get_api_base()`, §2.7) and diverges from the SSE/internal paths. Keep the prefix concern **in the ingress only**.

**Verify (go-live gate):** after deploy, from outside the cluster —
```bash
curl -s -o /dev/null -w '%{http_code}\n' https://<APP_HOST>/api/healthz   # expect 200, NOT 404
curl -s https://<APP_HOST>/api/auth/login -X POST -H 'content-type: application/json' -d '{}'  # expect 4xx from the app, NOT a 404 ingress miss
```
A `404` with an nginx (not FastAPI) body means the `/api` prefix is not being rewritten/routed → fix the ingress rule above before go-live. See [`ingress-and-tls.md`](./ingress-and-tls.md) for the full TLS + host config.

### 3.4 Ceph S3 client config

```ini
# ~/.aws/config (hoặc env vars)
[profile agentops-prod]
s3 =
    addressing_style = path
    signature_version = s3v4
endpoint_url = https://s3.fpt-smartcloud.example/
```

Presigned URL host = `AGENTOPS_S3_EXTERNAL_URL` (public-facing, khác `AGENTOPS_S3_ENDPOINT` internal).


---

## §4 Gate Model G0–G10

Mỗi gate phải PASS trước khi tiến sang bước tiếp theo. Nếu FAIL → dừng, xử lý theo recovery action.

| Gate | Tên | Pre-condition | Command | Expected output | Failure mode | Recovery |
|---|---|---|---|---|---|---|
| **G0** | Operator access | Có `KUBE_CONTEXT`, tools installed | `scripts/deploy/preflight.sh` (section G0) | `PASS: Kubernetes context and RBAC are usable` | Sai context, thiếu RBAC | Fix kubeconfig / request RBAC từ cluster admin |
| **G1** | Production values | Env vars set đầy đủ | `scripts/deploy/preflight.sh` (section G1) | `PASS: <image_var> is set: ...` cho mỗi image | Thiếu env, image tag unsafe (`:dev`/`:latest`/`:main`) | Set env đúng; build + promote image immutable |
| **G2** | Cluster surface | Namespaces + ingress class exist | `scripts/deploy/preflight.sh` (section G2) | `PASS: Namespaces and ingress API are visible` | Namespace chưa tạo, ingress controller missing | `kubectl create ns`; deploy ingress-nginx |
| **G3** | Middleware probes | Keycloak, DB, Temporal, S3 reachable | `scripts/deploy/preflight.sh` (section G3) + ESO verify | `PASS: Keycloak JWKS reachable from cluster` | Network policy block, middleware down | Check NetworkPolicy; verify middleware pods |
| **G3b** | Secrets/ESO | ExternalSecrets synced | `kubectl get externalsecret -n ho-agentops -o json \| jq -r '.items[] \| "\(.metadata.name) \(.status.conditions[-1].status)"'` | Tất cả `True` | ESO sync fail, Vault sealed | Unseal Vault; check ESO logs; verify ClusterSecretStore |
| **G4** | Render + diff | G0–G3 pass | `scripts/deploy/render-helm.sh --output /tmp/agentops-rendered` | `G4 render gate PASS: manifests are in /tmp/agentops-rendered` | Unsafe defaults detected trong manifest | Fix env vars; re-render |
| **G5** | Deploy (dry-run) | G4 pass, manifests reviewed | `scripts/deploy/deploy-prod.sh --dry-run` | `G5 dry-run gate PASS` | Schema conflict, resource quota exceeded | Fix manifest; request quota increase |
| **G5** | Deploy (thật) | Dry-run pass, team approve | `scripts/deploy/deploy-prod.sh` | Rollout success cho API → worker → UI | Pod CrashLoopBackOff, image pull fail | Check events `kubectl describe pod`; rollback |
| **G6** | Healthcheck | Pods running | `curl -fsS https://$PROD_HOST/healthz` | `{"status":"ok",...}` | 502/503 từ ingress | Check pod logs, ingress config, CF allowlist |
| **G7** | Business smoke | G6 pass | `scripts/deploy/smoke-prod.sh` | `PASS: Keycloak login and API JWT validation passed` | Login fail, workflow missing | Check Keycloak realm, DB migration, API logs |
| **G8** | Observability | G7 pass | Query Grafana: traces in Tempo, logs in Loki, metrics in Mimir | Dashboard hiển thị data mới (< 5 phút) | OTel collector down, pipeline broken | Restart collector; check Tempo/Loki/Mimir pods |
| **G9** | Backup verify | G7 pass | `pg_dump` to object store completed OR volume snapshot taken (NO WAL archive exists — §2.3) | Logical/snapshot backup age < 1h; restore-target documented | Backup job fail | Trigger manual `pg_dump`; verify object-store copy. **No PITR — RPO = dump/snapshot interval** |
| **G10** | Handoff | G6–G9 all pass | Sign-off checklist + handoff artifacts | Artifacts documented, on-call acknowledged | Missing artifacts | Complete §7 handoff template |

> **Image promotion gate** (trước G5): `cosign verify --key cosign.pub $IMAGE` cho mỗi image. Reject nếu signature invalid.


---

## §5 Quy trình Deploy

### Bước 0 — Change freeze & communication

```bash
# Thông báo team qua FPT Chat / Slack
# Confirm: không có deploy khác đang chạy
# Lock deploy pipeline (nếu có CI gate)
helm list -n ho-agentops
# Ghi nhận revision hiện tại để rollback nếu cần
helm history agentops-api -n ho-agentops --max 3
helm history agentops-worker -n ho-agentops --max 3
helm history agentops-ui -n ho-agentops --max 3
```

### Bước 1 — G0–G3 Preflight

```bash
export STRICT=1
scripts/deploy/preflight.sh
```

Expected output:
```
==> G0 - operator tools and context
PASS: Kubernetes context and RBAC are usable

==> G1 - required production values
PASS: API_IMAGE is set: registry.example.fpt.com.vn/agentops/api@sha256:abc...
PASS: UI_IMAGE is set: ...
PASS: WORKER_IMAGE is set: ...
PASS: BROWSER_WORKER_IMAGE is set: ...

==> G2 - cluster namespaces and workload surface
PASS: Namespaces and ingress API are visible

==> G3 - middleware probes
PASS: Keycloak JWKS reachable from cluster

==> G4 - unsafe default scan
PASS: No known demo secrets found in current environment

==> Preflight complete
```

**Bổ sung G3b — ESO verify** (chạy thủ công sau preflight):

```bash
kubectl get externalsecret -n ho-agentops -o json | \
  jq -r '.items[] | "\(.metadata.name)\t\(.status.conditions[-1].type)\t\(.status.conditions[-1].status)"'
# Expected: mọi dòng kết thúc bằng "Ready  True"
```

**Image signature verify** (cosign):

```bash
for img in "$API_IMAGE" "$UI_IMAGE" "$WORKER_IMAGE" "$BROWSER_WORKER_IMAGE"; do
  cosign verify --key cosign.pub "$img" || { echo "FAIL: signature invalid for $img"; exit 1; }
done
echo "All images verified"
```

### Bước 2 — G4 Render + Diff

```bash
scripts/deploy/render-helm.sh --output /tmp/agentops-rendered
# Expected: "G4 render gate PASS: manifests are in /tmp/agentops-rendered"

# Review diff với revision hiện tại
diff <(helm get manifest agentops-api -n ho-agentops) /tmp/agentops-rendered/agentops-api.yaml | head -100
diff <(helm get manifest agentops-worker -n ho-agentops) /tmp/agentops-rendered/agentops-worker.yaml | head -100
diff <(helm get manifest agentops-ui -n ho-agentops) /tmp/agentops-rendered/agentops-ui.yaml | head -100
```

> Review đặc biệt: resource limits, image digest, env changes, ingress annotations.

### Bước 3 — G5 Dry-run

```bash
scripts/deploy/deploy-prod.sh --dry-run
# Expected: "G5 dry-run gate PASS"
```

Nếu fail: kiểm tra server-side validation errors (quota, admission webhook reject).

### Bước 4 — G5 Deploy thật

```bash
scripts/deploy/deploy-prod.sh
```

Script deploy theo thứ tự:
1. **API** → `helm upgrade --install agentops-api` → `rollout status`
2. **Worker + Browser worker** → `helm upgrade --install agentops-worker` → `rollout status` cả `agentops-worker` và `agentops-worker-browser`
3. **UI** → `helm upgrade --install agentops-ui` → `rollout status`

Expected output cuối:
```
==> G6 smoke
PASS: API /healthz returned status
PASS: UI root responded through ingress
```

> **DB migration**: chạy trên mỗi api + worker boot (package `services/runtime/migrations/`), serialized bằng Postgres advisory lock `0x41474F50`, idempotent, orphan-guarded FKs (§2.5). Nếu migration fail → pod CrashLoopBackOff → Helm atomic rollback tự kích hoạt. **Không có Alembic** (mechanism này là intended — v2.0 "migrate to Alembic" item đã withdrawn).

### Bước 5 — G6 Healthcheck

```bash
# External (qua Cloudflare)
curl -fsS "https://$PROD_HOST/healthz" | jq .
# Expected: {"status":"ok","version":"...","db":"connected","temporal":"connected"}

curl -fsS "https://$PROD_HOST/health" | jq .
# Expected: {"status":"ok"}

# Internal pod health
kubectl -n ho-agentops exec deploy/agentops-worker -- curl -fsS http://localhost:9101/health
# Expected: {"status":"ok","temporal":"connected"}

# Browser worker — verify qua log (KHÔNG có HTTP endpoint)
kubectl -n ho-agentops logs deploy/agentops-worker-browser --tail=20 | grep -i "browser_mode"
# Expected: dòng chứa "browser_mode=real" hoặc "mode=real"
```

### Bước 6 — G7 Business smoke

```bash
export RUN_BUSINESS_SMOKE=1
scripts/deploy/smoke-prod.sh
```

Expected output:
```
==> G6 - API and ingress health
PASS: API /healthz returned status
PASS: UI root responded through ingress

==> G6 - pod rollouts
PASS: Application deployments are rolled out

==> G6 - worker log heartbeat
PASS: Worker logs show expected startup signals

==> G7 - authentication smoke
PASS: Keycloak login and API JWT validation passed

==> G7 - business workflow smoke
PASS: Workflow catalog is accessible
PASS: Upload smoke passed

==> G8 - smoke complete
```

### Bước 7 — G8 Observability verify

```bash
# Verify traces xuất hiện trong Tempo (qua Grafana hoặc CLI)
# Query: service.name = "ho-agentops-api" AND span.kind = "server" AND timestamp > now()-5m

# Verify logs trong Loki
# Query: {namespace="ho-agentops"} |= "startup" | json

# Verify metrics trong Mimir
# Query: up{namespace="ho-agentops"} == 1

# Dashboard link: https://grafana.internal/d/agentops-overview
```

Chi tiết: [`../devops/observability-standard.md`](./observability-standard.md), [`../devops/observability-stack.md`](./observability-stack.md) *(P5)*.

### Bước 8 — G9 Backup & rollback verify

```bash
# ⚠️ There is NO CNPG and NO WAL archive (§2.3). Backup = logical pg_dump and/or
# a PVC/volume snapshot. RPO = the dump/snapshot interval (NOT 15 minutes).

# Pre-deploy logical backup → object store
PGPASSWORD=*** pg_dump -h postgres-postgresql.ho-agentops-infra.svc.cluster.local \
  -U agentops -d agentops -Fc -f /tmp/agentops-predeploy.dump
aws --endpoint-url "$AGENTOPS_S3_ENDPOINT" --profile agentops-prod \
  s3 cp /tmp/agentops-predeploy.dump "s3://$AGENTOPS_S3_BUCKET/db-backups/agentops-$(date +%Y%m%d-%H%M).dump"
# Expected: object uploaded; record its key as the rollback restore target.

# (If using volume snapshots) verify the latest VolumeSnapshot of the PG PVC
kubectl get volumesnapshot -n ho-agentops-infra --sort-by=.metadata.creationTimestamp | tail -3
# Expected: a snapshot < 1h old; record its name.

# Confirm rollback path
helm history agentops-api -n ho-agentops --max 3
# Ghi nhận revision number để rollback nếu cần
```

> **Single-AZ + single-Postgres tradeoff** (D9 / §2.3): the pre-deploy `pg_dump`/snapshot is the ONLY line of defense — there is no streaming replica and no PITR. AZ-down or pod-loss RTO = reschedule + restore time; RPO = backup interval. Either accept this with sign-off or meet the CNPG go-live gate. Chi tiết: [`disaster-recovery.md`](./disaster-recovery.md) *(P4 — NOTE: that doc still describes the fictional CNPG topology; reconcile it next)*.

### Bước 9 — G10 Handoff

Hoàn thành §7 Handoff artifacts. Thông báo team deploy thành công. Chuyển on-call.


---

## §6 Rollback Procedure

### 6.1 Helm rollback (standard — không có schema change)

```bash
# Rollback tất cả releases về revision trước
scripts/deploy/rollback-prod.sh

# Hoặc rollback từng release về revision cụ thể
scripts/deploy/rollback-prod.sh --revision-api 5 --revision-worker 8 --revision-ui 3

# Dry-run trước
scripts/deploy/rollback-prod.sh --dry-run
```

Expected output:
```
==> Rollback agentops-ui
==> Rollback agentops-worker
==> Rollback agentops-api
Rollback complete. Run scripts/deploy/smoke-prod.sh before handoff.
```

Sau rollback: **bắt buộc** chạy `scripts/deploy/smoke-prod.sh` để verify.

### 6.2 Decision tree khi có schema/data issue

```
Deploy fail do migration error?
├── Migration CHƯA apply (pod crash trước khi connect DB)
│   └── Helm atomic đã tự rollback → verify pod cũ healthy → DONE
├── Migration ĐÃ apply nhưng app code mới crash
│   ├── Schema change backward-compatible? (additive column, nullable)
│   │   └── YES → Helm rollback code, giữ schema mới → verify
│   │   └── NO → ⚠️ STOP. Gọi DBA.
│   └── NEVER auto-rollback DB schema without DBA approval
└── Data corruption detected
    └── ⚠️ STOP. Scale down workers. Gọi DBA + Security.
        └── DBA quyết định: restore from latest pg_dump / volume snapshot
            hoặc manual fix. ⚠️ NO point-in-time recovery (no WAL archive,
            §2.3) — data after the last dump/snapshot is LOST.
```

> **Rule tuyệt đối**: KHÔNG BAO GIỜ tự ý rollback database schema hoặc truncate data. Mọi DB rollback phải có DBA approval bằng văn bản (chat/ticket).

### 6.3 Scale-down workers procedure (emergency)

Khi cần dừng processing ngay (data corruption, infinite loop, external system overload):

```bash
# Scale worker về 0 (dừng Temporal polling)
kubectl -n ho-agentops scale deploy/agentops-worker --replicas=0
kubectl -n ho-agentops scale deploy/agentops-worker-browser --replicas=0

# Verify không còn pod
kubectl -n ho-agentops get pods -l app=agentops-worker
# Expected: No resources found

# Khi fix xong, scale lại
kubectl -n ho-agentops scale deploy/agentops-worker --replicas=$WORKER_REPLICAS
kubectl -n ho-agentops scale deploy/agentops-worker-browser --replicas=$BROWSER_WORKER_REPLICAS
```

### 6.4 Rollback order

1. **UI** (ít risk nhất, stateless)
2. **Worker** (dừng processing mới)
3. **API** (cuối cùng, vì migration đã apply)

Script `rollback-prod.sh` đã implement đúng thứ tự này.


---

## §7 Handoff Artifacts

Sau khi G10 pass, deployer phải ghi nhận và bàn giao:

| Artifact | Cách lấy | Ví dụ |
|---|---|---|
| **Image digests** | `kubectl get deploy -n ho-agentops -o jsonpath='{range .items[*]}{.metadata.name}={.spec.template.spec.containers[0].image}{"\n"}{end}'` | `agentops-api=registry.../api@sha256:abc123...` |
| **Helm revision numbers** | `helm list -n ho-agentops -o json \| jq '.[] \| {name, revision, status}'` | `agentops-api: rev 12, deployed` |
| **DB backup ref** (pg_dump / snapshot — NO CNPG) | object key of pre-deploy `pg_dump`, or `kubectl get volumesnapshot -n ho-agentops-infra -o jsonpath='{.items[-1].metadata.name}'` | `db-backups/agentops-20260607-0930.dump` |
| **DB RPO/restore note** | Record the backup interval as the effective RPO (no PITR) | `RPO = 1h (last pg_dump); no WAL archive` |
| **Deploy run_id** | Timestamp + operator | `deploy-20260520-1030-devops-lead` |
| **Grafana dashboard link** | Bookmark | `https://grafana.internal/d/agentops-overview?from=now-1h` |
| **Smoke test output** | Copy terminal output hoặc CI artifact | `smoke-prod-20260520.log` |
| **On-call owner** | Rotation schedule | `SRE: nguyen.van.a@fpt.com — 2026-05-20 → 2026-05-27` |
| **Known issues** | Từ deploy notes | "Browser worker replica=1, chưa HPA" |

### Handoff template (paste vào FPT Chat / ticket)

```
## Deploy Handoff — HO AgentOps
- Date: 2026-05-20 10:30 ICT
- Deployer: <tên>
- Images: API@sha256:..., UI@sha256:..., Worker@sha256:..., BrowserWorker@sha256:...
- Helm revisions: api=12, worker=8, ui=6
- DB backup: db-backups/agentops-<ts>.dump (pg_dump → object store; no WAL/PITR)
- Smoke: ALL PASS (G6+G7+G8)
- Dashboard: https://grafana.internal/d/agentops-overview
- On-call: <tên SRE> until <date>
- Notes: API replicas = HPA-owned (min 2) when the §2.4 conditions hold, else pinned 1 — state which, and the `AGENTOPS_SSE_BUS_MODE` in force; browser-worker callback token/api-base wired? (Gaps #9/#10); <any known issues>
```

---

## §8 Known Gaps Tracker

| # | Gap | Impact | Owner | ETA | Close criteria | Ticket |
|---|---|---|---|---|---|---|
| 1 | `deploy-prod.sh` dùng tmpfile secret values thay vì ESO-only injection | Secret tồn tại trên disk tạm trong deploy window | DevOps Lead | 2026-07-15 | Script không còn `make_secret_values`; secrets 100% qua ESO/K8s Secret | `AGENTOPS-SEC-001` |
| 2 | **Single standalone Postgres (no CNPG, no WAL archive, no replica)** — SPOF, no PITR | Pod/node loss = full outage; RPO = pg_dump/snapshot interval (NOT 15m) | DBA + Platform + Architect | **2026-Q3** | Either signed-off standalone DR (snapshot+pg_dump) OR CNPG/replication deployed as go-live gate (§2.3) | `AGENTOPS-DB-002` |
| 3 | **RE-SCOPED 2026-10-13: API per-env overlays still pin `replicaCount: 1` + HPA off** with the retired SSE invariant banner. The sse_bus → Redis move is DONE (base chart: HPA min 2 / max 10), so the overlays are now the stale side and hold prod at one pod | Deploying an overlay silently caps the API at 1 replica, so the HPA/scale story does not apply in any target env | Tech Architect + DevOps | **2026-11-15** | Overlays reconciled to HPA-owned (min 2) + `AGENTOPS_SSE_BUS_MODE=redis`, together with Redis HA + TD-0320 + TD-0315 (§2.4) | `AGENTOPS-SSE-001` |
| 4 | Browser worker: replica=1, **no liveness/readiness probe, no securityContext, no PDB** | Single point of failure for browser fetch; no auto-restart on hang | Platform Lead | 2026-08-30 | Probes + securityContext + PDB added; min=2 after SSE/HPA story (§2.7) | `AGENTOPS-SCALE-001` |
| 5 | Cloudflare IP allowlist sync thủ công | IP ranges thay đổi → origin exposed | DevOps Lead | 2026-07-30 | CronJob auto-sync CF ranges → ingress annotation | `AGENTOPS-NET-001` |
| 6 | Single-AZ cluster, AZ-down RTO 2–4h | Full outage khi AZ fail | Platform Lead + Management | 2026-Q4 | Multi-AZ hoặc DR cluster warm standby | `AGENTOPS-DR-001` |
| 7 | cosign key management chưa document | Key rotation procedure unclear | Security Lead | 2026-07-15 | Key rotation runbook trong [`secrets-architecture.md`](./secrets-architecture.md) | `AGENTOPS-SEC-002` |
| 8 | Smoke test không cover S3 presigned URL từ browser | Presigned URL có thể fail do `AGENTOPS_S3_EXTERNAL_URL` sai | QA Lead | 2026-07-30 | Smoke script verify presigned download từ external | `AGENTOPS-QA-001` |
| 9 | `BROWSER_WORKER_INTERNAL_TOKEN` chưa provisioned trong Helm values/ESO | Browser worker `/progress` + `/finish` callbacks trả 401 → invocation stuck `running` | Security Lead + DevOps | **2026-06-15** | Token provisioned trong Vault `kv/agentops/browser-worker`, ExternalSecret sync, cả API + worker pod nhận token | `AGENTOPS-SEC-003` |
| 10 | Browser-worker API base for callbacks not confirmed wired (`get_api_base()` defaults `localhost:8000`) | Browser worker callbacks hit `localhost:8000` — fail khi API và worker là pod riêng → invocation stuck `running` | DevOps Lead | **2026-06-15** | Worker pod resolves API base to `http://agentops-api.ho-agentops.svc.cluster.local:8000`; verified E2E | `AGENTOPS-CLEAN-002` |
| 11 | **Connection-pool env (`AGENTOPS_DB_POOL_*`) is code-default, wired into NO chart** | Pools use defaults (max 10); `(api+worker pods)×10` must stay < Postgres `max_connections`=100 — silent exhaustion if workers scale | DevOps + DBA | 2026-07-15 | Pool env set in api+worker charts; sized vs live `max_connections` (§2.5) | `AGENTOPS-DB-003` |
| 12 | **SSE/approvals endpoints gated on role only, NOT tenant** — `/runs/{id}/events`, `/runs/stream`, `/approvals/stream` (security board) | Cross-tenant event leak: a role-holder in tenant A receives tenant B's run/approval events | Security Lead + App | **2026-06-15** | Endpoints filter by `tenant_of(p)` (admins=all); cross-tenant SSE returns empty (§2.8) | `AGENTOPS-SEC-004` |

> Mỗi gap PHẢI có ticket. Không chấp nhận "TBD" không có owner/ETA. Review gaps mỗi sprint planning.

---

## Cross-references

- [Deployment hub](./README.md)
- [Env & secrets matrix](./env-and-secrets-matrix.md)
- [Production readiness checklist](./production-readiness-checklist.md)
- [Healthcheck & smoke tests](./healthcheck-and-smoke-tests.md)
- [Secrets architecture](./secrets-architecture.md) *(new in P3)*
- [Ingress & TLS](./ingress-and-tls.md) *(P3)*
- [Network & egress](./network-and-egress.md) *(P3)*
- [Database operations](./database-operations.md) *(P4)*
- [Disaster recovery](./disaster-recovery.md) *(P4)*
- [Stateful infra bootstrap](./stateful-infra-bootstrap.md) *(P4)*
- [Observability standard](./observability-standard.md)
- [Observability stack](./observability-stack.md) *(P5)*
- [Image build & promotion](./image-build-and-promotion.md) *(P5)*
- Scripts: [`preflight.sh`](../../scripts/deploy/preflight.sh), [`render-helm.sh`](../../scripts/deploy/render-helm.sh), [`deploy-prod.sh`](../../scripts/deploy/deploy-prod.sh), [`rollback-prod.sh`](../../scripts/deploy/rollback-prod.sh), [`smoke-prod.sh`](../../scripts/deploy/smoke-prod.sh)
- Helm values: [`agentops-api`](../../infra/helm/agentops-api/values.yaml), [`agentops-worker`](../../infra/helm/agentops-worker/values.yaml), [`agentops-ui`](../../infra/helm/agentops-ui/values.yaml)
