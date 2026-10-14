# AI System Card — Finance Tax Reconciliation v2

> **System ID:** finance.tax_reconciliation.v2
> **Risk Tier:** High Risk (Annex III — finance domain, autonomous processing)
> **Last Updated:** 2026-05-23

## Purpose

Reconcile internal BI sales data against CQT (tax authority) e-invoices for FPT Retail chains. Produces DS_HD_Lech (discrepancy report), HD_CQT_Loi (CQT error report), HD_BCBH_Loi (sales report errors).

## Model Information

- **Foundation Model:** Claude 3.5 Sonnet (Anthropic)
- **Usage:** Data extraction from Excel/CSV, discrepancy detection, anomaly classification
- **Fine-tuning:** Planned (WS 3.3 — tax invoice extraction)

## Training Data Lineage

- Foundation model: Anthropic public training data
- Domain prompts: Vietnamese tax regulation, FPT Retail invoice formats
- Test fixtures: Synthetic data only (no real customer data in code)

## Evaluation

- Invoice matching accuracy: ≥ 99.5%
- False positive rate: < 1%
- Processing time: < 5 min for 10,000 invoices

## Intended Use

- **Users:** FPT Retail finance team (FPTShop + Long Châu)
- **Context:** Daily/monthly tax reconciliation
- **Deployment:** AgentOps platform, multi-tenant (per-chain isolation)

## Foreseeable Misuse

- Submitting reconciliation directly to tax authority without human review
- Processing third-party data not covered by data agreements

## Fairness Assessment

- N/A (financial data processing, no individual-level decisions)

## Human Oversight

- **Mode:** Override + Audit (mandatory approval gate)
- **Approval Gate:** `finance.approver` role must approve before export
- **Stop/Intervene:** Available for real-time correction

## Residual Risk

- R009: Data tampering (Residual: 10)
- R001: Prompt injection via CQT files (Residual: 15)
- R010: Cost explosion from large batches (Residual: 9)
