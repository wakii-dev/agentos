# Multi-Region Cost Comparison

> **Audience:** Finance, Engineering Management
> **Last updated:** 2026-05-23
> **Related:** ADR-0039, `docs/architecture/deployment-options.html`
> **Status:** `[DEFERRED-DATA]` — Real pricing pending cloud account provisioning

## Cost Model Overview

Multi-region deployment multiplies infrastructure cost but provides:
- Regulatory compliance (avoid fines: GDPR up to 4% global revenue)
- Latency improvement (customer satisfaction + SLA)
- High availability (99.99% global vs 99.9% single-region)

## Per-Region Cost Breakdown (Estimated)

### Compute (Kubernetes)

| Component | VN (FPT Cloud) | JP (GCP) | EU (GCP) | US (GCP) |
|-----------|----------------|-----------|-----------|-----------|
| API (3 pods) | `[DEFERRED-DATA]` | `[DEFERRED-DATA]` | `[DEFERRED-DATA]` | `[DEFERRED-DATA]` |
| Worker (2 pods) | `[DEFERRED-DATA]` | `[DEFERRED-DATA]` | `[DEFERRED-DATA]` | `[DEFERRED-DATA]` |
| Temporal (3 pods) | `[DEFERRED-DATA]` | `[DEFERRED-DATA]` | `[DEFERRED-DATA]` | `[DEFERRED-DATA]` |
| Ingress controller | `[DEFERRED-DATA]` | `[DEFERRED-DATA]` | `[DEFERRED-DATA]` | `[DEFERRED-DATA]` |

### Storage

| Component | VN | JP | EU | US |
|-----------|----|----|----|----|
| Postgres (HA) | `[DEFERRED-DATA]` | `[DEFERRED-DATA]` | `[DEFERRED-DATA]` | `[DEFERRED-DATA]` |
| MinIO (100GB) | `[DEFERRED-DATA]` | `[DEFERRED-DATA]` | `[DEFERRED-DATA]` | `[DEFERRED-DATA]` |
| Redis (Sentinel) | `[DEFERRED-DATA]` | `[DEFERRED-DATA]` | `[DEFERRED-DATA]` | `[DEFERRED-DATA]` |

### Networking

| Component | Monthly Estimate |
|-----------|-----------------|
| Cross-region replication bandwidth | `[DEFERRED-DATA]` |
| CDN (Cloudflare Pro) | ~$200/zone × 4 zones |
| DNS (Cloudflare) | Included in Pro plan |
| Load balancer per region | `[DEFERRED-DATA]` |

### Total Estimated Monthly

| Scenario | Estimated Range |
|----------|----------------|
| Single region (VN only) | `[DEFERRED-DATA]` (baseline) |
| 2 regions (VN + JP) | ~1.8x baseline |
| 4 regions (VN + JP + EU + US) | ~2.5x baseline |

## Cost Optimization Strategies

1. **Right-size non-primary regions**: JP/EU/US run fewer replicas (2 vs 3)
2. **Spot/preemptible for workers**: Non-critical workloads on spot instances
3. **Reserved instances**: 1-year commit for primary region (30–40% savings)
4. **Off-peak replication**: Bandwidth-heavy sync during 02:00–06:00 local time
5. **Tiered storage**: Archive old artifacts to cold storage after 90 days
6. **CDN caching**: Reduce origin requests by 60–80% for read-heavy endpoints

## ROI Justification

| Benefit | Value |
|---------|-------|
| GDPR compliance (avoid fines) | Up to 4% global revenue |
| Latency improvement → customer retention | Est. 5–10% churn reduction |
| HA (99.99% vs 99.9%) | 52 min → 5 min downtime/year |
| Market expansion (EU/JP/US customers) | New revenue streams |

## Decision Framework

Deploy a new region when:
1. ≥ 3 customers in that geography requesting data residency
2. Revenue from region > 2x infrastructure cost
3. Regulatory requirement mandates local data storage
4. Latency from nearest region > 100ms for real-time features
