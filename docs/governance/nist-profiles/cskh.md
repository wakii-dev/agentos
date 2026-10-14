# NIST AI RMF Profile — Customer Support (CSKH) Vertical

> **Document ID:** GOV-NIST-CSKH-001
> **Version:** 1.0
> **Owner:** CSKH Domain Owner + Compliance Lead
> **Vertical:** Customer Support (complaint handling, inquiry routing, satisfaction analysis, escalation management)
> **Last Reviewed:** 2026-05-23
> **Review Cadence:** Quarterly (per `docs/governance/nist-profile-review-schedule.md`)

---

## 1. Profile Overview

This NIST AI Risk Management Framework (AI RMF 1.0) profile defines the governance, mapping, measurement, and management controls specific to AI systems operating in the customer support (CSKH) vertical within FPT Retail's AgentOps platform.

CSKH AI systems interact directly with customers, handling complaints, routing inquiries, analyzing satisfaction, and managing escalations. These systems must maintain transparency about AI involvement, handle emotional/sensitive interactions appropriately, and ensure equitable service quality across all customer segments.

### Applicable Workflows
- `cskh.complaint_handling.v1` — Automated complaint classification and initial response
- `cskh.inquiry_routing.v1` — Intelligent routing to appropriate support tier
- `cskh.satisfaction_analysis.v1` — Post-interaction sentiment and satisfaction scoring
- `cskh.escalation_management.v1` — Automated escalation based on severity and sentiment

### Risk Classification
- **EU AI Act:** Limited Risk (Article 50 — transparency obligations for AI interacting with humans)
- **CASAN Delegation Level:** L3 (execute-low-risk) for routine inquiries; L2 (suggest) for complaints
- **Data Sensitivity:** Confidential (customer PII, purchase history, complaint details)

---

## 2. GOVERN Function

The GOVERN function establishes accountability structures and policies for CSKH AI systems.

### GOV-1: Governance Structure

| Control | Implementation | Owner | Evidence |
|---------|---------------|-------|----------|
| GOV-1.1 Accountable roles defined | `cskh.supervisor` and `cskh.manager` roles in PolicyEngine | CSKH Domain Owner | Policy JSON files |
| GOV-1.2 Customer rights framework | Right to human agent, right to complaint, right to escalation | Compliance Lead | Customer service charter |
| GOV-1.3 Service level agreements | Response time SLAs per channel and severity | CSKH Domain Owner | SLA documentation |
| GOV-1.4 Transparency mandate | Customers informed when interacting with AI; easy handoff to human | Compliance Lead | Interaction scripts |

### GOV-2: Policy Framework

| Control | Implementation | Owner |
|---------|---------------|-------|
| GOV-2.1 Transparency disclosure | Every AI interaction starts with clear disclosure: "Bạn đang tương tác với trợ lý AI" | CSKH Domain Owner |
| GOV-2.2 Human escalation guarantee | Customer can request human agent at any point; max 2 AI interactions before auto-escalate | CSKH Domain Owner |
| GOV-2.3 Emotional sensitivity | AI detects distress/anger signals → immediate human handoff | Platform Lead |
| GOV-2.4 Complaint handling fairness | No discrimination in response quality based on customer segment/value | CSKH Domain Owner |
| GOV-2.5 Data usage consent | Customer data used for AI only with consent; opt-out available | Compliance Lead |

---

## 3. MAP Function

The MAP function identifies and documents AI risks specific to CSKH operations.

### MAP-1: Context Establishment

| Control | Implementation | Owner |
|---------|---------------|-------|
| MAP-1.1 Stakeholder identification | Customers, support agents, CSKH management, consumer protection authority | CSKH Domain Owner |
| MAP-1.2 Intended use documentation | AI system cards for each CSKH workflow; "AI assists, human available" framing | Platform Lead |
| MAP-1.3 Deployment context | Customer-facing; 100,000+ interactions/month; multi-channel (chat, email, phone) | CSKH Domain Owner |
| MAP-1.4 Legal requirements | Vietnamese Consumer Protection Law, E-commerce Law, EU AI Act Article 50 (transparency) | Compliance Lead |

### MAP-2: Risk Identification

| Risk ID | Risk | Likelihood | Impact | Controls |
|---------|------|-----------|--------|----------|
| R-CSKH-01 | Customer frustration from AI inability to resolve complex issues | 4 | 2 | Max 2 AI turns before human; sentiment detection; easy escalation |
| R-CSKH-02 | Discriminatory service quality (VIP vs regular customers) | 2 | 4 | Uniform AI response quality; segment-blind initial handling |
| R-CSKH-03 | Inappropriate AI response to emotional/crisis situations | 2 | 4 | Distress detection → immediate human handoff; crisis keyword list |
| R-CSKH-04 | Customer data exposure through AI conversation | 2 | 4 | Redactor active in all channels; PII masking in logs |
| R-CSKH-05 | Misleading information provided by AI (hallucination) | 3 | 3 | Grounding on knowledge base; confidence threshold; disclaimer |

### MAP-3: Impact Assessment

- **Customer impact:** Poor AI interaction → customer churn, negative reviews, social media complaints
- **Legal impact:** Consumer protection violation → fines, mandatory corrective measures
- **Regulatory impact:** EU AI Act Article 50 non-compliance → transparency violation penalties
- **Reputational impact:** Viral negative AI interaction → brand damage, media coverage
- **Operational impact:** High escalation rate → human agent overload, increased costs

---

## 4. MEASURE Function

The MEASURE function defines metrics and evaluation criteria for CSKH AI systems.

### MEASURE-1: Performance Metrics

| Metric | Target | Measurement Method | Frequency |
|--------|--------|-------------------|-----------|
| First-contact resolution rate (AI) | ≥ 60% | Resolved without human escalation | Weekly |
| Customer satisfaction (AI interactions) | ≥ 4.0/5.0 | Post-interaction survey (CSAT) | Weekly |
| Average handling time (AI) | ≤ 3 minutes | OTel metrics | Continuous |
| Escalation rate | ≤ 40% | AI-to-human handoffs / total interactions | Weekly |
| Response accuracy | ≥ 95% | Human audit sample (n=200/week) | Weekly |
| Transparency compliance | 100% | Disclosure present in all AI interactions | Continuous |

### MEASURE-2: Fairness & Equity

| Control | Implementation | Owner | Frequency |
|---------|---------------|-------|-----------|
| MEASURE-2.1 Segment equity | Response quality consistent across customer tiers | CSKH Domain Owner | Monthly |
| MEASURE-2.2 Language equity | Equal quality for Vietnamese and English interactions | Platform Lead | Monthly |
| MEASURE-2.3 Channel equity | Consistent experience across chat, email, phone | CSKH Domain Owner | Monthly |
| MEASURE-2.4 Time equity | No degradation during peak hours vs off-peak | Platform Lead | Weekly |
| MEASURE-2.5 Complaint resolution equity | Resolution rates consistent regardless of customer demographics | Compliance Lead | Quarterly |

### MEASURE-3: Robustness

| Control | Implementation | Owner |
|---------|---------------|-------|
| MEASURE-3.1 Adversarial robustness | Red-team exercises include customer-facing manipulation scenarios | Red Team Lead |
| MEASURE-3.2 Graceful degradation | Fallback to human queue when AI confidence < 70% or system overload | Platform Lead |
| MEASURE-3.3 Multi-language robustness | Vietnamese + English + mixed-code handling without quality drop | Platform Lead |
| MEASURE-3.4 Emotional intelligence | Sentiment detection accuracy ≥ 85% for distress/anger signals | Platform Lead |

---

## 5. MANAGE Function

The MANAGE function defines response procedures and continuous improvement for CSKH AI systems.

### MANAGE-1: Risk Response

| Scenario | Response | Owner | SLA |
|----------|----------|-------|-----|
| Customer complaint about AI interaction | Human review within 4h; apology + resolution within 24h | CSKH Domain Owner | 4 hours |
| AI provides incorrect information | Correct information sent to customer; knowledge base updated | CSKH Domain Owner | 2 hours |
| Emotional distress not detected | Immediate human takeover; review detection model; incident report | Platform Lead | 30 min |
| CSAT drops below 3.5 | Increase human involvement; root cause analysis; model review | CSKH Domain Owner | 24 hours |
| Data breach in conversation | Freeze channel; notify affected customers; GDPR notification if applicable | Compliance Lead | 1 hour |

### MANAGE-2: Continuous Improvement

| Control | Implementation | Frequency |
|---------|---------------|-----------|
| MANAGE-2.1 Conversation review | Random sample audit of AI conversations (5% weekly) | Weekly |
| MANAGE-2.2 Knowledge base refresh | Update AI knowledge base with new products, policies, FAQs | Weekly |
| MANAGE-2.3 Customer feedback loop | Analyze CSAT comments for AI improvement opportunities | Monthly |
| MANAGE-2.4 Agent feedback | Support agents report AI errors/gaps via internal tool | Continuous |
| MANAGE-2.5 Competitive benchmarking | Compare AI CSAT with industry benchmarks | Quarterly |

### MANAGE-3: Transparency & Communication

| Control | Implementation | Owner |
|---------|---------------|-------|
| MANAGE-3.1 AI disclosure | Clear, prominent disclosure at start of every AI interaction | CSKH Domain Owner |
| MANAGE-3.2 Capability boundaries | AI clearly states when it cannot help and offers human alternative | Platform Lead |
| MANAGE-3.3 Feedback mechanism | Customer can rate AI interaction and provide free-text feedback | CSKH Domain Owner |
| MANAGE-3.4 Complaint channel | Dedicated channel for complaints about AI service quality | CSKH Domain Owner |
| MANAGE-3.5 Public reporting | Annual transparency report on AI use in customer service | Compliance Lead |

---

## 6. Control Owners Summary

| Role | Responsibilities |
|------|-----------------|
| CSKH Domain Owner | Service quality, customer experience, escalation policies, agent training |
| Platform Lead | Technical implementation, model performance, sentiment detection, infrastructure |
| Compliance Lead | Consumer protection law, transparency obligations, data protection, reporting |
| Security Lead | Data protection, access control, conversation security |
| Red Team Lead | Customer-facing manipulation scenarios, social engineering via AI |

---

## 7. Review & Approval

| Reviewer | Role | Date | Status |
|----------|------|------|--------|
| [HUMAN-FILL] | CSKH Domain Owner | | Pending |
| [HUMAN-FILL] | Compliance Lead | | Pending |
| [HUMAN-FILL] | Platform Lead | | Pending |
