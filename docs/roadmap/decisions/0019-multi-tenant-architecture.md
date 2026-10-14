# ADR-0019 — Multi-Tenant Architecture

**Status:** Accepted
**Date:** 2026-05-23
**Decider:** vendor.01@frt.vn
**Affected pillars:** Pillar 01 (Runtime), Pillar 04 (API), Pillar 05 (Infra), Pillar 06 (Governance)
**Related WS:** CASAN Phase 2 WS 2.2

---

## Context

AgentOps currently operates as a single-tenant platform where all data (runs, artifacts, configs) lives in shared tables differentiated only by the `workspace` column. As we onboard Long Châu (pharmacy domain) and prepare for external customers, we need strict multi-tenant isolation covering:

1. **Data isolation** — no cross-tenant data leakage in queries, artifacts, or vector stores
2. **Configuration isolation** — per-tenant settings (rate limits, feature flags, secrets)
3. **Cost accounting** — per-tenant spend tracking for billing and chargeback
4. **Secrets isolation** — per-tenant KMS key namespace for encrypted config values
5. **Resource isolation** — optional dedicated K8s namespace per tenant
6. **Lifecycle management** — GDPR-compliant onboarding/offboarding with data portability

### Current State

- `runs.workspace` column provides logical tenant separation
- No per-tenant config table exists
- No rate limiting
- No cost tracking per tenant
- Secrets stored in environment variables (shared across tenants)
- Single K8s namespace for all workloads

### Requirements

- Backwards-compatible: existing single-tenant deployments must continue working
- GDPR Article 17 (erasure) and Article 20 (portability) compliance
- Support 3 initial tenants: FPTShop, Long Châu, 1 external partner
- Rate limiting to prevent noisy-neighbor issues
- Cost visibility per tenant for chargeback/billing

## Decision

### 1. Tenant Identification

Tenant is identified by `tenant_id` (TEXT, lowercase alphanumeric + hyphens, max 32 chars). Maps 1:1 to `runs.workspace`. The JWT token carries tenant context via the `groups` claim or a dedicated `tenant_id` claim (Keycloak mapper).

### 2. Per-Tenant Configuration (`tenant_config` table)

```sql
CREATE TABLE tenant_config (
    id BIGSERIAL PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    key TEXT NOT NULL,
    value TEXT NOT NULL DEFAULT '',
    secret BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(tenant_id, key)
);
```

Secret values (`secret = true`) are encrypted at rest using per-tenant KMS keys.

### 3. Cost Accounting (`tenant_cost_ledger` table)

```sql
CREATE TABLE tenant_cost_ledger (
    id BIGSERIAL PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    period TEXT NOT NULL,        -- 'YYYY-MM' format
    category TEXT NOT NULL,      -- 'compute', 'storage', 'ai_tokens', 'bandwidth'
    amount_usd NUMERIC(12, 4),
    metadata_json JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(tenant_id, period, category)
);
```

### 4. Rate Limiting

Redis token-bucket per tenant + per-endpoint group. Backwards-compatible: if Redis is unavailable, all requests pass through (unlimited). Configurable via `tenant_config` key `rate_limit.<endpoint_group>`.

### 5. Secrets Isolation

Per-tenant KMS key namespace: `alias/agentops-{tenant_id}`. Only the API service account has Encrypt/Decrypt permissions. Rotation documented in `docs/runbook/tenant-secrets-rotation.md`.

### 6. Resource Isolation (Optional)

Dedicated K8s namespace per tenant using `infra/k8s/tenant-namespace-template.yaml`:
- ResourceQuota (CPU/memory/pods limits)
- NetworkPolicy (ingress/egress restricted to tenant namespace + API namespace)
- LimitRange (default container resource requests/limits)

### 7. Lifecycle Management

- **Onboarding**: `scripts/tenant_onboard.py` — creates config, KMS key, MinIO bucket, vector namespace
- **Offboarding**: `scripts/tenant_offboard.py` — exports data (portability), erases all tenant data, schedules KMS key deletion

### 8. Isolation Boundaries

| Layer | Isolation Mechanism |
|-------|-------------------|
| Database queries | `WHERE tenant_id = ?` / `WHERE workspace = ?` |
| Object storage (MinIO) | Per-tenant bucket: `agentops-{tenant_id}-artifacts` |
| Vector store | Per-tenant namespace: `{tenant_id}` |
| Redis keys | Key prefix: `rl:{tenant_id}:{endpoint}` |
| KMS | Per-tenant key alias: `alias/agentops-{tenant_id}` |
| K8s (optional) | Dedicated namespace with NetworkPolicy |
| API rate limits | Per-tenant token bucket in Redis |

## Consequences

### Positive
- Strict data isolation prevents cross-tenant leakage
- Per-tenant cost visibility enables chargeback billing
- GDPR compliance built-in from day 1
- Rate limiting prevents noisy-neighbor degradation
- Optional dedicated namespace for high-security tenants

### Negative
- Operational complexity: more infrastructure to manage per tenant
- Query patterns must always include tenant filter (enforced by convention + tests)
- KMS costs scale linearly with tenant count

### Neutral
- Existing `workspace` column in `runs` table serves as the tenant identifier — no schema change needed for existing tables
- Rate limiter degrades gracefully (allows all) when Redis is down

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | Separate database per tenant | Over-engineered for current scale (3 tenants); connection pool explosion |
| A2 | Row-level security (Postgres RLS) | Adds complexity; harder to test; our query patterns already filter by workspace |
| A3 | Shared MinIO bucket with path prefix | Weaker isolation; bucket policies can't enforce per-tenant access |
| A4 | No rate limiting | Noisy-neighbor risk unacceptable for external customers |

## Implementation

- Migration: `services/runtime/migrations/multi_tenant.py`
- Rate limiter: `services/api/middleware/rate_limiter.py`
- Seed data: `sample_data/tenants_seed.json` (3 tenants)
- K8s template: `infra/k8s/tenant-namespace-template.yaml`
- Grafana dashboard: `infra/grafana/dashboards/tenant-cost.json`
- Onboarding: `scripts/tenant_onboard.py`
- Offboarding: `scripts/tenant_offboard.py`
- Runbooks: `docs/runbook/tenant-secrets-rotation.md`, `docs/runbook/tenant-lifecycle.md`
- Tests: `services/tests/test_multi_tenant_isolation.py`

## References

- GDPR Articles 17, 20
- ADR-0006 (RBAC matrix — tenant-scoped roles future extension noted)
- CASAN Roadmap §3.1 WS 2.2
- `docs/architecture/agentops-casan-roadmap-to-level-5.html`
