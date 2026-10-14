# S3: Loss Detection — AI Anomaly Detection for Retail & Operations Leakage

> **Service ID:** AGENTOPS-S3
> **Version:** 1.0
> **Category:** Risk & Compliance
> **Status:** New (reuses HR anomaly detection + financial reconciliation patterns)

---

## Target Customer Profile

- **Industry:** Retail chains, pharmacy networks, F&B, logistics
- **Size:** 20+ locations or 5,000+ SKUs
- **Pain:** Inventory shrinkage 1–3% of revenue, undetected fraud, cash handling discrepancies, vendor kickbacks
- **Buyer:** CFO, Head of Internal Audit, Loss Prevention Director
- **User:** Internal audit team, store operations managers, compliance officers

## Problem Statement

Vietnamese retail enterprises lose 1–3% of revenue to operational leakage: inventory shrinkage, cash handling errors, vendor fraud, employee theft, and process inefficiencies. Traditional detection relies on periodic manual audits that catch problems weeks or months after occurrence. By then, losses are unrecoverable and patterns are entrenched.

Real-world examples from FPT Retail ecosystem:
- COD collection discrepancies (driver vs. system amounts)
- E-wallet settlement timing gaps exploited for float
- Payroll anomalies (ghost employees, overtime inflation)
- Vendor invoice inflation (price vs. contract terms)

## AgentOps Solution Architecture

```
┌─────────────────────────────────────────────────────┐
│  Data Sources (POS, ERP, HRIS, Vendor Portal, Bank)  │
└──────────────────────┬──────────────────────────────┘
                       ▼
┌─────────────────────────────────────────────────────┐
│  Ingestion & Normalization (6 Data Standards)        │
│  • Multi-source data fusion                          │
│  • Temporal alignment (transaction timestamps)       │
│  • Entity resolution (employee, vendor, store IDs)   │
└──────────────────────┬──────────────────────────────┘
                       ▼
┌─────────────────────────────────────────────────────┐
│  Detection Engine (Multi-layer)                      │
│  • Statistical anomaly (Z-score, IQR, Benford's)    │
│  • Pattern matching (known fraud signatures)         │
│  • Behavioral analysis (deviation from peer group)   │
│  • Cross-domain correlation (payroll × POS × bank)   │
└──────────────────────┬──────────────────────────────┘
                       ▼
┌─────────────────────────────────────────────────────┐
│  AI Investigation Agent                              │
│  • Alert triage & prioritization (risk scoring)      │
│  • Evidence assembly (related transactions)          │
│  • Root cause hypothesis generation                  │
│  • Vietnamese narrative explanation                  │
└──────────────────────┬──────────────────────────────┘
                       ▼
┌─────────────────────────────────────────────────────┐
│  Case Management & Escalation                        │
│  • Auto-create investigation cases                   │
│  • Assign to appropriate reviewer                    │
│  • Track resolution & recovery                       │
│  • Feed outcomes back to detection model             │
└─────────────────────────────────────────────────────┘
```

## Service Level Agreement

| Metric | Target | Measurement |
|--------|--------|-------------|
| Uptime | 99.5% | Monthly |
| Detection latency | < 24 hours from transaction | P95 |
| False positive rate | < 20% of alerts | Monthly |
| Coverage | ≥ 90% of transaction types | Quarterly audit |
| Alert resolution time | < 48 hours | P90 |

## Pricing

| Tier | Volume | Monthly (VND) | Includes |
|------|--------|---------------|----------|
| Starter | ≤ 50 locations | 20,000,000 | 2 detection domains, weekly reports |
| Professional | ≤ 200 locations | 55,000,000 | 5 detection domains, real-time alerts, API |
| Enterprise | Unlimited | Custom | Custom detectors, dedicated analyst support |

**Outcome bonus:** 15% of recovered losses in first year (capped at 3× monthly fee). Recovery must be documented and verified by customer's internal audit.

## Outcome KPIs

| KPI | Baseline (no system) | Target (with AgentOps) | Measurement |
|-----|---------------------|----------------------|-------------|
| Shrinkage rate | 1–3% of revenue | < 0.5% | Annual inventory count |
| Detection speed | Weeks/months | < 24 hours | Time from event to alert |
| Investigation time | 5–10 days | < 2 days | Case open to resolution |
| Recovery rate | < 10% of losses | > 50% of detected losses | Quarterly |
| Audit coverage | 5–10% sample | 100% continuous | Transaction coverage |

## Case Study Placeholder

[CASE-STUDY: Pilot results from FPT Retail loss detection — target Q4 2026]

Existing evidence: Long Châu COD/GSM reconciliation detects settlement discrepancies within 1 business day; HR payroll anomaly detection identifies salary band violations with 95% precision.

## Technical Reuse

This service reuses existing AgentOps primitives:
- **HR anomaly detectors** (`services/domain/hr_payroll/detectors.py`) — salary band, overtime, duplicate payment
- **Financial reconciliation engine** (`services/domain/tax_reconciliation/`) — multi-source matching
- **Cross-domain correlator** (`services/runtime/cross_domain_correlator.py`) — entity linking across domains
- **AI narrative agent** — Vietnamese explanation generation

## Deployment Model

- **SaaS:** Multi-tenant with per-customer detection rules
- **Hybrid:** On-premise data connectors + cloud detection engine
- **Phased:** Start with 1 domain (e.g., cash handling), expand to full coverage

## Getting Started

1. Loss landscape assessment (2 days) — identify top leakage areas, data sources
2. Detector configuration (2 weeks) — tune thresholds for customer's business context
3. Silent mode pilot (4 weeks) — detect without alerting, measure accuracy
4. Active mode (ongoing) — real-time alerts, case management, continuous tuning

---

## Data Sovereignty & Deployment Options

This service runs on the FPT Sovereign AI Stack. Loss detection patterns and transaction data remain within your chosen deployment: **FPT Cloud** (Vietnam-managed), **FPT AI Factory** (banking-grade isolation with HSM), **AWS/GCP** (global reach), or **On-Premise** (maximum sovereignty). Anomaly detection models can run entirely on-premise using open-weight models for organizations requiring zero data egress. See [Deployment Options](../../architecture/deployment-options.html).
