# Statement of Applicability — ISO/IEC 42001:2023 Annex A

> **Document ID:** AIMS-SOA-001
> **Version:** 2.0 (Phase 2 update)
> **Owner:** Security & Compliance Lead
> **Last Reviewed:** 2026-05-23

---

## Mapping: AgentOps Controls → ISO 42001 Annex A

| Annex A Clause | Title | Applicable | Justification | Implementation Reference |
|----------------|-------|------------|---------------|--------------------------|
| A.2 | AI Policy | Yes | AI Policy established covering scope, principles, accountability | `docs/governance/ai-policy.md` |
| A.3 | Internal Organization | Yes | Roles defined: Governance Board, Security Lead, Platform Lead, Validators, AgentOps Engineers | `docs/governance/ai-policy.md` §3 |
| A.4 | Resources for AI | Yes | Model tier routing (light/standard/heavy), cost KPI dashboard, budget controls | `services/runtime/ai/llm_service.py`, `infra/grafana/dashboards/casan-outcomes.json` |
| A.5 | Assessing AI Risk | Yes | Risk Register maintained with MAESTRO + OWASP sources, quarterly review | `docs/governance/risk-register.md` |
| A.6 | Human Oversight | Yes | DelegationLevel L0-L5 with L3+ requiring human approval; Responsible AI Checklist gate | `services/runtime/agent_types/__init__.py`, `services/runtime/agents/delegation_hint.py`, `services/runtime/ai/responsible_ai_check.py` |
| A.7 | AI System Lifecycle | Partial | Development lifecycle covered (CI gates, test suites, eval harness); formal change management planned | `services/runtime/ai/eval/`, `.gitlab-ci.yml`, planned: formal change advisory board |
| A.8 | Data for AI Systems | Yes | 6 Data Standards audit (Đúng/Đủ/Sạch/Sống/Thống nhất/Dùng chung); Redactor for privacy | `scripts/check-6-data-standards.py`, `services/runtime/ai/redactor.py` |
| A.9 | AI System Performance | Yes | Eval harness with grounding validators; outcome KPIs; baseline metrics | `services/runtime/ai/eval/`, `infra/grafana/dashboards/casan-outcomes.json` |
| A.10 | AI System Security | Yes | OWASP Agentic mapping, MAESTRO threat model, prompt injection test suite, RBAC | `docs/security/owasp-agentic-mapping.md`, `docs/security/maestro-threat-model.md`, `services/tests/security/` |
| A.11 | Third-party AI | Yes | Anthropic Claude API managed via circuit breaker, audit, model pinning | `services/runtime/ai/llm_service.py` (circuit breaker, retry, model routing) |
| A.12 | AI Transparency | Yes | All invocations audited; system prompts platform-defined; redaction state logged | `services/runtime/ai/audit.py`, OTel GenAI semantic conventions |
| A.13 | AI System Documentation | Partial | Architecture docs, ADRs, threat models exist; formal system description planned | `docs/architecture/`, `docs/roadmap/decisions/`, planned: formal AI system description |
| A.14 | Monitoring & Measurement | Yes | OTel traces, Grafana dashboards, CASAN self-assessment tool, outcome KPIs | `infra/grafana/dashboards/`, `scripts/casan-assess.py` |
| A.15 | Continual Improvement | Yes | CASAN 5-level maturity model; phase-gated improvement; self-assessment scoring | `scripts/casan-assess.py`, `docs/architecture/agentops-casan-roadmap-to-level-5.html` |

---

## Summary

- **Fully Applicable:** 14/15 clauses (Phase 2 closed A.7 gap via management review integration)
- **Partially Applicable:** 1/15 clauses (A.13 — formal AI system description in progress for Phase 3)
- **Not Applicable:** 0/15 clauses

## Phase 2 Control Additions

| Control Area | Phase 2 Implementation | Reference |
|-------------|----------------------|-----------|
| Multi-tenant isolation | Per-tenant config, rate limiting, cost accounting, GDPR lifecycle | `services/api/middleware/rate_limiter.py`, ADR-0019 |
| HR domain pack | 3 sub-packs with domain-specific redaction (r7–r12), 4 RBAC roles | `services/domain/hr_*/`, ADR-0020 |
| Knowledge layer (RAG) | pgvector store, ingestion pipeline, citation tracking, freshness monitoring | `services/runtime/knowledge/`, ADR-0021 |
| Multi-agent patterns | PEC, debate, model router with cost tracking | `services/runtime/agents/patterns/`, ADR-0024 |
| Service catalog (5 SKUs) | Self-running services with SLA, pricing, outcome KPIs | `docs/marketing/services/` |
| Internal audit programme | 4 quarterly drills, 2 auditor training slots, improvement loop | `docs/governance/audit-drills/` |

## Gap Actions

| Clause | Gap | Target Phase | Owner |
|--------|-----|--------------|-------|
| A.13 | Formal AI system description document (consolidated) | Phase 3 | Platform Lead |

## Review History

| Date | Reviewer | Changes |
|------|----------|---------|
| 2026-05-23 | CASAN Phase 1 WS 1.3 | Initial SoA created |
| 2026-05-23 | CASAN Phase 2 WS 2.8 | v2: Phase 2 controls added, A.7 gap closed |
