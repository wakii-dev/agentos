# Sales Enablement — Self-Running Services

> **Version:** 1.0
> **Audience:** Sales team, account managers, pre-sales engineers
> **Last Updated:** 2026-05-23

---

## 1. Sales Process Overview

```
Qualify → Diagnose → Propose → Pilot → Convert → Expand
  (1 week)  (2 days)  (3 days)  (4 weeks)  (1 day)  (ongoing)
```

### 1.1 Qualification Questions

Ask these to determine fit:

| # | Question | Good Answer (proceed) | Bad Answer (disqualify) |
|---|----------|----------------------|------------------------|
| 1 | How many [documents/transactions/contracts/tickets] do you process monthly? | > 1,000 | < 100 |
| 2 | How many FTEs are dedicated to this process? | ≥ 3 | 1 (not enough pain) |
| 3 | What's your current error/loss rate? | > 1% | "We don't know" (no baseline) |
| 4 | Do you have digital data sources (not paper-only)? | Yes, ERP/POS/email | Paper-only, no digitization |
| 5 | Who owns the budget for this? | Named person, title | "We'd need to find budget" |
| 6 | What's your timeline? | < 3 months | "Maybe next year" |
| 7 | Have you tried automation before? | Yes, partial success | "We don't believe in AI" |

### 1.2 SKU Selection Guide

| Customer Pain | Primary SKU | Cross-sell |
|--------------|-------------|------------|
| Month-end close takes too long | S1 Financial Reconciliation | S2 Document Processing |
| Too many manual data entry errors | S2 Document Processing | S1 Financial Reconciliation |
| Inventory shrinkage / fraud | S3 Loss Detection | S1 Financial Reconciliation |
| Legal review bottleneck | S4 Contract Review | S2 Document Processing |
| Support costs too high | S5 Customer Support | S4 Contract Review |

## 2. Demo Script (15 minutes)

### Opening (2 min)
"Let me show you how [Company] could reduce [pain point] by [X]% using AI agents that work alongside your team."

### Live Demo Flow (10 min)
1. **Upload sample data** — customer's own file format (prepared in advance)
2. **Show processing** — real-time agent execution with progress
3. **Show results** — anomalies/extractions/responses with confidence scores
4. **Show human review** — one-click approve/reject interface
5. **Show dashboard** — KPIs, cost tracking, audit trail

### Close (3 min)
"Based on your volume of [X], we estimate [Y]% cost reduction. Want to run a 4-week pilot to validate?"

## 3. Objection Handling

| Objection | Response |
|-----------|----------|
| "AI makes mistakes" | "That's why we have human-in-the-loop. AI handles 80% of routine work; your team reviews exceptions. Error rate drops from [X]% to <1%." |
| "We tried AI before and it didn't work" | "Generic AI tools fail because they're not trained on your domain. We configure domain-specific templates and measure accuracy before go-live." |
| "It's too expensive" | "Compare to current cost: [X] FTEs × [Y] VND/month = [Z]. Our service is [fraction] of that, plus outcome bonus means we only earn more when you save more." |
| "Data security concerns" | "ISO 42001 certified AI management. PII redacted before AI processing. Per-tenant isolation. Your data never trains our models." |
| "We need on-premise" | "We offer hybrid deployment: your data stays on-premise, only anonymized processing in cloud. Or fully dedicated instance." |
| "What if we want to cancel?" | "Monthly billing, 30-day notice. No lock-in. Data export provided. We earn your business every month." |
| "Can you integrate with our ERP?" | "Yes — API-first architecture. We've integrated with SAP, Oracle, custom ERPs. Integration typically takes 1–2 weeks." |

## 4. Pitch Deck Structure (per SKU)

Each SKU pitch follows this 8-slide structure:

1. **Problem** — industry pain point with Vietnamese market data
2. **Impact** — cost of doing nothing (quantified)
3. **Solution** — AgentOps approach (architecture diagram)
4. **Demo** — live or recorded demo
5. **Results** — Customer Zero metrics or pilot projections
6. **Pricing** — transparent tier table
7. **Timeline** — 4-week pilot → production
8. **Next Steps** — pilot proposal

Link to existing materials: `docs/sales/customer-materials/`

## 5. Competitive Positioning

| vs. | Our Advantage | Their Advantage | Counter |
|-----|--------------|-----------------|---------|
| Manual BPO | 5–10× cheaper, 24/7, consistent | Human judgment | We keep humans for exceptions |
| UiPath/Automation Anywhere | AI understands context, not just rules | Mature ecosystem | We handle unstructured + structured |
| Big 4 consulting | Continuous service, not one-time project | Brand trust | ISO 42001 + outcome-based pricing |
| In-house AI team | Production in 4 weeks, not 18 months | Full control | We provide source access for Enterprise |
| ChatGPT/generic LLM | Domain-specific, audited, compliant | Cheap/free | Enterprise needs governance, not chatbot |

## 6. Reference Materials

- Customer Zero case study: `docs/_review/customer-zero-case-study.md`
- ROI calculator: `docs/sales/customer-materials/05-roi-calculator.md`
- Pricing models: `docs/sales/customer-materials/09-pricing-models-doc.md`
- SLA templates: `docs/sales/sla-templates/`
- Objection handling: `docs/sales/customer-materials/11-objection-handling.md`
- Competitive positioning: `docs/sales/customer-materials/12-competitive-positioning.md`
- CASAN diagnostic tool: `/diagnostic` page (40-question assessment)
