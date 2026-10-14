# S2: Intelligent Document Processing — Extract, Validate, Route

> **Service ID:** AGENTOPS-S2
> **Version:** 2.0
> **Category:** Operations Automation
> **Status:** Production (Tax reconciliation, e-invoice processing)

---

## Target Customer Profile

- **Industry:** Any enterprise with high document volume (finance, legal, healthcare, logistics)
- **Size:** Processing 1,000+ documents/month
- **Pain:** Manual data entry from invoices/contracts/forms, high error rates, slow turnaround
- **Buyer:** COO, Operations Director, Head of Shared Services
- **User:** Data entry team, AP/AR team, compliance officers

## Problem Statement

Vietnamese enterprises receive thousands of documents monthly — invoices, tax declarations, contracts, purchase orders — in varied formats (PDF, scanned images, Excel, XML). Manual extraction is slow (5–15 min/doc), error-prone (3–8% error rate), and doesn't scale. Compliance deadlines (e.g., CQT tax filing) create time pressure that amplifies errors.

## AgentOps Solution Architecture

```
┌─────────────────────────────────────────────────────┐
│  Document Intake (Email, Portal, Upload, API)        │
└──────────────────────┬──────────────────────────────┘
                       ▼
┌─────────────────────────────────────────────────────┐
│  Classification Agent                                │
│  • Document type detection (invoice, contract, form) │
│  • Language detection (Vietnamese, English, mixed)   │
│  • Quality assessment (OCR confidence scoring)       │
└──────────────────────┬──────────────────────────────┘
                       ▼
┌─────────────────────────────────────────────────────┐
│  Extraction Agent (LLM + Template)                   │
│  • Structured field extraction (amounts, dates, IDs) │
│  • Table extraction from complex layouts             │
│  • Cross-reference validation (MST, invoice numbers) │
└──────────────────────┬──────────────────────────────┘
                       ▼
┌─────────────────────────────────────────────────────┐
│  Validation & Routing Agent                          │
│  • Business rule validation (amount limits, dates)   │
│  • Duplicate detection                               │
│  • Auto-route to appropriate workflow/approver        │
└──────────────────────┬──────────────────────────────┘
                       ▼
┌─────────────────────────────────────────────────────┐
│  Human Review (Exception handling)                   │
│  • Low-confidence extractions flagged                │
│  • One-click correction + model feedback loop        │
└─────────────────────────────────────────────────────┘
```

## Service Level Agreement

| Metric | Target | Measurement |
|--------|--------|-------------|
| Uptime | 99.5% | Monthly |
| Processing time | < 60 seconds/document | P95 |
| Extraction accuracy | ≥ 95% field-level | vs. ground truth |
| Throughput | 10,000 docs/day | Sustained |
| Human review rate | < 15% of documents | Monthly average |

## Pricing

| Tier | Volume | Monthly (VND) | Includes |
|------|--------|---------------|----------|
| Starter | ≤ 5K docs/month | 12,000,000 | 3 doc types, 5 users |
| Professional | ≤ 50K docs/month | 35,000,000 | 10 doc types, 20 users, API access |
| Enterprise | Unlimited | Custom | Custom doc types, dedicated model fine-tuning |

**Outcome bonus:** 5% of demonstrated labor savings (capped at 1.5× monthly fee).

## Outcome KPIs

| KPI | Baseline (manual) | Target (with AgentOps) | Measurement |
|-----|-------------------|----------------------|-------------|
| Processing time/doc | 5–15 min | < 1 min | Average |
| Error rate | 3–8% | < 1% | Field-level accuracy |
| FTE required | 5–10 | 1–2 (oversight) | Headcount |
| Compliance deadline met | 85% | 99%+ | On-time filing rate |

## Case Study Placeholder

[CASE-STUDY: First customer pilot results — target Q3 2026]

Current evidence: Tax reconciliation workflow processes 50K+ e-invoices/month for Long Châu with 97% auto-match rate.

## Deployment Model

- **SaaS:** Multi-tenant, document-type templates shared across customers
- **Dedicated:** For customers with sensitive document types (healthcare, legal)
- **On-premise connector:** Secure tunnel for document sources behind firewall
- **API-first:** REST API for programmatic document submission and result retrieval

## Supported Document Types (out-of-box)

- Tax invoices (Vietnamese e-invoice XML/PDF)
- Purchase orders
- Bank statements
- Contracts (first page extraction)
- Customs declarations
- HR forms (leave requests, expense claims)
- Custom types trainable within 1 week

## Getting Started

1. Document audit (2 days) — catalog document types, volumes, current process
2. Template training (1–2 weeks) — configure extraction templates per doc type
3. Pilot (2 weeks) — parallel processing, accuracy measurement
4. Go-live — phased rollout by document type
5. Continuous improvement — model feedback from corrections

---

## Data Sovereignty & Deployment Options

This service runs on the FPT Sovereign AI Stack with full deployment flexibility. Document data — including scanned invoices, contracts, and sensitive attachments — stays within your chosen jurisdiction: **FPT Cloud** (Vietnam-managed), **FPT AI Factory** (isolated privacy zone), **AWS/GCP** (global), or **On-Premise** (air-gapped with open-weight models). Fine-tuned extraction models trained on Vietnamese document formats deliver superior accuracy while maintaining data residency compliance. See [Deployment Options](../../architecture/deployment-options.html).
