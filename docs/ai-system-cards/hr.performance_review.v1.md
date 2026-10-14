# AI System Card — HR Performance Review Assistant

> **System ID:** hr.performance_review.v1
> **Risk Tier:** High Risk (Annex III — employment/HR domain, affects worker evaluation)
> **Last Updated:** 2026-05-23

## Purpose

AI-assisted performance review summarization and pattern analysis for FPT Retail HR. Aggregates feedback, identifies development areas, and generates draft review summaries for manager finalization.

## Model Information

- **Foundation Model:** Claude 3.5 Sonnet (Anthropic)
- **Usage:** Feedback aggregation, sentiment analysis, development area identification
- **Fine-tuning:** None

## Training Data Lineage

- Foundation model: Anthropic public training data
- Domain context: FPT Retail competency framework, performance criteria
- No real employee reviews used in model training

## Evaluation

- Summary accuracy: Human-rated ≥ 4/5
- Bias detection: Quarterly audit for systematic patterns
- Consistency: Cross-reviewer calibration checks

## Intended Use

- **Users:** HR managers, team leads
- **Context:** Quarterly/annual performance review cycles
- **Deployment:** AgentOps platform (tenant-isolated, HR-restricted access)

## Foreseeable Misuse

- Using AI summaries as final performance ratings without manager review
- Automated promotion/termination decisions based on AI output
- Comparing employees across protected characteristics

## Fairness Assessment

- **Critical:** This is a high-risk HR application under EU AI Act
- **Bias monitoring:** Output sentiment tracked per gender, age group, department
- **Mitigation:** AI provides draft only; manager must substantively edit
- **Regular audit:** Quarterly fairness review mandatory

## Human Oversight

- **Mode:** Override (mandatory) + Audit
- **Approval Gate:** Manager must review, edit, and sign off on every review
- **Stop Mechanism:** HR compliance can halt system if bias detected
- **Transparency:** Employees informed that AI assists in review preparation

## Residual Risk

- R003: PII leakage in review summaries (Residual: 10)
- Bias amplification: AI may reinforce existing biases in feedback data
- Legal risk: Non-compliant with local labor law if used as sole decision basis
