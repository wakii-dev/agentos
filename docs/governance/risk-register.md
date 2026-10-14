# Risk Register — AgentOps AI Management System

> **Document ID:** AIMS-RISK-001
> **Version:** 2.0 (Phase 2 update)
> **Owner:** Security & Compliance Lead
> **Last Reviewed:** 2026-05-23
> **Review Cadence:** Quarterly + post-incident

---

## Risk Scoring

- **Likelihood:** 1 (Rare) — 2 (Unlikely) — 3 (Possible) — 4 (Likely) — 5 (Almost Certain)
- **Impact:** 1 (Negligible) — 2 (Minor) — 3 (Moderate) — 4 (Major) — 5 (Catastrophic)
- **Residual = Likelihood × Impact** after controls applied

---

## Register

| ID | Risk | Source | Likelihood | Impact | Residual | Owner | Controls | Last Reviewed |
|----|------|--------|-----------|--------|----------|-------|----------|---------------|
| R001 | Prompt injection hijacks model behavior (direct/indirect) | MAESTRO L1 T1.6, OWASP §7 | 3 | 5 | 15 | Security Lead | Server-side prompts, Redactor, prompt_guardrail.py, adversarial test suite (WS 1.4) | 2026-05-23 |
| R002 | Agent privilege escalation beyond declared DelegationLevel | MAESTRO L3 T3.6, OWASP §5 | 3 | 4 | 12 | Platform Lead | DelegationLevel enum, PolicyEngine deny/escalate, requires_approval on L3+ | 2026-05-23 |
| R003 | PII leakage through redactor bypass (encoding tricks) | MAESTRO L6 T6.4, OWASP §8 | 2 | 5 | 10 | Security Lead | Redactor + Presidio NER, TokenMap TTL 30min, adversarial corpus encoding tests | 2026-05-23 |
| R004 | Memory poisoning via tampered template configs | MAESTRO L2 T2.2, OWASP §3 | 2 | 4 | 8 | Platform Lead | Stateless agents, parameterized queries, content integrity hash (planned) | 2026-05-23 |
| R005 | Container escape from browser worker pod | MAESTRO L4 T4.6 | 1 | 5 | 5 | Platform Lead | readOnlyRootFilesystem, runAsNonRoot, isolated pod, Temporal timeout | 2026-05-23 |
| R006 | Poisoned data from external portals (indirect injection) | MAESTRO L7 T7.2, OWASP §6 | 3 | 4 | 12 | Security Lead | Browser worker isolation, approval gates, URL allowlist (planned) | 2026-05-23 |
| R007 | Missing telemetry for critical AI operations | MAESTRO L5 T5.3 | 3 | 3 | 9 | Platform Lead | OTel traces, ai_invocations audit table, non-fatal audit (warn+continue) | 2026-05-23 |
| R008 | Agent identity abuse / impersonation within workflow | MAESTRO L3 T3.1, OWASP §2 | 2 | 4 | 8 | Security Lead | Closed-set RBAC, immutable AgentSpec, display name validation, agent JWT (planned) | 2026-05-23 |
| R009 | Data tampering in financial reconciliation results | MAESTRO L2 T2.2 | 2 | 5 | 10 | Domain Owner | Parameterized queries, soft-delete audit trail, TIMESTAMPTZ, 6 data standards gate | 2026-05-23 |
| R010 | Cost explosion from uncontrolled LLM token consumption | MAESTRO L5 T5.5 | 3 | 3 | 9 | Platform Lead | Per-feature model tier routing, circuit breaker, cost KPI dashboard (WS 1.6) | 2026-05-23 |
| R011 | Cascading hallucinations in multi-agent workflows | OWASP §4 | 3 | 4 | 12 | Validator Lead | Grounding eval harness, reconcile agent cross-check, confidence scoring (planned) | 2026-05-23 |
| R012 | Supply chain compromise via poisoned base images | MAESTRO L4 T4.1, OWASP §6 | 2 | 4 | 8 | Platform Lead | Pinned Helm charts, pinned base images, SBOM (planned) | 2026-05-23 |

---

## Risk Heat Map

```
              Impact 1    Impact 2    Impact 3    Impact 4    Impact 5
Likelihood 5 │           │           │           │           │           │
Likelihood 4 │           │           │           │           │           │
Likelihood 3 │           │           │ R007,R010 │ R002,R006,│ R001      │
             │           │           │           │ R011      │           │
Likelihood 2 │           │           │           │ R004,R008,│ R003,R009 │
             │           │           │           │ R012      │           │
Likelihood 1 │           │           │           │           │ R005      │
```

## Treatment Priority

1. **Critical (Residual ≥ 15):** R001 — Active mitigation via WS 1.4 prompt injection test suite
2. **High (Residual 10–14):** R002, R003, R006, R009, R011 — Controls in place + planned enhancements
3. **Medium (Residual 6–9):** R004, R007, R008, R010, R012 — Monitored with existing controls
4. **Low (Residual ≤ 5):** R005 — Accepted with current isolation controls

## Review History

| Date | Reviewer | Changes |
|------|----------|---------|
| 2026-05-23 | CASAN Phase 1 WS 1.3 | Initial register created from MAESTRO heat map + OWASP mapping |
| 2026-05-23 | CASAN Phase 2 WS 2.8 | v2: Added R013–R016 (multi-tenant, KB, multi-agent, pilot risks) |

## Phase 2 Risks (Added v2)

| ID | Risk | Source | Likelihood | Impact | Residual | Owner | Controls | Last Reviewed |
|----|------|--------|-----------|--------|----------|-------|----------|---------------|
| R013 | Cross-tenant data leakage via shared vector store | Multi-tenant architecture | 2 | 5 | 10 | Platform Lead | Per-tenant namespace isolation, tenant_id filter on all queries, cross-tenant leak tests (15 tests) | 2026-05-23 |
| R014 | Prompt injection via knowledge base documents | RAG pipeline | 3 | 4 | 12 | Security Lead | Redactor pre-embedding, input sanitization, citation-only retrieval (no raw doc execution) | 2026-05-23 |
| R015 | Multi-agent cost runaway (recursive loops) | Multi-agent patterns | 3 | 3 | 9 | Platform Lead | Model router cost caps, circuit breaker per-agent, budget alerts, max-iteration limits | 2026-05-23 |
| R016 | Customer pilot scope creep (unbounded AI usage) | Customer engagement | 2 | 3 | 6 | Domain Owner | Pilot agreement with fixed scope, template-only execution, usage metering, auto-wind-down | 2026-05-23 |

## Phase 3 Risks (Added v3 — Per-Vertical NIST Profiles)

| ID | Risk | Source | Likelihood | Impact | Residual | Owner | Controls | Last Reviewed |
|----|------|--------|-----------|--------|----------|-------|----------|---------------|
| R017 | Incorrect tax classification leading to regulatory penalties | Finance vertical, NIST Finance Profile MAP-2 | 3 | 4 | 12 | Finance Domain Owner | Human approval for all tax submissions; confidence threshold 99.5%; eval harness monthly | 2026-05-23 |
| R018 | Bank transaction miscategorization affecting P&L accuracy | Finance vertical, NIST Finance Profile MAP-2 | 3 | 3 | 9 | Finance Domain Owner | Reconciliation agent cross-check; monthly human audit sample; concept drift monitoring | 2026-05-23 |
| R019 | Fraudulent invoice approval via AI manipulation | Finance vertical, NIST Finance Profile MAP-2 | 2 | 5 | 10 | Finance Domain Owner | Multi-agent validation; amount thresholds (>100M VND → human); supplier allowlist | 2026-05-23 |
| R020 | Algorithmic bias in recruitment screening (gender, age, ethnicity) | HR vertical, NIST HR Profile MAP-2 | 3 | 5 | 15 | HR Domain Owner | Bias audit quarterly; protected attribute exclusion; 4/5ths rule monitoring; independent audit annual | 2026-05-23 |
| R021 | PII leakage of employee data through AI processing | HR vertical, NIST HR Profile MAP-2 | 2 | 5 | 10 | Security Lead | Redactor, per-tenant isolation, data minimization, access logging, DPIA | 2026-05-23 |
| R022 | Customer frustration and churn from poor AI interactions | CSKH vertical, NIST CSKH Profile MAP-2 | 4 | 2 | 8 | CSKH Domain Owner | Max 2 AI turns before human; sentiment detection; easy escalation; CSAT monitoring weekly | 2026-05-23 |
