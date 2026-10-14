# Customer Zero Executive Deck — Tax Reconciliation FPTShop

> **Format:** 15-slide outline with content
> **Audience:** AIX Tổ Chiến lược, FPT Retail Finance leadership
> **Date:** 2026-05-23
> **Status:** Draft — `[DEFERRED-HUMAN]` for leadership approval

---

## Slide 1: Title

**AgentOps Customer Zero: AI-Powered Tax Reconciliation**

- FPT Retail (FPTShop) — 700+ stores
- CASAN Level 4 Governance
- Q2 2026

---

## Slide 2: The Problem

**Manual tax reconciliation is slow, error-prone, and doesn't scale**

- 5-day monthly close cycle
- 12 FTE-days per close (3 accountants × 4 days + review)
- 3.2% discrepancy rate → ₫720M/year in penalties
- 4 disconnected data sources, 6 manual touchpoints per record
- Cannot scale with 50+ new stores/year

---

## Slide 3: Cost of Inaction

**₫1.7B/year total cost of manual process**

- ₫360M direct labor
- ₫720M late-filing penalties
- ₫480M opportunity cost (accountants on reconciliation vs. analysis)
- ₫150M audit preparation
- Risk: regulatory non-compliance as store count grows

---

## Slide 4: Solution Overview

**6-agent AI pipeline with human-in-the-loop governance**

- Fetch → Transform → Reconcile → Report → Approve → Notify
- 85% auto-reconciliation target
- Human review on all matching decisions (L2 delegation)
- Full audit trail for tax authority compliance
- Template-driven rules (adaptable to regulation changes)

---

## Slide 5: CASAN Level 4 Architecture

**5-tier reference architecture fully implemented**

- T1: Foundation Model (Claude API — Haiku/Sonnet/Opus routing)
- T2: Agent Runtime (Temporal + 12 agent types)
- T3: Orchestration (PolicyEngine + DelegationLevel L0-L5)
- T4: Governance (AIMS + Responsible AI + Prompt Guardrail)
- T5: Observability (OTel + Grafana + Business Outcomes)

---

## Slide 6: Agent Pipeline Detail

**Each agent has explicit delegation level and governance controls**

| Agent | Level | Autonomy |
|-------|-------|----------|
| Fetch | L0 | Observe only — read data |
| Transform | L3 | Auto-execute — deterministic |
| Reconcile | L2 | Suggest — human decides |
| Report | L3 | Auto-execute — generate reports |
| Approval | L2 | Suggest — route exceptions |
| Notify | L3 | Auto-execute — alert stakeholders |

---

## Slide 7: KPI Dashboard

**Real-time business outcomes (Grafana `casan-outcomes.json`)**

- Operations: Runs/day, p95 latency, error rate
- Business: Records reconciled, accuracy %, time-to-close, variances found
- AI Cost: Tokens/run, $/transaction, model mix
- Data Standards: 6/6 pass (Đúng/Đủ/Sạch/Sống/Thống nhất/Dùng chung)

> Screenshot reference: `infra/grafana/dashboards/casan-outcomes.json` — 11 panels

---

## Slide 8: Governance Proof

**Enterprise-grade AI governance — not a prototype**

- ✅ OWASP Agentic Top 10: 10/10 risks mapped with controls
- ✅ CSA MAESTRO: 7-layer threat model documented
- ✅ ISO 42001: 92.9% self-assessment (13/14 clauses)
- ✅ Prompt injection: 100% block rate, 0% false positives
- ✅ Data standards: 6/6 met for tax domain
- ✅ Responsible AI: 10-item pre-production checklist enforced

---

## Slide 9: Security Deep-Dive

**100% prompt injection block rate across 5 attack categories**

- 30 adversarial test cases (direct, indirect, jailbreak, privilege escalation, memory poisoning)
- 20 benign control cases — 0% false positive
- CI gate: automated regression on every commit
- PII redaction before any LLM interaction
- Server-side system prompts (no user passthrough)

---

## Slide 10: Before/After Metrics

**Baseline targets (production validation: `[DEFERRED-TEMPORAL]`)**

| Metric | Before | After (Target) | Δ |
|--------|--------|----------------|---|
| Time-to-close | 5 days | 1.5 days | -70% |
| FTE workload | 12 days | 4 days | -67% |
| Discrepancy rate | 3.2% | <0.5% | -84% |
| Auto-reconciled | 0% | 85% | +85pp |
| Penalties | ₫720M/yr | ₫0 | -100% |

---

## Slide 11: ROI

**₫840M/year net savings — 7-month payback**

- FTE savings: ₫240M/year
- Penalty elimination: ₫648M/year
- Audit prep savings: ₫20M/year
- AI infra cost: -₫68M/year
- **Net: ₫840M/year**
- Initial investment: ₫500M → payback in 7 months
- 3-year NPV: ₫1.8B (12% discount rate)

---

## Slide 12: Expansion Roadmap

**3 domain packs in pipeline — same architecture, new verticals**

| Domain | Timeline | Business Case |
|--------|----------|---------------|
| Bank Reconciliation | Q4 2026 | 90%+ auto-match target |
| Long Châu Cash | Q4 2026 | Cash variance detection |
| Inventory Reconciliation | Q1 2027 | Shrinkage detection |

Platform capabilities: ML injection detection, OpenLineage, formal CAB (Phase 2)

---

## Slide 13: Risk Management

**8 identified risks — all mitigated to Low/Medium residual**

- Top risk: LLM hallucination → mitigated by L2 human review gate
- Prompt injection → 100% block rate (tested)
- Cost overrun → feature-to-tier routing + token budget
- Regulation change → template-driven rules
- Vendor lock-in → abstraction layer supports multi-provider

---

## Slide 14: Team & Roles

**CASAN-defined roles for sustainable operation**

- Validator Engineer (3 FTE target): golden datasets, LLM-as-judge, regression testing `[DEFERRED-HUMAN]`
- AgentOps Engineer (2 FTE target): on-call, cost optimization, chaos engineering `[DEFERRED-HUMAN]`
- BMAD Operating Model: AI-first execution, human validation
- Current: platform team (2 engineers) + domain SME (1 accountant)

---

## Slide 15: Ask / Next Steps

**Requesting leadership approval for:**

1. ✅ CASAN Phase 1 sign-off (this presentation)
2. Production deployment approval for tax reconciliation (L0 → L2 escalation plan)
3. Headcount approval: 3 Validator Engineers + 2 AgentOps Engineers `[DEFERRED-HUMAN]`
4. 4-week production data collection authorization `[DEFERRED-TEMPORAL]`
5. External publication approval (post production validation) `[DEFERRED-HUMAN]`

**Timeline:** Production data ready by Week 16 → final case study with actuals by Week 18

---

## Appendix: Slide Design Notes

- Use FPT Retail brand colors (blue primary, orange accent)
- Each slide: max 5 bullets, large font
- Include Grafana dashboard screenshot on Slide 7
- Architecture diagram on Slide 5 (5-tier visual)
- Before/after table on Slide 10 (highlight green for improvements)
- ROI waterfall chart on Slide 11
