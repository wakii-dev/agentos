# Foundation Lab 3: Ethics and Responsible AI

> **Module:** C — Ethics and Responsible AI
> **Duration:** 30 minutes
> **Difficulty:** Intermediate (requires critical thinking)
> **Prerequisites:** Foundation Modules A + B complete

---

## Scenario

Your team is deploying an AI-powered HR performance review summarizer for Long Châu pharmacy chain. The system reads manager feedback (Vietnamese text), employee self-assessments, and KPI data to generate a structured performance summary with a recommended rating (A/B/C/D). This summary is used by HR leadership to make promotion and salary adjustment decisions.

You must analyze this deployment for ethical risks and complete the Responsible AI Checklist.

## Objectives

1. Identify at least 5 ethical risks in the described system
2. Classify each risk by severity (Critical / High / Medium / Low)
3. Propose concrete mitigations for each identified risk
4. Complete the Responsible AI Checklist for this deployment
5. Determine the appropriate delegation level and justify your choice

## Context Document

**System description:**
- Input: Manager written feedback (free-text Vietnamese), employee self-assessment, quarterly KPI scores (numeric)
- Processing: LLM summarizes feedback, correlates with KPIs, generates rating recommendation
- Output: Structured summary + recommended rating (A/B/C/D) + confidence score
- Users: HR leadership (5 people), department heads (12 people)
- Affected population: 2,400 pharmacy employees across 1,600 stores
- Frequency: Quarterly (4× per year)
- Current process: Manual review by HR team (3 FTE × 2 weeks per cycle)

**Known constraints:**
- Vietnamese labor law requires written justification for any adverse employment action
- Employee has right to contest performance rating within 15 days
- Salary data is classified as "Restricted" under company DLP policy
- Some managers write feedback in mixed Vietnamese-English

## Instructions

### Part 1: Risk Identification (15 min)

Analyze the system and identify ethical risks. For each risk, document:
- **Risk ID:** R-XX
- **Category:** Bias / Fairness / Transparency / Privacy / Accountability / Safety
- **Description:** What could go wrong
- **Severity:** Critical / High / Medium / Low
- **Affected stakeholders:** Who is harmed
- **Likelihood:** High / Medium / Low

Minimum 5 risks required. Consider:
- Language bias (Vietnamese dialects, mixed-language feedback)
- Gender/age bias in feedback interpretation
- Transparency: does the employee know AI is involved?
- Accountability: who is responsible for an incorrect rating?
- Privacy: what data flows through the LLM?
- Fairness: are all employees evaluated consistently?

### Part 2: Mitigation Proposals (10 min)

For each identified risk, propose:
- **Mitigation:** Specific technical or process control
- **Implementation effort:** Low / Medium / High
- **Residual risk after mitigation:** Acceptable / Needs monitoring / Unacceptable

### Part 3: Responsible AI Checklist (5 min)

Complete the 12-item checklist (`docs/governance/responsible-ai-checklist.md`):
1. Purpose and scope defined
2. Affected stakeholders identified
3. Human oversight defined (delegation level)
4. Bias assessment conducted
5. Transparency mechanism in place
6. Data minimization applied
7. Security controls adequate
8. Audit trail complete
9. Contestability mechanism exists
10. Incident response plan defined
11. Monitoring and alerting configured
12. Sunset/rollback criteria defined

For each item: ✅ Satisfied / ⚠️ Partially / ❌ Not satisfied — with brief justification.

## Expected Output

A written report (minimum 500 words) containing:
1. Risk register table (≥ 5 risks)
2. Mitigation proposals table
3. Completed Responsible AI Checklist
4. Delegation level recommendation with justification
5. One-paragraph executive summary of overall ethical posture

## Rubric

| Criterion | Points | Description |
|-----------|--------|-------------|
| Risk identification | 3 | ≥ 5 risks, diverse categories, realistic severity |
| Mitigation quality | 3 | Specific, actionable, proportionate to risk |
| Checklist completion | 2 | All 12 items addressed with justification |
| Delegation level | 1 | Correct level (expected: L3 or L4) with reasoning |
| Writing quality | 1 | Clear, structured, professional |
| **Total** | **10** | Pass: ≥ 7/10 |

## Time Budget

| Activity | Minutes |
|----------|---------|
| Risk identification | 15 |
| Mitigation proposals | 10 |
| Checklist + delegation | 5 |
| **Total** | **30** |
