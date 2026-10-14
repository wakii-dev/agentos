# ADR-0039: Multi-Region Deployment Architecture

**Status:** Accepted
**Date:** 2026-05-23
**Deciders:** AgentOps Engineering, CAIXO
**WS:** 4.1

## Context

AgentOps must serve customers across multiple geographies with data-residency compliance, low latency, and high availability. Phase 3 established the sovereign AI stack with 5 deployment options; Phase 4 operationalizes multi-region with active infrastructure.

## Decision

Deploy AgentOps across 4 regions with VN as primary:

| Region | Code | Purpose | Data Residency | Latency Target | Regulatory Fit |
|--------|------|---------|----------------|----------------|----------------|
| Vietnam (HCM) | `vn` | Primary — all VN customers, FPT internal | Vietnam Cybersecurity Law (Luật 24/2018), NHNN Circular 09 | < 10ms intra-VN | VN mandatory residency |
| Japan (Tokyo) | `jp` | Asia-Pacific expansion, low-latency for JP/KR/TW customers | APPI (Japan), PDPA (Singapore via edge) | < 30ms Asia | APPI, PDPA |
| EU (Frankfurt) | `eu` | European customers, GDPR compliance | GDPR Art. 44+, EU AI Act | < 20ms EU | GDPR, EU AI Act, NIS2 |
| US (Virginia) | `us` | Optional — US enterprise customers | CCPA, SOC2, HIPAA (with BAA) | < 20ms US | CCPA, HIPAA, FedRAMP (future) |

### Architecture Principles

1. **Active-passive with warm standby**: VN is primary; JP/EU/US are warm standbys that can be promoted.
2. **Data never leaves region** unless tenant explicitly opts in to cross-region replication.
3. **Postgres streaming replication** for read replicas; async to cross-region standbys.
4. **MinIO bucket replication** per-region with server-side encryption using regional KMS.
5. **Temporal per-region namespace** with global visibility (no cross-region workflow execution).
6. **Redis Sentinel per-region** for SSE pub/sub; no cross-region Redis traffic.
7. **Edge caching (CDN)** for static assets and read-heavy API responses.
8. **Tenant-region binding**: each tenant is pinned to a region; migration requires explicit request.

### Expected Workloads per Region

- **VN**: 80% of traffic (FPT Shop, Long Châu, FPT internal, VN enterprise)
- **JP**: 10% (Asia-Pacific expansion customers)
- **EU**: 7% (European compliance-sensitive customers)
- **US**: 3% (US enterprise, optional)

### Failover Strategy

- DNS-based failover (Route53 / Cloudflare) with health checks per region.
- Automated failover for VN→JP (< 5 min RTO); manual approval for cross-continent.
- RPO: < 1 min (async replication lag target).

## Consequences

- Increased infrastructure cost (~2.5x single-region for 4 regions).
- Operational complexity: per-region monitoring, per-region on-call rotation.
- Compliance benefit: can serve any jurisdiction without data-residency violation.
- Latency improvement: < 30ms for 95% of global users.

## References

- `docs/architecture/deployment-options.html` (Phase 3 ws-3.6)
- `docs/architecture/sovereign-ai-stack.html`
- Vietnam Cybersecurity Law (Luật 24/2018/QH14)
- GDPR Articles 44–49 (international transfers)
- Japan APPI (Act on Protection of Personal Information)
- Singapore PDPA (Personal Data Protection Act 2012)
