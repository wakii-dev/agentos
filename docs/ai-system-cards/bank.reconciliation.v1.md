# AI System Card — Bank Reconciliation

> **System ID:** bank.reconciliation.v1
> **Risk Tier:** High Risk (Annex III — finance domain)
> **Last Updated:** 2026-05-23

## Purpose

Automated reconciliation of bank statements against internal accounting records for FPT Retail. Matches transactions, identifies discrepancies, and flags unreconciled items.

## Model Information

- **Foundation Model:** Claude 3.5 Sonnet (Anthropic)
- **Usage:** Transaction matching, discrepancy classification, exception handling
- **Fine-tuning:** Planned for bank statement parsing

## Training Data Lineage

- Foundation model: Anthropic public training data
- Domain rules: Vietnamese banking standards, FPT Retail accounting policies
- Test data: Synthetic bank statements only

## Evaluation

- Transaction matching accuracy: ≥ 99.5%
- Unreconciled item detection: ≥ 99%
- Processing time: < 10 min for 50,000 transactions

## Intended Use

- **Users:** Treasury team, finance controllers
- **Context:** Daily bank reconciliation
- **Deployment:** AgentOps platform (finance-restricted access)

## Foreseeable Misuse

- Approving reconciliation without review for material discrepancies
- Processing unauthorized bank accounts

## Fairness Assessment

- N/A (financial data processing, no individual-level decisions)

## Human Oversight

- **Mode:** Override + Audit
- **Approval Gate:** Finance controller approves reconciliation results
- **Threshold:** Auto-escalate discrepancies > 10M VND

## Residual Risk

- R009: Data tampering in reconciliation (Residual: 10)
- R001: Injection via bank statement data (Residual: 15)
- Financial loss: Undetected discrepancies
