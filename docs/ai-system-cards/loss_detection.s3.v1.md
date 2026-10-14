# AI System Card — Loss Detection (SKU S3)

> **System ID:** loss_detection.s3.v1
> **Risk Tier:** High Risk (Annex III — finance domain, autonomous anomaly detection)
> **Last Updated:** 2026-05-23

## Purpose

Detect inventory shrinkage, revenue leakage, and operational losses across FPT Retail stores using AI-powered pattern analysis of transaction and inventory data.

## Model Information

- **Foundation Model:** Claude 3.5 Sonnet (Anthropic)
- **Usage:** Anomaly detection in transaction patterns, loss categorization, root cause analysis
- **Fine-tuning:** Planned for transaction pattern recognition

## Training Data Lineage

- Foundation model: Anthropic public training data
- Domain rules: FPT Retail loss prevention policies, industry benchmarks
- Historical data: Aggregated loss patterns (anonymized)

## Evaluation

- Detection rate: ≥ 90% of known loss events
- False positive rate: < 10%
- Time to detection: < 24h from event

## Intended Use

- **Users:** Loss prevention team, store managers, finance
- **Context:** Daily monitoring, weekly reports
- **Deployment:** AgentOps platform (multi-tenant)

## Foreseeable Misuse

- Using loss detection scores for employee disciplinary action without investigation
- Profiling individual employees based on proximity to loss events

## Fairness Assessment

- Store-level analysis (not individual employee targeting)
- Bias monitoring: detection rates across store types and regions

## Human Oversight

- **Mode:** Override + Audit
- **Approval Gate:** Loss prevention manager reviews all flagged events
- **Investigation:** Human-led investigation required before any action

## Residual Risk

- R009: Data tampering to hide losses (Residual: 10)
- R011: Hallucinated loss patterns (Residual: 12)
- Employee privacy: Risk of indirect individual profiling
