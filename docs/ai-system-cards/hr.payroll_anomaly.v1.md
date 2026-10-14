# AI System Card — HR Payroll Anomaly Detection

> **System ID:** hr.payroll_anomaly.v1
> **Risk Tier:** High Risk (Annex III — employment/HR domain)
> **Last Updated:** 2026-05-23

## Purpose

Detect anomalies in payroll processing for FPT Retail employees. Identifies unusual patterns in salary calculations, overtime, deductions, and benefits that may indicate errors or fraud.

## Model Information

- **Foundation Model:** Claude 3.5 Sonnet (Anthropic)
- **Usage:** Pattern recognition in payroll data, anomaly scoring, explanation generation
- **Fine-tuning:** None (rule-based + LLM hybrid)

## Training Data Lineage

- Foundation model: Anthropic public training data
- Domain rules: Vietnamese labor law, FPT Retail HR policies
- Historical patterns: Aggregated (anonymized) payroll statistics

## Evaluation

- Anomaly detection recall: ≥ 95% (validated against known anomalies)
- False positive rate: < 5%
- Explanation quality: Human-rated ≥ 4/5

## Intended Use

- **Users:** HR payroll team, HR managers
- **Context:** Monthly payroll review cycle
- **Deployment:** AgentOps platform (tenant-isolated)

## Foreseeable Misuse

- Using anomaly scores for employee performance evaluation
- Automated payroll adjustment without HR review
- Discriminatory pattern detection based on protected characteristics

## Fairness Assessment

- **Bias monitoring:** Anomaly rates tracked per department, role level, gender
- **Mitigation:** No individual-level automated decisions; all flagged for human review
- **Regular audit:** Quarterly fairness review by HR compliance

## Human Oversight

- **Mode:** Override + Audit (mandatory)
- **Approval Gate:** HR manager must review all flagged anomalies
- **Stop Mechanism:** Available; no automated payroll changes
- **Intervention:** HR can adjust thresholds and dismiss false positives

## Residual Risk

- R002: Privilege escalation if anomaly system gains write access (Residual: 12)
- R003: PII leakage through anomaly explanations (Residual: 10)
- Bias risk: Systematic over-flagging of certain employee groups
