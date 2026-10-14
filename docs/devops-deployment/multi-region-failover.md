# Multi-Region Failover Runbook

> **Audience:** SRE / On-call Engineers
> **Last updated:** 2026-05-23
> **Related:** ADR-0039, `scripts/failover-test.sh`, `scripts/failover-execute.sh`

## Overview

This runbook covers failover procedures between AgentOps regions (VN, JP, EU, US).

## Pre-requisites

- kubectl access to both source and target region clusters
- Cloudflare API token with DNS edit permissions
- PostgreSQL superuser access on target standby
- Verified replication lag < 60s before initiating

## Failover Types

| Type | Trigger | RTO | RPO | Approval |
|------|---------|-----|-----|----------|
| Planned (maintenance) | Scheduled | < 5 min | 0 (sync drain) | Change board |
| Unplanned (region down) | Alert | < 5 min | < 1 min | On-call lead |
| Cross-continent | Region unreachable | < 15 min | < 5 min | VP Engineering |

## Procedure: Planned Failover

1. **Announce** maintenance window (24h notice minimum)
2. **Dry-run**: `bash scripts/failover-test.sh --from <src> --to <dst> --dry-run`
3. **Drain**: Set source region to maintenance mode
4. **Wait**: 30s for in-flight requests to complete
5. **Promote**: Execute `bash scripts/failover-execute.sh --from <src> --to <dst> --confirm`
6. **Verify**: Health check on target region
7. **DNS**: Update Cloudflare routing (automatic via script)
8. **Monitor**: Watch dashboards for 30 min post-failover

## Procedure: Unplanned Failover

1. **Detect**: Alert fires (health check fails 3 consecutive times)
2. **Assess**: Confirm region is truly down (not transient)
3. **Decide**: On-call lead approves failover target
4. **Execute**: `bash scripts/failover-execute.sh --from <src> --to <dst> --confirm`
5. **Verify**: Health check + tenant routing
6. **Communicate**: Notify affected customers via status page
7. **Post-mortem**: Schedule within 48h

## Rollback

1. Once source region recovers, it becomes a standby
2. Reconfigure replication: new primary → old primary (now standby)
3. Plan reverse failover during next maintenance window
4. Never rush rollback — stable on target is better than flapping

## Monitoring During Failover

- [ ] Replication lag dashboard (Grafana)
- [ ] DNS propagation check (dig + whatsmydns.net)
- [ ] Error rate on target region (< 1% threshold)
- [ ] Tenant routing verification (spot-check 3 tenants)

## Escalation

| Condition | Action |
|-----------|--------|
| Failover takes > 15 min | Escalate to VP Engineering |
| Data loss detected | Escalate to CTO + initiate incident |
| Multiple regions down | Activate disaster recovery plan |
