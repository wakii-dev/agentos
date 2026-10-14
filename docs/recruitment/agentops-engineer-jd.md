# AgentOps Engineer — Job Description

> **Document ID:** CASAN-HR-002
> **Version:** 1.0
> **Created:** 2026-05-23
> **Owner:** Engineering Manager
> **Status:** `[DEFERRED-HUMAN]` — Hiring blocked pending HR action

---

## Role Summary

AgentOps Engineers own the reliability, observability, and cost-efficiency of the AI agent platform. They operate the production Kubernetes cluster, respond to incidents, maintain monitoring dashboards, and drive chaos engineering practices. Reports to Engineering Manager; partners with Validator Engineers.

## Team Composition

| Level | Headcount | Experience |
|-------|-----------|------------|
| Senior | 1 | 5+ years |
| Mid | 1 | 3–5 years |
| **Total** | **2 FTE** | |

---

## Senior AgentOps Engineer (5+ years)

### Responsibilities
- Own production reliability: SLA ≥99.0%, incident response, postmortems
- Design and maintain observability stack (OpenTelemetry, Prometheus, Grafana)
- Lead on-call rotation; define escalation paths and runbooks
- Implement cost tracking and anomaly detection for AI token spend
- Drive chaos engineering program (hypothesis-driven failure injection)
- Architect deployment pipelines (Helm, GitOps, canary/blue-green)
- Partner with Validator team on deploy gates (golden dataset pass = ship)
- Capacity planning and infrastructure cost optimization

### Must-Haves
- Kubernetes administration (production clusters, Helm, operators)
- OpenTelemetry instrumentation (traces, metrics, logs)
- Prometheus + Grafana (PromQL, alerting rules, dashboard design)
- Python proficiency (FastAPI, async, Temporal workflows)
- Incident response leadership (P0/P1 management, blameless postmortems)
- Anomaly detection basics (statistical thresholds, z-score)
- Cost tracking for cloud + LLM API spend
- CI/CD pipeline design (GitLab CI, Jenkins, ArgoCD)

### Nice-to-Haves
- Temporal workflow engine operations
- Chaos engineering tools (Chaos Mesh, Litmus, custom)
- FinOps certification or experience
- SRE book practices (error budgets, SLO/SLI)
- MinIO / S3 operations
- Keycloak / OIDC administration

### Deliverables Expected
- On-call runbook maintenance (quarterly refresh)
- Cost tracking dashboard (real-time token spend visibility)
- Incident postmortem reports (within 48h of P0/P1)
- Chaos engineering experiments (monthly cadence)
- SLA reporting (weekly to EM, monthly to CAIXO)
- Deploy pipeline improvements (target: <5min CI-to-prod)

---

## Mid AgentOps Engineer (3–5 years)

### Responsibilities
- Participate in on-call rotation (week-on/week-off with Senior)
- Maintain and extend Grafana dashboards and alerting rules
- Implement monitoring for new agent types and domain packs
- Execute chaos engineering experiments per playbook
- Respond to P2/P3 incidents; escalate P0/P1 to Senior
- Automate operational tasks (scaling, log rotation, backup verification)
- Support Validator team with eval pipeline infrastructure

### Must-Haves
- Kubernetes basics (deployments, services, debugging pods)
- Prometheus/Grafana (dashboard creation, basic PromQL)
- Python (scripting, FastAPI basics)
- Linux administration and troubleshooting
- Incident response participation (not necessarily leadership)
- Basic understanding of LLM APIs and token economics

### Nice-to-Haves
- Helm chart development
- Temporal workflow debugging
- OpenTelemetry SDK usage
- Docker optimization (multi-stage builds, layer caching)
- PostgreSQL operations (vacuuming, index tuning, replication)

### Growth Path
- Mid → Senior: Lead on-call rotation, own chaos engineering program, drive cost optimization initiative

### Deliverables Expected
- Dashboard maintenance (new panels for new features within 1 sprint)
- Alert tuning (reduce noise, <5% false-positive alert rate)
- Chaos experiment execution (per Senior's design)
- Operational automation scripts
- Incident response (P2/P3 first-responder)

---

## Compensation

`[HR FILL]` — Benchmark against: SRE, Platform Engineer, DevOps Engineer roles in Vietnam market.

## Reporting Structure

```
Engineering Manager
└── Senior AgentOps Engineer
    └── Mid AgentOps Engineer
```

**Cross-functional partners:** Validator Engineers, Domain Pack Owners, Security & Compliance Lead.

## Hiring Status

`[DEFERRED-HUMAN]` — 2 FTE (1 Senior + 1 Mid). Artifacts ready for HR to begin sourcing.
