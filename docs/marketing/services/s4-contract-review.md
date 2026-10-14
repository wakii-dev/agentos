# S4: Contract Review — AI-Assisted NDA/MSA Review with Redlining

> **Service ID:** AGENTOPS-S4
> **Version:** 1.0
> **Category:** Legal Operations
> **Status:** New (reuses knowledge layer + redactor + multi-agent debate pattern)

---

## Target Customer Profile

- **Industry:** Any enterprise with significant contract volume (retail, manufacturing, services, tech)
- **Size:** Processing 50+ contracts/month
- **Pain:** Legal review bottleneck (2–5 days per contract), inconsistent clause interpretation, missed risk clauses
- **Buyer:** General Counsel, Head of Legal, Procurement Director
- **User:** Legal team, procurement officers, contract managers

## Problem Statement

Vietnamese enterprises negotiate hundreds of contracts annually — NDAs, MSAs, vendor agreements, lease contracts, employment agreements. Each requires legal review for risk clauses, compliance with company standards, and consistency with existing agreements. Legal teams are bottlenecked: average review takes 2–5 business days, creating deal delays and sometimes leading to contracts being signed without proper review.

Key challenges:
- Inconsistent review quality (depends on individual lawyer's experience)
- No institutional memory of past negotiation positions
- Difficulty tracking clause deviations across contract portfolio
- Vietnamese + English bilingual contracts add complexity

## AgentOps Solution Architecture

```
┌─────────────────────────────────────────────────────┐
│  Contract Intake (Upload, Email, CLM integration)    │
└──────────────────────┬──────────────────────────────┘
                       ▼
┌─────────────────────────────────────────────────────┐
│  Classification & Extraction Agent                   │
│  • Contract type detection (NDA, MSA, SLA, etc.)     │
│  • Key clause extraction (term, liability, IP, etc.) │
│  • Party identification & role assignment            │
└──────────────────────┬──────────────────────────────┘
                       ▼
┌─────────────────────────────────────────────────────┐
│  Review Agent (Multi-agent Debate Pattern)           │
│  • Risk Assessor: flags high-risk clauses            │
│  • Compliance Checker: vs. company playbook          │
│  • Precedent Searcher: similar clauses in KB         │
│  • Debate: agents discuss ambiguous clauses          │
└──────────────────────┬──────────────────────────────┘
                       ▼
┌─────────────────────────────────────────────────────┐
│  Redlining Agent                                     │
│  • Generate suggested edits (tracked changes)        │
│  • Provide rationale for each suggestion             │
│  • Alternative clause language from playbook         │
│  • Vietnamese/English bilingual suggestions          │
└──────────────────────┬──────────────────────────────┘
                       ▼
┌─────────────────────────────────────────────────────┐
│  Legal Review (Human-in-the-Loop)                    │
│  • Lawyer reviews AI suggestions                     │
│  • Accept/reject/modify redlines                     │
│  • Final approval with audit trail                   │
│  • Feedback loop improves future reviews             │
└─────────────────────────────────────────────────────┘
```

## Service Level Agreement

| Metric | Target | Measurement |
|--------|--------|-------------|
| Uptime | 99.5% | Monthly |
| First-pass review time | < 30 minutes | P95 (from upload to AI review complete) |
| Risk clause detection | ≥ 95% recall | vs. senior lawyer baseline |
| False positive rate | < 25% of flagged clauses | Monthly |
| Playbook compliance check | 100% of standard clauses | Per contract |

## Pricing

| Tier | Volume | Monthly (VND) | Includes |
|------|--------|---------------|----------|
| Starter | ≤ 30 contracts/month | 18,000,000 | 3 contract types, 5 users |
| Professional | ≤ 150 contracts/month | 50,000,000 | All contract types, 20 users, playbook customization |
| Enterprise | Unlimited | Custom | Custom playbook, CLM integration, dedicated model |

**Outcome bonus:** 10% of demonstrated legal cost savings (capped at 2× monthly fee).

## Outcome KPIs

| KPI | Baseline (manual) | Target (with AgentOps) | Measurement |
|-----|-------------------|----------------------|-------------|
| Review turnaround | 2–5 days | < 4 hours (AI) + 1 day (human) | Calendar time |
| Missed risk clauses | 5–10% | < 1% | Audit sample |
| Review consistency | Variable | 95%+ (playbook adherence) | Quarterly audit |
| Legal team capacity | 10–15 contracts/lawyer/month | 40–50 contracts/lawyer/month | Throughput |

## Case Study Placeholder

[CASE-STUDY: First customer pilot results — target Q4 2026]

Technical validation: Multi-agent debate pattern achieves 12% accuracy improvement over single-agent review in internal testing (see `docs/_review/ws-2.6-multiagent-eval.md`).

## Technical Reuse

- **Knowledge layer** (`services/runtime/knowledge/`) — contract playbook as RAG source, precedent search
- **Redactor** (`services/runtime/ai/redactor.py`) — PII protection in contract text before LLM processing
- **Multi-agent debate** (`services/runtime/agents/patterns/debate.py`) — risk vs. compliance vs. precedent agents
- **Citation tracking** (`services/runtime/knowledge/citations.py`) — link suggestions to playbook clauses

## Deployment Model

- **SaaS:** Multi-tenant with per-customer playbook namespace
- **Dedicated:** For law firms or enterprises with strict confidentiality requirements
- **Integration:** API-first for CLM system integration (Ironclad, Agiloft, etc.)

## Getting Started

1. Playbook digitization (1 week) — convert company's contract standards to knowledge base
2. Template training (1 week) — configure for customer's contract types
3. Pilot (4 weeks) — parallel review, accuracy measurement vs. senior lawyer
4. Go-live — AI first-pass, human final review
5. Continuous learning — feedback from accepted/rejected suggestions

---

## Data Sovereignty & Deployment Options

This service runs on the FPT Sovereign AI Stack. Contract documents — often containing commercially sensitive terms — are processed within your chosen deployment: **FPT Cloud** (Vietnam-managed), **FPT AI Factory** (privacy zone with HSM encryption), **AWS/GCP** (global), or **On-Premise** (air-gapped for maximum confidentiality). PII redaction ensures no personal data reaches external model providers. See [Deployment Options](../../architecture/deployment-options.html).
