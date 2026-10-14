# Multi-Region Chaos Engineering Runbook

> **Audience:** SRE / Chaos Engineering Team
> **Last updated:** 2026-05-23
> **Related:** ADR-0039, `infra/helm/regions/`

## Purpose

Validate multi-region resilience through controlled failure injection. Each scenario tests a specific failure mode and verifies automated or manual recovery.

## Chaos Scenarios

### Scenario 1: Single Region Network Partition

**Objective:** Verify traffic reroutes when one region becomes unreachable.

| Parameter | Value |
|-----------|-------|
| Blast radius | 1 region |
| Duration | 5 minutes |
| Expected behavior | DNS failover to nearest healthy region |
| Recovery | Automatic (DNS health check) |

**Steps:**
1. Inject: Block all ingress to target region (NetworkPolicy or iptables)
2. Observe: Health check fails → DNS removes region from rotation
3. Verify: Client requests route to next-nearest region
4. Recover: Remove network block → region rejoins automatically

### Scenario 2: Postgres Primary Failure

**Objective:** Verify standby promotion and tenant routing update.

| Parameter | Value |
|-----------|-------|
| Blast radius | Primary DB |
| Duration | 10 minutes |
| Expected behavior | Standby promoted, tenants re-routed |
| Recovery | Manual (pg_promote + DNS update) |

**Steps:**
1. Inject: Stop Postgres primary (kill -9 or pod delete)
2. Observe: Connection errors on primary region
3. Execute: `scripts/failover-test.sh --from vn --to jp --dry-run` (validate)
4. Promote: Standby in target region
5. Verify: Queries succeed on new primary; replication lag = 0

### Scenario 3: MinIO Region Unavailable

**Objective:** Verify artifact access from replicated region.

| Parameter | Value |
|-----------|-------|
| Blast radius | 1 MinIO cluster |
| Duration | 5 minutes |
| Expected behavior | Reads served from replica; writes queued |
| Recovery | Automatic (replication catches up) |

### Scenario 4: Redis Sentinel Failover

**Objective:** Verify SSE pub/sub continues after Redis master failure.

| Parameter | Value |
|-----------|-------|
| Blast radius | 1 Redis master |
| Duration | 2 minutes |
| Expected behavior | Sentinel promotes replica; SSE reconnects |
| Recovery | Automatic (Sentinel) |

### Scenario 5: Cross-Region Latency Spike

**Objective:** Verify edge cache absorbs latency for cached endpoints.

| Parameter | Value |
|-----------|-------|
| Blast radius | Cross-region link |
| Duration | 10 minutes |
| Expected behavior | Cached responses unaffected; real-time degrades gracefully |
| Recovery | Automatic (latency returns to normal) |

### Scenario 6: Full Region Evacuation

**Objective:** End-to-end failover of all services from one region to another.

| Parameter | Value |
|-----------|-------|
| Blast radius | Entire region |
| Duration | 30 minutes |
| Expected behavior | All services operational in target region |
| Recovery | Manual (planned failback) |

## Schedule

| Frequency | Scope | Approval |
|-----------|-------|----------|
| Weekly | Single-component (Scenarios 1–5) | SRE lead |
| Monthly | Full region evacuation (Scenario 6) | VP Engineering |
| Quarterly | Multi-region combined chaos | CTO |

## Safety Controls

- All chaos experiments run in staging first
- Production chaos requires explicit approval + maintenance window
- Kill switch: `kubectl delete chaosexperiment <name>` or revert NetworkPolicy
- Blast radius limited: never chaos more than 1 region simultaneously
- Customer notification: required for production chaos > 5 min impact

## Metrics to Monitor

- Request error rate (< 1% during chaos)
- P99 latency (< 2x baseline during failover)
- Replication lag (< 60s during partition)
- Tenant routing accuracy (100% post-failover)
- SSE reconnection time (< 5s after Redis failover)
