# AI System Card — Long Châu Tax Reconciliation

> **System ID:** longchau.tax.v1
> **Risk Tier:** High Risk (Annex III — finance domain, autonomous processing)
> **Last Updated:** 2026-05-23

## Purpose

Automated reconciliation of Long Châu pharmacy chain tax invoices against CQT (tax authority) records. Identifies discrepancies, missing invoices, and compliance gaps.

## Model Information

- **Foundation Model:** Claude 3.5 Sonnet (Anthropic)
- **Usage:** Invoice data extraction, discrepancy classification, report generation
- **Fine-tuning:** None (prompt-engineered)

## Training Data Lineage

- Foundation model trained by Anthropic on public data (no access to training data)
- Domain prompts developed from Vietnamese tax regulation corpus
- No PII in prompt templates

## Evaluation

- Accuracy: ≥ 99% invoice matching (validated against manual reconciliation)
- Latency: P95 < 30s per batch
- Cost: Tracked per-run via OTel metrics

## Intended Use

- **Users:** Long Châu finance team (tax accountants)
- **Context:** Monthly/quarterly tax reconciliation
- **Deployment:** AgentOps platform (FPT Cloud)

## Foreseeable Misuse

- Using reconciliation results without human review for tax filing
- Processing invoices from unauthorized entities

## Fairness Assessment

- N/A for tax reconciliation (no individual-level decisions)
- Data quality checks ensure no systematic bias in invoice processing

## Human Oversight

- **Mode:** Override + Audit
- **Approval Gate:** Finance approver must sign off before results are finalized
- **Stop Mechanism:** Available via oversight controller

## Residual Risk

- R009: Data tampering in reconciliation results (Residual: 10, mitigated by audit trail)
- R001: Prompt injection via invoice data (Residual: 15, mitigated by server-side prompts)
