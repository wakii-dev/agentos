# Blueprint Template — CASAN 5-Tier Architecture

> **Customer:** [Tên khách hàng]
> **Target CASAN Level:** Cấp [X] → Cấp [Y]
> **Prepared by:** [SE Name], FPT IS
> **Date:** [DD/MM/YYYY]

---

## 1. Current State Summary

### 1.1 CASAN Diagnostic Results

- **Overall Score:** [X.X] / 5.0 (Cấp [N])
- **Top Gaps:** [Axis 1], [Axis 2], [Axis 3]
- **Strengths:** [Axis A], [Axis B]

### 1.2 Existing Infrastructure

| Component | Current | Target |
|-----------|---------|--------|
| Compute | [VM/Bare metal/K8s] | [K8s + auto-scale] |
| Database | [MySQL/Oracle/...] | [PostgreSQL + pgvector] |
| AI Models | [None/GPT API/...] | [Multi-model routing] |
| Orchestration | [Cron/Manual/...] | [Temporal + visual builder] |
| Observability | [Logs only/...] | [OTel full stack] |
| Auth | [Basic/LDAP/...] | [Keycloak + RBAC] |

---

## 2. Target Architecture (CASAN 5-Tier)

### Tier 1: Infrastructure & Data

```
┌─────────────────────────────────────────────────────────────┐
│  Kubernetes Cluster (kind/EKS/AKS)                          │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐      │
│  │PostgreSQL│ │  MinIO   │ │  Redis   │ │  OTel    │      │
│  │+ pgvector│ │(artifacts)│ │(cache)   │ │Collector │      │
│  └──────────┘ └──────────┘ └──────────┘ └──────────┘      │
│  ┌──────────┐ ┌──────────┐ ┌──────────────────────┐       │
│  │ Keycloak │ │ Temporal │ │ Grafana + Prometheus │       │
│  │  (Auth)  │ │(Workflow)│ │   (Observability)    │       │
│  └──────────┘ └──────────┘ └──────────────────────┘       │
└─────────────────────────────────────────────────────────────┘
```

### Tier 2: AI Agents & Tools

- **Agent Registry:** Capability-based resolution, health monitoring
- **Model Router:** Cost-optimized (haiku/sonnet/opus per role)
- **Multi-agent Patterns:** Planner/Executor/Critic, Debate
- **Tool Framework:** Sandboxed execution, permission control
- **Memory System:** Short-term + long-term, TTL, poisoning detection
- **Knowledge Layer:** RAG + citation tracking + freshness monitoring

### Tier 3: Orchestration & Workflows

- **Workflow Engine:** Temporal-based durable execution
- **Visual Builder:** Drag-drop + NL copilot
- **Scheduling:** Cron + event-trigger + dependency DAG
- **HITL Gates:** Risk-based approval, delegation levels L0-L5
- **Error Handling:** Saga compensation, DLQ, auto-incident

### Tier 4: Governance & Compliance

- **Policy Engine:** Policy-as-code (DSL), auto-enforcement
- **AI Delegation:** L0-L5 with automatic classification
- **Risk Register:** Dynamic, auto-assessment, mitigation tracking
- **Compliance:** ISO 42001, OWASP Agentic, CSA MAESTRO mapped
- **Security:** Prompt injection defense, output validation, redaction
- **Audit:** Full trail, evidence export <5 min, internal drills

### Tier 5: Business Outcomes & KPI

- **KPI Dashboard:** Real-time business metrics (ROI, accuracy, time)
- **SLA Management:** Per-service SLA with monitoring + alerting
- **Service Catalog:** Self-running services (SKU) with pricing
- **Customer Satisfaction:** Continuous feedback + improvement loop

---

## 3. Implementation Roadmap

### Phase 1: Foundation (Month 1-3)

| Week | Deliverable | Owner |
|------|-------------|-------|
| 1-2 | Environment setup (K8s + infra) | FPT DevOps |
| 3-4 | Data integration (sources → pipeline) | FPT + Customer |
| 5-6 | First workflow (pilot use case) | FPT AI |
| 7-8 | Testing + validation | Joint team |
| 9-10 | UAT + training | Joint team |
| 11-12 | Go-live + stabilization | FPT Ops |

### Phase 2: Scale (Month 4-6)

- Add 2-3 more use cases
- Implement governance layer
- Train customer team
- Achieve CASAN Cấp [X+1]

### Phase 3: Optimize (Month 7-12)

- Full service catalog
- Self-service capabilities
- Continuous improvement
- Target CASAN Cấp [Y]

---

## 4. Resource Plan

| Role | FPT | Customer | Duration |
|------|-----|----------|----------|
| Solution Architect | 1 | 0.5 | Full project |
| AI Engineer | 2 | 1 | Phase 1-2 |
| DevOps Engineer | 1 | 0.5 | Phase 1 |
| Domain Expert | 0.5 | 2 | Full project |
| Project Manager | 1 | 1 | Full project |

---

## 5. Success Criteria

| Metric | Target | Measurement |
|--------|--------|-------------|
| CASAN Score | ≥ [Y.0] | Re-assessment at Phase end |
| Pilot ROI | ≥ [X]× | ROI calculator |
| Automation rate | ≥ [X]% | Platform metrics |
| SLA compliance | ≥ 99% | OTel dashboard |
| User adoption | ≥ 80% | Usage analytics |

---

## 6. Risk Mitigation

| Risk | Probability | Impact | Mitigation |
|------|-------------|--------|------------|
| Data quality issues | Medium | High | Data quality assessment in Week 1-2 |
| Integration complexity | Medium | Medium | API-first approach, mock services |
| Change resistance | High | Medium | Champion program, early wins |
| Vendor lock-in | Low | High | Open standards, portable architecture |

---

*This blueprint is a living document — updated after each phase gate review*
