# S1: Financial Reconciliation — AI-Powered Matching & Exception Resolution

> **Service ID:** AGENTOPS-S1
> **Version:** 2.0
> **Category:** Finance Operations
> **Status:** Production (Customer Zero: FPT Retail / Long Châu)

---

## Target Customer Profile

- **Industry:** Retail, Pharmacy, F&B, Financial Services
- **Size:** 50+ stores or 10,000+ daily transactions
- **Pain:** Manual reconciliation consuming 3–5 FTEs, month-end close taking 5+ days, error rates >2%
- **Buyer:** CFO, Finance Director, Head of Accounting
- **User:** Reconciliation team, Internal audit

## Problem Statement

Vietnamese retail enterprises process millions of transactions daily across multiple payment channels (POS, e-wallet, COD, bank transfer). Reconciling these against bank statements, tax declarations, and internal ledgers is manual, error-prone, and creates month-end bottlenecks. Discrepancies are discovered late, causing cash flow visibility gaps and compliance risk.

## AgentOps Solution Architecture

```
┌─────────────────────────────────────────────────────┐
│  Data Sources (ERP, Bank, POS, E-wallet, Tax Portal) │
└──────────────────────┬──────────────────────────────┘
                       ▼
┌─────────────────────────────────────────────────────┐
│  Ingestion Agent (Browser Worker + API connectors)   │
│  • Auto-fetch from portals (CQT, bank, e-invoice)   │
│  • Normalize to 6 Data Standards                     │
└──────────────────────┬──────────────────────────────┘
                       ▼
┌─────────────────────────────────────────────────────┐
│  Reconciliation Engine (Domain Pack)                 │
│  • Multi-source matching (fuzzy + exact)             │
│  • Anomaly detection (statistical + rule-based)      │
│  • Exception classification & prioritization         │
└──────────────────────┬──────────────────────────────┘
                       ▼
┌─────────────────────────────────────────────────────┐
│  AI Narrative Agent (LLM-powered)                    │
│  • Generate exception explanations in Vietnamese     │
│  • Suggest resolution actions                        │
│  • Draft adjustment entries                          │
└──────────────────────┬──────────────────────────────┘
                       ▼
┌─────────────────────────────────────────────────────┐
│  Approval Workflow (Human-in-the-Loop)               │
│  • Finance lead reviews AI suggestions               │
│  • One-click approve/reject/revise                   │
│  • Full audit trail                                  │
└─────────────────────────────────────────────────────┘
```

## Service Level Agreement

| Metric | Target | Measurement |
|--------|--------|-------------|
| Uptime | 99.5% | Monthly (excl. scheduled maintenance) |
| Processing latency | < 30 min for 100K transactions | P95 |
| Match accuracy | ≥ 98% | vs. manual baseline |
| Exception resolution time | < 4 hours (AI-assisted) | P90 |
| Data freshness | ≤ 1 business day | Portal fetch frequency |

## Pricing

| Tier | Volume | Monthly (VND) | Includes |
|------|--------|---------------|----------|
| Starter | ≤ 50K txn/month | 15,000,000 | 1 domain, 2 users, email support |
| Professional | ≤ 500K txn/month | 45,000,000 | 3 domains, 10 users, priority support |
| Enterprise | Unlimited | Custom | Dedicated instance, SLA guarantee, on-site |

**Outcome bonus:** 10% of demonstrated cost savings in first 6 months (capped at 2× monthly fee).

## Outcome KPIs

| KPI | Baseline (manual) | Target (with AgentOps) | Measurement |
|-----|-------------------|----------------------|-------------|
| Month-end close time | 5 days | ≤ 2 days | Calendar days |
| FTE for reconciliation | 3–5 | 0.5–1 (oversight only) | Headcount |
| Error rate | 2–5% | < 0.5% | Undetected discrepancies |
| Exception resolution | 2–3 days | < 4 hours | Time to close |

## Case Study Reference

See Customer Zero case study: `docs/_review/customer-zero-case-study.md`
- FPT Retail: 6 Long Châu reconciliation domains live
- Results: 85% reduction in manual effort, month-end close from 5 → 2 days

## Deployment Model

- **SaaS (default):** Multi-tenant on AgentOps platform, tenant-isolated
- **Dedicated:** Single-tenant namespace for enterprise customers
- **Hybrid:** AgentOps agents connect to customer's on-premise data sources via secure tunnel

## Getting Started

1. Discovery workshop (1 day) — map current reconciliation flows
2. Template configuration (1 week) — customize workflow DSL for customer's data sources
3. Pilot (4 weeks) — run parallel with manual process, measure accuracy
4. Go-live — cutover with human oversight at L2 delegation level
5. Optimization (ongoing) — tune detectors, expand domains

---

## Data Sovereignty & Deployment Options

This service runs on the FPT Sovereign AI Stack with full deployment flexibility. Customers choose where their financial data resides: **FPT Cloud** (managed, Vietnam-resident), **FPT AI Factory** (GPU + privacy zone, NHNN-compliant), **AWS/GCP** (global multi-region), or **On-Premise** (air-gapped). All options deliver identical functionality with data residency guarantees meeting Vietnam Cybersecurity Law, NHNN Circular 09, EU GDPR, and Singapore PDPA requirements. See [Deployment Options](../../architecture/deployment-options.html) for the full comparison matrix.
