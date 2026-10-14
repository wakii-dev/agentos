# ISO 42001 Internal Auditor Training Curriculum

> **Document ID:** AIMS-TRN-001
> **Version:** 1.0
> **Target Audience:** Internal auditors for AI Management System
> **Duration:** 16 hours (2 days) + 4 hours practice

---

## Module 1: ISO 42001 Fundamentals (2h)

**Objectives:** Understand the structure and intent of ISO/IEC 42001:2023.

### Content
- History: from ISO 27001 → ISO 42001 for AI systems
- AIMS scope: what makes AI management different from IT management
- Clause structure (4–10) + Annex A controls + Annex B guidance
- Relationship to ISO 27001, ISO 9001, EU AI Act

### Assessment
- Quiz: 10 MCQ on clause structure and key definitions (pass: 80%)

---

## Module 2: Clause-by-Clause Deep Dive (3h)

**Objectives:** Interpret each clause in the context of AgentOps platform.

### Content
- Clause 4: Context — stakeholders, scope, AI system inventory
- Clause 5: Leadership — policy, roles, commitment evidence
- Clause 6: Planning — risk assessment, objectives, change planning
- Clause 7: Support — competence, awareness, communication, documentation
- Clause 8: Operation — lifecycle, change management, outsourced processes
- Clause 9: Performance — monitoring, internal audit, management review
- Clause 10: Improvement — nonconformity, corrective action, continual improvement

### Assessment
- Map 5 AgentOps controls to their ISO 42001 clause (open-book exercise)

---

## Module 3: Annex A Controls for AI (2h)

**Objectives:** Understand AI-specific controls and their implementation.

### Content
- A.2–A.15 control objectives
- How controls differ from ISO 27001 Annex A
- Evidence types for each control (technical vs. documentary)
- Statement of Applicability: reading and auditing

### Assessment
- Given a control, identify 3 evidence sources in AgentOps codebase

---

## Module 4: Audit Principles & Ethics (1.5h)

**Objectives:** Apply ISO 19011 audit principles to AI system audits.

### Content
- 7 audit principles (integrity, fair presentation, due professional care, confidentiality, independence, evidence-based, risk-based)
- Auditor competence requirements
- Ethical considerations for AI audits (bias in sampling, automation bias)
- Conflict of interest management

### Assessment
- Scenario-based: identify ethical issues in 3 audit situations

---

## Module 5: Audit Techniques & Evidence Sampling (2h)

**Objectives:** Plan and execute evidence collection for AI systems.

### Content
- Sampling strategies: random, judgmental, systematic
- Evidence types: documents, records, interviews, observations, technical tests
- AI-specific techniques:
  - Code review for control implementation
  - Log analysis for audit trail completeness
  - Configuration review for security controls
  - Test execution for automated controls
- Using `services/iso42001/self_assess.py` as audit tool

### Assessment
- Design a sampling plan for 3 controls (given scope and population)

---

## Module 6: Finding Classification & Reporting (2h)

**Objectives:** Classify findings correctly and write actionable audit reports.

### Content
- Finding types: Major NC, Minor NC, Observation, Positive
- Writing findings: condition, criteria, cause, effect, recommendation
- Root cause vs. symptom identification
- Report structure: executive summary, scope, findings, conclusion
- Using `scripts/iso42001-finding-to-ticket.py` for tracking

### Assessment
- Write 2 findings from provided evidence (peer-reviewed)

---

## Module 7: Practice Audit Scenarios (2.5h)

**Objectives:** Apply skills in realistic scenarios.

### Scenarios
1. **Redactor bypass:** Evidence shows PII in LLM audit log. Trace control failure.
2. **Delegation level violation:** Agent executed L4 action without governance check. Audit the policy engine.
3. **Missing management review:** No minutes for Q1. Assess impact and classify finding.
4. **Cost overrun:** LLM spend 3x budget with no alert. Audit monitoring controls.
5. **Stale knowledge base:** RAG returning outdated information. Audit freshness controls.

### Assessment
- Complete 2 scenarios end-to-end (finding + classification + recommendation)

---

## Module 8: Audit Programme Management (1h)

**Objectives:** Plan and manage the annual audit programme.

### Content
- Annual audit programme design (risk-based frequency)
- Audit scheduling and resource allocation
- Follow-up audit planning
- Trend analysis and programme effectiveness
- Integration with improvement loop (`docs/governance/iso42001-improvement-loop.md`)

### Assessment
- Draft a quarterly audit plan for 1 clause (using template from `docs/governance/audit-drills/`)

---

## Assessment Rubric

| Criterion | Weight | Pass Threshold |
|-----------|--------|----------------|
| Module quizzes (1–3) | 30% | 80% average |
| Scenario exercises (7) | 30% | 2/2 scenarios acceptable |
| Finding writing (6) | 20% | Both findings correctly classified |
| Audit plan draft (8) | 20% | Plan covers scope, sampling, schedule |

**Overall pass:** ≥ 70% weighted score + all modules attended.

## Certification

Upon completion:
- Internal certificate issued (template: `docs/recruitment/auditor-certs/`)
- Added to approved internal auditor roster
- Annual refresher required (4h — new scenarios + regulation updates)
- Competence re-assessed every 2 years
