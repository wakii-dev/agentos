# AI Policy — AgentOps Platform (FPT Retail Finance)

> **Document ID:** AIMS-POL-001
> **Version:** 2.0 (Phase 2 — multi-tenant + customer pilot)
> **Owner:** AI Governance Board
> **Last Reviewed:** 2026-05-23
> **Classification:** Internal
> **Framework:** ISO/IEC 42001:2023 — AI Management System (AIMS)

---

## 1. Scope

This policy governs all AI systems deployed within the AgentOps platform, including:

- Foundation model integrations (Anthropic Claude API)
- Multi-agent workflow orchestration (12 agent types across 6 delegation levels)
- AI-assisted financial reconciliation, narrative generation, and approval workflows
- Browser automation agents operating on external portals
- Evaluation and observability systems for AI quality assurance

**Out of scope:** General IT systems without AI components; third-party SaaS tools used for non-AI purposes.

## 2. Principles

| # | Principle | Description |
|---|-----------|-------------|
| P1 | **Human Oversight** | AI systems at Delegation Level L3+ require human approval gates (per CASAN WS 1.5). No fully autonomous financial decisions without governance guardrails. |
| P2 | **Transparency** | All AI invocations are audited (`ai_invocations` table). System prompts are platform-defined, not user-modifiable. Redaction is applied before model interaction. |
| P3 | **Fairness & Non-discrimination** | AI outputs are validated against domain-specific ground truth. No demographic profiling or discriminatory decision-making. |
| P4 | **Privacy by Design** | PII is redacted before LLM calls (Redactor + Presidio NER). TokenMap TTL 30 min ensures ephemeral context. GDPR/PDPA alignment. |
| P5 | **Security** | OWASP Agentic Top 10 mapped (WS 1.1). CSA MAESTRO 7-layer threat model applied (WS 1.2). Prompt injection guardrails enforced. |
| P6 | **Accountability** | Every agent type has an `accountable_role` in policy DSL. DelegationLevel explicitly assigns human responsibility boundaries. |
| P7 | **Reliability** | Circuit breaker patterns, model tier routing, graceful degradation to deterministic fallbacks when LLM unavailable. |
| P8 | **Continuous Improvement** | CASAN 5-level maturity model drives iterative improvement. Outcome KPIs tracked (WS 1.6). |

## 3. Accountability Structure

| Role | Responsibility |
|------|---------------|
| AI Governance Board | Policy approval, risk acceptance, audit oversight |
| Security & Compliance Lead | OWASP/MAESTRO mapping, incident response, vulnerability management |
| Platform Engineering Lead | Technical controls implementation, CI gates, deployment security |
| Validator Engineers | Golden dataset curation, LLM-as-judge evaluation, quality gates |
| AgentOps Engineers | Runtime monitoring, cost optimization, SLA enforcement |
| Domain Owners (Finance) | Business rule validation, data standards compliance, outcome KPIs |

## 4. Oversight Mechanisms

### 4.1 Delegation Levels (CASAN WS 1.5)

- **L0 (Observe):** AI summarizes; no action taken. Human reviews all output.
- **L1 (Draft):** AI generates drafts; human reviews and approves every item.
- **L2 (Suggest):** AI recommends actions; human decides and executes.
- **L3 (Auto-execute low-risk):** AI executes with pre-defined guardrails. Human notified post-hoc. Requires Responsible AI Checklist completion.
- **L4 (Workflow with guardrails):** AI operates multi-step workflows. Governance agent enforces policy. Human escalation on anomaly.
- **L5 (Fully autonomous):** Not active for finance domain (CASAN deferral).

### 4.2 Pre-Production Gates

- Responsible AI Checklist (10 items) mandatory for L3+ workflows before deployment
- Policy engine evaluates every agent action (deny/escalate/allow)
- `action` type agents default to `requires_approval: true` + `dry_run_default: true`

### 4.3 Runtime Monitoring

- All AI invocations recorded with model, tokens, latency, redaction state
- OTel GenAI semantic conventions for distributed tracing
- Cost tracking per feature tier (light/standard/heavy)
- Anomaly detection via Grafana alerting (CASAN Outcomes dashboard)

## 5. Risk Approach

Risk management follows a layered approach:

1. **Identification:** CSA MAESTRO 7-layer threat model (see `docs/security/maestro-threat-model.md`)
2. **Assessment:** Risk Register with likelihood × impact scoring (see `docs/governance/risk-register.md`)
3. **Treatment:** Controls mapped to ISO 42001 Annex A (see `docs/governance/statement-of-applicability.md`)
4. **Monitoring:** CASAN self-assessment tool (`scripts/casan-assess.py`) + outcome KPIs
5. **Review:** Quarterly risk register review; incident-triggered ad-hoc review

### 5.1 Risk Appetite

- **Zero tolerance:** PII leakage to LLM, unauthorized financial transactions, prompt injection leading to data exfiltration
- **Low tolerance:** Model hallucinations in financial narratives (must be grounded), agent privilege escalation
- **Managed tolerance:** Cost overruns (budget alerts), latency degradation (circuit breaker), model version drift

## 6. References

- CASAN Framework (FPT Retail fractal): `docs/architecture/agentops-casan-roadmap-to-level-5.html`
- OWASP Agentic Top 10 Mapping: `docs/security/owasp-agentic-mapping.md`
- CSA MAESTRO Threat Model: `docs/security/maestro-threat-model.md`
- ISO/IEC 42001:2023 Statement of Applicability: `docs/governance/statement-of-applicability.md`
- Risk Register: `docs/governance/risk-register.md`
- Responsible AI Checklist: `docs/governance/responsible-ai-checklist.md`

## 7. Multi-Tenant & Customer Pilot Policies (Phase 2)

### 7.1 Tenant Isolation

- Each tenant operates in isolated data context (per-tenant config, secrets, cost accounting)
- Cross-tenant data access is technically prevented and audit-logged
- Tenant onboarding/offboarding follows GDPR-compliant lifecycle (`scripts/tenant_onboard.py`)

### 7.2 Customer Pilot Governance

- Pilot scope strictly bounded by signed agreement (no scope creep without formal change request)
- Customer data processed only within agreed workflow templates
- Pilot outcomes measured against pre-defined KPIs (not open-ended exploration)
- Exit criteria defined before pilot start; automatic wind-down if not met

### 7.3 Knowledge Layer Privacy

- Customer documents ingested into tenant-isolated vector store namespace
- Redactor applied before embedding (PII never stored in vector form)
- Knowledge freshness monitoring prevents stale data serving
- Customer can request full data deletion (GDPR Article 17 compliance)

## 8. Review & Update

This policy is reviewed:
- **Annually** as part of AIMS management review
- **On material change** to AI capabilities (new agent types, new model integrations)
- **Post-incident** when AI-related security or safety events occur

---

*Approved by: AI Governance Board*
*Next review: 2026-11-23*
