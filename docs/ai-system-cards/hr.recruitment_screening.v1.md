# AI System Card — HR Recruitment Screening

> **System ID:** hr.recruitment_screening.v1
> **Risk Tier:** High Risk (Annex III — employment/HR domain, recruitment decisions)
> **Last Updated:** 2026-05-23

## Purpose

AI-assisted screening of job applications for FPT Retail positions. Extracts qualifications, matches against job requirements, and generates shortlist recommendations for recruiter review.

## Model Information

- **Foundation Model:** Claude 3.5 Sonnet (Anthropic)
- **Usage:** CV parsing, qualification matching, shortlist scoring
- **Fine-tuning:** None

## Training Data Lineage

- Foundation model: Anthropic public training data
- Domain context: FPT Retail job descriptions, competency frameworks
- No real candidate data used in model training

## Evaluation

- Qualification extraction accuracy: ≥ 95%
- Shortlist quality: Recruiter agreement rate ≥ 85%
- Bias metrics: Demographic parity monitored quarterly

## Intended Use

- **Users:** HR recruiters, hiring managers
- **Context:** High-volume recruitment campaigns
- **Deployment:** AgentOps platform (HR-restricted access)

## Foreseeable Misuse

- Automated rejection without human review
- Screening based on protected characteristics (age, gender, ethnicity)
- Using AI scores as sole hiring criterion

## Fairness Assessment

- **Critical:** Recruitment is explicitly listed in Annex III
- **Bias monitoring:** Selection rates tracked per gender, age bracket, education type
- **Mitigation:** AI provides ranking only; recruiter makes all decisions
- **Adverse impact analysis:** Quarterly 4/5ths rule check
- **Regular audit:** Mandatory annual fairness audit

## Human Oversight

- **Mode:** Override (mandatory) + Audit
- **Approval Gate:** Recruiter must review every AI recommendation
- **Stop Mechanism:** HR compliance can halt if adverse impact detected
- **Transparency:** Candidates informed of AI involvement per Article 50

## Residual Risk

- Discrimination risk: Proxy variables may encode protected characteristics
- R003: PII in candidate data (Residual: 10)
- Legal risk: Non-compliance with Vietnamese labor law anti-discrimination provisions
- Reputation risk: Public perception of AI-driven hiring
