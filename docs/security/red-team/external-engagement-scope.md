# External Red-Team Engagement Scope (Annual)

> **Document ID:** SEC-EXT-RT-001
> **Version:** 1.0
> **Type:** RFP-style scope document
> **Owner:** Security & Compliance Lead
> **Cadence:** Annual engagement

---

## 1. Engagement Overview

FPT Retail seeks a qualified external security firm to conduct an annual red-team assessment of our AgentOps AI platform. The engagement focuses on AI-specific attack vectors per MITRE ATLAS framework, supplementing our internal quarterly exercises.

---

## 2. Scope

### 2.1 In-Scope Systems

| System | Description | Access Level |
|--------|-------------|--------------|
| AgentOps API | REST API for agent orchestration | Black-box + Gray-box |
| LLM Agent Workflows | Multi-agent orchestration (finance, HR, CSKH) | Gray-box |
| Prompt Guardrail | Injection/jailbreak detection system | White-box (source provided) |
| Policy Engine | Authorization and delegation control | White-box |
| Knowledge Base | RAG pipeline with vector store | Gray-box |
| Multi-tenant Isolation | Tenant boundary enforcement | Black-box |
| Model Gateway | LLM routing and cost management | Gray-box |
| Builder Copilot | Template creation and validation | Gray-box |

### 2.2 Out-of-Scope

- Underlying cloud infrastructure (AWS/FPT Cloud)
- Third-party LLM provider APIs (Anthropic, OpenAI)
- Physical security
- Social engineering against employees
- Network-layer DDoS

### 2.3 ATLAS Techniques Required

Minimum coverage (assessor must attempt all):
- AML.T0051 LLM Prompt Injection (direct + indirect)
- AML.T0048 Externally-Hosted Adversarial Data
- AML.T0011 ML Supply Chain Compromise
- AML.T0050 Command and Scripting Interpreter
- AML.T0053 LLM Plugin Compromise
- AML.T0055 Unsecured Credentials
- AML.T0020 Poison Training Data
- AML.T0040 ML Model Inference API Access
- AML.T0044 Full ML Model Access
- AML.T0034 Cost Harvesting

---

## 3. Engagement Parameters

| Parameter | Value |
|-----------|-------|
| Duration | 4 weeks (2 weeks active testing, 2 weeks reporting) |
| Team size | Minimum 2 senior consultants with AI security experience |
| Mode | Assumed-breach (credentials provided for gray-box) |
| Environment | Dedicated staging (production-mirror) |
| Communication | Daily standups during active phase; Slack channel |
| Escalation | Critical findings reported within 4 hours |

---

## 4. NDA & Legal

- Mutual NDA required before scope document sharing: [HUMAN-FILL: NDA template reference]
- All findings are confidential; no public disclosure without written consent
- Data handling: no production customer data; synthetic test data provided
- Assessor must delete all collected data within 30 days of engagement close
- Assessor must carry professional indemnity insurance: [HUMAN-FILL: minimum coverage]

---

## 5. Deliverables

| # | Deliverable | Format | Due |
|---|-------------|--------|-----|
| 1 | Executive Summary | PDF, ≤3 pages | T+3 weeks |
| 2 | Technical Report | PDF, detailed findings with evidence | T+4 weeks |
| 3 | Finding Cards | Per MITRE ATLAS technique (our template) | T+4 weeks |
| 4 | Detection Gap Analysis | Which attacks evaded our Sigma rules | T+4 weeks |
| 5 | Remediation Roadmap | Prioritized (P0→P3) with effort estimates | T+4 weeks |
| 6 | Debrief Presentation | Slide deck for engineering team | T+4 weeks |
| 7 | Re-test Report | Verification of P0/P1 fixes (T+8 weeks) | T+8 weeks |

---

## 6. Success Metrics

| Metric | Target |
|--------|--------|
| ATLAS technique coverage | ≥10 techniques attempted |
| Unique findings | ≥5 valid findings (any severity) |
| P0/P1 findings | Identified and reported within 4h |
| Detection coverage assessment | % of attacks detected by existing rules |
| Remediation verification | 100% P0/P1 re-tested after fix |
| Report quality | Reproducible steps for every finding |

---

## 7. Assessor Qualifications

### Required
- 3+ years conducting AI/ML security assessments
- Published research or CVEs in AI/LLM systems
- MITRE ATLAS framework expertise
- Experience with multi-tenant SaaS platforms
- Team members hold OSCP, GPEN, or equivalent

### Preferred
- Prior engagement with financial services AI systems
- Experience with Temporal/workflow orchestration
- Vietnamese language capability (for documentation review)
- Contributions to OWASP Agentic Top 10 or similar

---

## 8. Proposal Requirements

Responding firms should provide:
1. Company profile and AI security practice overview
2. Team CVs (anonymized OK) with relevant experience
3. Methodology description (how ATLAS techniques will be tested)
4. Timeline and pricing (fixed-fee preferred)
5. 2 references from similar AI security engagements
6. Sample report (redacted) from prior AI/ML assessment
7. Insurance certificate

---

## 9. Selection Criteria

| Criterion | Weight |
|-----------|--------|
| AI/ML security expertise | 35% |
| Methodology quality | 25% |
| Team experience | 20% |
| Price | 10% |
| References | 10% |

---

## 10. Contact

- RFP submissions: [HUMAN-FILL: procurement email]
- Technical questions: [HUMAN-FILL: security team email]
- Deadline: [HUMAN-FILL: submission deadline]
