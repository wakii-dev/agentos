# ADR 0030 — EU AI Act System Compliance Approach

> **Status:** Accepted
> **Date:** 2026-05-23
> **Deciders:** Platform Lead, Compliance Lead
> **Work Stream:** WS 3.1 (CASAN Phase 3)

## Context

The EU AI Act (Regulation 2024/1689) enters full application in August 2026. AgentOps deploys AI systems in finance (tax reconciliation, bank reconciliation, loss detection), HR (payroll anomaly, recruitment screening, performance review), and customer support — several of which fall under Annex III high-risk categories.

We need a systematic approach to classify, control, monitor, and document our AI systems for EU AI Act compliance.

## Decision

### 1. Four-Tier Risk Classifier

Implement an automated risk classification engine at `services/runtime/eu_ai_act/classifier.py` that maps workflow metadata to the EU AI Act's 4-tier risk framework:

- **Unacceptable** (Article 5): Banned practices — system blocks deployment
- **High-Risk** (Annex III): Requires full conformity assessment — 7 mandatory controls
- **Limited Risk** (Article 50): Transparency obligations — disclosure + content marking
- **Minimal Risk**: No specific obligations — voluntary codes of conduct

Classification is based on: purpose, sector, autonomy level, interaction type, and content generation flags.

### 2. High-Risk Control Mapping (Articles 9-15)

Each high-risk control maps to existing AgentOps infrastructure:

| EU AI Act Article | Control | AgentOps Implementation |
|-------------------|---------|------------------------|
| Art 9 | Risk Management | `docs/governance/risk-register.md` + quarterly review |
| Art 10 | Data Governance | 6 data standards, workflow template schemas |
| Art 11 | Technical Documentation | `scripts/generate-tech-doc.py` (Annex IV auto-gen) |
| Art 12 | Record-Keeping | `agent_observability.py` + OTel + PostgreSQL audit |
| Art 13 | Transparency | AI system cards per workflow |
| Art 14 | Human Oversight | 4-mode oversight controller + HITL approval bus |
| Art 15 | Accuracy/Robustness/Cybersecurity | OWASP + MAESTRO + security test suite |

### 3. Post-Market Monitoring Architecture

```
EventBus (RunStarted/RunFinished) → PostMarketMonitor → OTel Metrics → Grafana Dashboard
                                                      → Complaint Counter
                                                      → Incident Trigger → SeriousIncident → Report MD
```

- Subscribe to existing event_bus for automatic tracking
- Emit OpenTelemetry counters: runs, failures, complaints, incidents
- Grafana dashboard for real-time visibility
- Serious incident workflow with deadline tracking (2/10/15 days per severity)

### 4. Legal-Opinion Boundary (`[DEFERRED-HUMAN]`)

The following require human/legal action and are explicitly out of scope for automated system work:

- Formal conformity assessment by notified body (Article 43)
- EU Declaration of Conformity (Article 47)
- CE marking (Article 48)
- Communication with market surveillance authorities
- Formal bias audits for HR workflows
- Data Protection Impact Assessments (DPIA)
- Energy consumption disclosure requests to model providers

## Alternatives Considered

1. **External compliance tool (OneTrust, Credo AI):** Rejected — adds vendor dependency, doesn't integrate with our workflow engine, and we already have the infrastructure (ISO 42001 pattern).

2. **Manual-only compliance:** Rejected — doesn't scale with workflow count, error-prone, and misses the continuous monitoring requirement.

3. **Wait for final implementing acts:** Rejected — the regulation text is final; implementing acts will add detail but the core obligations are clear. Building now gives us a head start.

## Consequences

- **Positive:** Systematic, auditable EU AI Act compliance; reuses existing ISO 42001 pattern; automated monitoring reduces manual burden; AI system cards provide transparency to deployers.
- **Negative:** Maintenance burden for keeping classifier up-to-date with delegated acts; legal opinions still require human engagement; some controls are evidence-based (existence checks) rather than deep validation.
- **Risks:** Regulatory interpretation may differ from our classification logic; need legal review before formal certification claims.

## References

- EU AI Act (Regulation 2024/1689): https://eur-lex.europa.eu/eli/reg/2024/1689
- ISO 42001 pattern: `services/iso42001/`
- Risk register: `docs/governance/risk-register.md`
- Phase 2 WS 2.8 (ISO 42001 maturity): ADR 0026
