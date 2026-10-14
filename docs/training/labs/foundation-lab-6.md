# Foundation Lab 6: Responsible-Use Case Studies

> **Module:** F — Responsible-Use Case Studies
> **Duration:** 45 minutes
> **Difficulty:** Intermediate (synthesis + critical analysis)
> **Prerequisites:** All Foundation Modules A–E complete

---

## Scenario

You are preparing a governance review for a new multi-tenant customer support AI system being deployed across 3 FPT business units (FPT Retail, Long Châu, FPT Telecom). Each tenant has different customer bases, regulatory requirements, and risk profiles. You must analyze the system using the full CASAN governance framework and produce a comprehensive assessment.

## Objectives

1. Apply the CASAN 5-tier framework to evaluate the system holistically
2. Identify cross-tenant governance challenges unique to multi-tenant AI
3. Propose a governance model that balances standardization with tenant-specific needs
4. Document lessons learned from Customer Zero (Tax Reconciliation) applicable here
5. Write a recommendation memo for leadership (executive-friendly language)

## Context Document

**System: Multi-Tenant Customer Support AI**

| Aspect | Detail |
|--------|--------|
| Tenants | FPT Retail (electronics), Long Châu (pharmacy), FPT Telecom (ISP) |
| Users | 50 support agents per tenant (150 total) |
| Customers served | ~500K queries/month across all tenants |
| Languages | Vietnamese (primary), English (10% of queries) |
| Channels | Chat (web + app), email, social media (Zalo, Facebook) |
| AI capabilities | Intent classification, response generation, escalation routing, sentiment analysis |
| Data sensitivity | Customer PII (name, phone, address), order history, health info (Long Châu), payment info |
| Delegation level | L2 (AI drafts, human reviews before send) for standard; L1 (human-only) for complaints |
| Integration | CRM, order management, pharmacy management (Long Châu), billing (Telecom) |

**Regulatory landscape:**
- FPT Retail: Consumer protection law, e-commerce regulations
- Long Châu: Pharmacy law (Luật Dược), health data protection, prescription privacy
- FPT Telecom: Telecommunications law, subscriber data protection (Nghị định 13/2023)

## Instructions

### Part 1: CASAN 5-Tier Analysis (15 min)

Evaluate the system against each CASAN tier:

**Tier 1 — Architecture:**
- Is the multi-tenant architecture sound?
- Are tenant boundaries enforced at infrastructure level?
- Is the system scalable to handle 500K queries/month?

**Tier 2 — Data:**
- Are data standards applied consistently across tenants?
- Is cross-tenant data leakage prevented?
- Are retention policies tenant-specific (pharmacy data vs. retail data)?

**Tier 3 — Agent & Tool:**
- Are agent capabilities appropriate for each tenant's risk profile?
- Are tools (CRM access, order lookup) properly scoped per tenant?
- Is delegation level appropriate given data sensitivity differences?

**Tier 4 — Orchestration:**
- Is the escalation workflow correct for each tenant?
- Are SLAs differentiated (pharmacy queries may need faster response)?
- Is the evaluation harness measuring the right things per tenant?

**Tier 5 — Governance:**
- Is there a unified governance model or per-tenant?
- How are policy conflicts resolved (e.g., Long Châu needs stricter redaction)?
- Who is accountable for cross-tenant issues?

### Part 2: Cross-Tenant Challenges (10 min)

Identify at least 3 challenges unique to multi-tenant AI governance:
- Example: A model trained on Retail data might leak product info into Telecom responses
- Example: Shared agent memory could contaminate across tenants
- Example: A single policy engine rule might be too strict for one tenant and too lax for another

### Part 3: Governance Model Proposal (10 min)

Propose a governance model:
- What is standardized across all tenants? (baseline policies, audit requirements, security controls)
- What is tenant-specific? (redaction rules, delegation levels, escalation paths, SLAs)
- How are conflicts resolved? (governance board? per-tenant policy owner? automated rule priority?)
- How is compliance demonstrated per tenant? (separate audits? unified with tenant sections?)

### Part 4: Lessons from Customer Zero (5 min)

Reference the Tax Reconciliation case study and identify 3 lessons applicable to this deployment:
- What worked well that should be replicated?
- What challenges were encountered that this system should avoid?
- What governance controls proved most valuable?

### Part 5: Executive Memo (5 min)

Write a 200-word recommendation memo for leadership:
- Should this system proceed to production? (Yes/No/Conditional)
- What are the top 3 risks?
- What conditions must be met before go-live?
- What is the recommended delegation level per tenant?

## Expected Output

A written report (minimum 800 words) containing:
1. CASAN 5-tier analysis table (findings per tier)
2. Cross-tenant challenges (≥ 3 with mitigations)
3. Governance model proposal (standardized vs. tenant-specific)
4. Customer Zero lessons (3 applicable lessons)
5. Executive memo (200 words, decision-ready)

## Rubric

| Criterion | Points | Description |
|-----------|--------|-------------|
| CASAN 5-tier analysis | 3 | All 5 tiers addressed with specific findings |
| Cross-tenant challenges | 2 | ≥ 3 realistic challenges with mitigations |
| Governance model | 2 | Practical, balanced, implementable |
| Customer Zero lessons | 1 | Relevant, specific, actionable |
| Executive memo | 2 | Clear, concise, decision-ready |
| **Total** | **10** | Pass: ≥ 7/10 |

## Time Budget

| Activity | Minutes |
|----------|---------|
| CASAN 5-tier analysis | 15 |
| Cross-tenant challenges | 10 |
| Governance model | 10 |
| Customer Zero lessons | 5 |
| Executive memo | 5 |
| **Total** | **45** |
