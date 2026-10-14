# Validator Engineer — Job Description

> **Document ID:** CASAN-HR-001
> **Version:** 1.0
> **Created:** 2026-05-23
> **Owner:** Engineering Manager
> **Status:** `[DEFERRED-HUMAN]` — Hiring blocked pending HR action

---

## Role Summary

The Validator Engineer ensures AI system quality through golden dataset curation, adversarial testing, eval harness development, and LLM-as-judge methodology. Reports to Engineering Manager; partners with Security & Compliance Lead and AgentOps Engineers.

## Team Composition

| Level | Headcount | Experience |
|-------|-----------|------------|
| L3 (Lead) | 1 | 6+ years |
| L2 (Mid) | 2 | 3–5 years |
| **Total** | **3 FTE** | |

---

## L1 — Junior Validator Engineer (1–2 years)

### Responsibilities
- Curate and extend golden datasets for existing domain packs (≥30 cases per sprint)
- Execute regression test suites and report anomalies
- Maintain adversarial corpus entries per OWASP Agentic categories
- Document test case rationale and expected outputs
- Participate in LLM-as-judge scoring sessions

### Must-Haves
- Python proficiency (pytest, data manipulation)
- Understanding of LLM prompt engineering basics
- Familiarity with JSON Schema validation
- Attention to detail in data labeling/annotation
- Basic statistics (precision, recall, F1)

### Nice-to-Haves
- Experience with NLP evaluation metrics (BLEU, ROUGE, BERTScore)
- Exposure to OWASP Top 10 (web or LLM)
- Prior QA/test automation experience

### Growth Path
- L1 → L2: Lead a domain pack golden dataset end-to-end; demonstrate statistical sampling design

### Deliverables Expected
- Extend golden datasets: +30 cases/sprint for assigned domain
- Maintain adversarial corpus entries (monthly refresh)
- Run regression suites, file bug reports for regressions

---

## L2 — Mid Validator Engineer (3–5 years)

### Responsibilities
- Design golden datasets for new domain packs (300+ cases, 5 categories)
- Develop and maintain eval harness extensions (new validators, scoring functions)
- Implement LLM-as-judge rubrics and calibrate inter-rater agreement
- Curate attack corpus aligned with OWASP Agentic Top 10 updates
- Define statistical sampling strategies for large-scale eval
- Mentor L1 engineers

### Must-Haves
- Strong Python (pytest, pytest-xdist, async patterns)
- Eval framework experience (custom harnesses, CI integration)
- Prompt engineering: system prompt design, few-shot, chain-of-thought
- OWASP Agentic Top 10 familiarity (attack categories, mitigations)
- Statistical sampling and hypothesis testing
- LLM-as-judge methodology (rubric design, calibration)

### Nice-to-Haves
- Experience with red-teaming LLM systems
- Knowledge of CSA MAESTRO threat layers
- ISO 42001 awareness
- Experience with OpenAI Evals, DeepEval, or similar frameworks

### Growth Path
- L2 → L3: Own cross-domain eval strategy; publish internal methodology; lead team of 2+

### Deliverables Expected
- Design golden datasets: 300+ cases per new domain pack
- Extend eval harness: new validator functions, scoring pipelines
- Attack corpus curation: quarterly refresh aligned with threat landscape
- LLM-as-judge rubrics: design + calibrate for ≥2 domains
- Regression suite ownership: 100% pass rate before deploy

---

## L3 — Lead Validator Engineer (6+ years)

### Responsibilities
- Define and own the validation strategy across all domain packs
- Architect eval harness extensions and LLM-as-judge framework
- Set quality gates: golden dataset pass rate, drift detection thresholds
- Partner with Security & Compliance Lead on adversarial testing roadmap
- Drive adoption of Responsible AI Checklist (AIMS-RAI-001) in workflows
- Represent validation in Change Advisory Board (Phase 2)
- Hire, mentor, and grow the Validator team
- Report quality metrics to Engineering Manager and CAIXO

### Must-Haves
- All L2 must-haves at expert level
- Team leadership experience (2+ direct reports)
- Eval strategy design at organizational scale
- Deep understanding of LLM failure modes (hallucination, drift, bias)
- OWASP Agentic + CSA MAESTRO comprehensive knowledge
- Statistical process control (SPC) for AI quality monitoring
- Experience defining and enforcing quality gates in CI/CD

### Nice-to-Haves
- Published research or talks on AI evaluation/testing
- ISO 42001 / SOC 2 audit experience
- Experience with model monitoring platforms (Arize, WhyLabs, custom)
- Red team leadership

### Growth Path
- L3 → Principal/Staff: Cross-org eval strategy; external thought leadership

### Deliverables Expected
- Validation strategy document (annual, quarterly refresh)
- Golden dataset standard enforcement (100% pass = deploy gate)
- Eval harness architecture decisions (ADRs)
- Team hiring and onboarding (L1/L2 growth plans)
- Quarterly threat landscape review → corpus update plan
- Quality metrics reporting (weekly to EM, monthly to CAIXO)

---

## Compensation

`[HR FILL]` — Benchmark against: ML Engineer, QA Lead, Security Engineer roles in Vietnam market.

## Reporting Structure

```
Engineering Manager
└── L3 Validator Lead
    ├── L2 Validator Engineer
    └── L2 Validator Engineer
```

**Cross-functional partners:** Security & Compliance Lead, AgentOps Engineers, Domain Pack Owners.

## Hiring Status

`[DEFERRED-HUMAN]` — 3 FTE (1 L3 + 2 L2). Artifacts ready for HR to begin sourcing.
