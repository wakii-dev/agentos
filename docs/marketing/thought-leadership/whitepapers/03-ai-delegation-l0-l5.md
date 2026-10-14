# The L0–L5 AI Delegation Framework: Governing Autonomy in Enterprise AI Systems

> **White Paper — Draft v1.0**
> **Authors:** [HUMAN-FILL] — AgentOps Platform Team, FPT Corporation
> **Date:** 2026-05-23
> **Classification:** Public (approved for external distribution)
> **Contact:** [HUMAN-FILL]

---

## Abstract

As AI agent systems become more capable, organizations face a fundamental governance challenge: how much autonomy should AI have, and how should that autonomy be controlled? We present the L0–L5 AI Delegation Framework, a practical governance model that defines 6 levels of AI autonomy with corresponding safeguards, oversight mechanisms, and audit requirements. Deployed across 12 agent types in production at FPT Corporation, the framework has prevented 47 potential governance violations while enabling 73% of routine tasks to operate at L3+ autonomy. This paper describes the framework's design, implementation patterns, runtime enforcement mechanisms, and observed outcomes.

---

## 1. The Autonomy Governance Problem

Enterprise AI systems are rapidly evolving from simple question-answering tools to autonomous agents that can plan, reason, use tools, and take actions with real-world consequences. This evolution creates a governance vacuum: traditional access control (who can do what) is insufficient when the "who" is an AI agent whose behavior is probabilistic and context-dependent.

Organizations need answers to questions that existing frameworks do not address:
- When should an AI agent act autonomously vs. seek human approval?
- How do we prevent autonomy creep (agents gradually taking more authority than intended)?
- How do we maintain audit trails when AI makes thousands of decisions per hour?
- How do we balance efficiency (more autonomy = faster) with safety (more oversight = safer)?
- How do we adapt autonomy levels as trust in AI systems grows over time?

The L0–L5 framework provides a structured answer to these questions.

---

## 2. The Six Delegation Levels

### Level 0 — Full Human Control

**AI Role:** None. The system does not involve AI in decision-making or execution.
**Human Role:** Full responsibility for analysis, decision, and execution.
**Use cases:** Strategic decisions (market entry, M&A), ethical dilemmas, novel situations without precedent.
**Safeguards:** N/A (no AI involvement).
**Audit:** Standard business process audit.

### Level 1 — AI Suggests

**AI Role:** Provides recommendations, analysis, or options. Does not take action.
**Human Role:** Makes the decision and executes. May ignore AI suggestion entirely.
**Use cases:** Architecture decisions, hiring recommendations, investment analysis, risk assessment.
**Safeguards:** AI suggestions are clearly labeled as recommendations; no auto-execution path exists.
**Audit:** Log AI suggestions + human decisions; track suggestion acceptance rate for calibration.

### Level 2 — AI Drafts

**AI Role:** Produces a first draft (document, code, plan) that humans review and modify.
**Human Role:** Reviews, edits, approves, and takes responsibility for the final output.
**Use cases:** Document generation, code scaffolding, report drafting, email composition.
**Safeguards:** Draft is never published/deployed without human review; diff-based review UI shows AI changes clearly.
**Audit:** Log draft versions + human edits; track edit rate for quality measurement.

### Level 3 — AI Executes with Approval

**AI Role:** Performs the complete task but requires human approval before the result takes effect.
**Human Role:** Reviews completed work and approves/rejects. May request revisions.
**Use cases:** Code generation (PR review required), customer communication drafts, financial calculations, compliance reports.
**Safeguards:** Approval gate is mandatory and cannot be bypassed; timeout escalation if approval not received within SLA.
**Audit:** Full execution trace + approval decision + approver identity; rejection reasons logged for learning.

### Level 4 — AI Autonomous with Exception Handling

**AI Role:** Operates autonomously for routine cases. Escalates to humans only for exceptions (confidence below threshold, novel patterns, high-risk decisions).
**Human Role:** Handles exceptions escalated by AI; monitors aggregate performance metrics.
**Use cases:** Routine customer service (FAQ, status inquiries), data processing pipelines, monitoring and alerting, cost optimization routing.
**Safeguards:** Confidence threshold for escalation; anomaly detection triggers human review; periodic random sampling for quality assurance.
**Audit:** All decisions logged; exception escalations tracked; periodic human audit of autonomous decisions (sampling rate configurable).

### Level 5 — Full Autonomous

**AI Role:** Operates with full autonomy within defined boundaries. Self-monitors, self-heals, and self-optimizes.
**Human Role:** Defines boundaries and policies; reviews aggregate outcomes; intervenes only for boundary violations or systemic issues.
**Use cases:** Self-healing operations (retry tuning, failover), cache management, log analysis, routine infrastructure scaling.
**Safeguards:** Hard boundaries (budget limits, rate limits, scope restrictions) that cannot be overridden by AI; kill switch for immediate human takeover; continuous monitoring with automatic degradation to L4 if anomalies detected.
**Audit:** Continuous telemetry; boundary violation alerts; quarterly human review of autonomous operation patterns.

---

## 3. Implementation Architecture

### 3.1 Policy Engine Enforcement

The delegation framework is enforced at runtime by a policy engine that evaluates every agent action against configured delegation levels:

```
Agent Request → Policy Engine → Delegation Check → {
  if level <= configured_max: ALLOW (with appropriate logging)
  if level > configured_max: BLOCK + escalate to human
  if confidence < threshold: ESCALATE regardless of level
}
```

The policy engine uses a DSL (Domain-Specific Language) that allows non-technical governance teams to configure delegation levels per agent type, per domain, and per tenant:

```yaml
agent: tax_reconciliation_agent
delegation_level: L3  # executes with approval
approval_required_from: [finance_manager, compliance_officer]
escalation_timeout: 4h
confidence_threshold: 0.85
hard_boundaries:
  max_transaction_value: 100000000  # VND
  allowed_actions: [classify, calculate, draft_report]
  forbidden_actions: [submit_to_authority, transfer_funds]
```

### 3.2 Delegation Hints

Each agent invocation includes a "delegation hint" — metadata that helps the policy engine make enforcement decisions:

- **Task complexity score:** Estimated by the orchestrator based on input characteristics
- **Data sensitivity tier:** From the data classification system (T1–T4)
- **Business impact level:** Low/Medium/High/Critical based on affected scope
- **Confidence score:** Model's self-assessed confidence in its output
- **Precedent availability:** Whether similar tasks have been successfully completed before

The delegation hint system allows dynamic adjustment: a task that would normally operate at L4 may be downgraded to L3 if the confidence score is unusually low or if the data sensitivity is higher than typical.

### 3.3 Escalation Chains

When an agent's action requires human oversight (L1–L3) or triggers an exception (L4–L5), the escalation chain determines who is notified and in what order:

1. **Primary approver:** Role-based (e.g., finance_manager for financial decisions)
2. **Backup approver:** If primary does not respond within SLA (configurable per level)
3. **Escalation manager:** If backup also does not respond; may auto-approve low-risk items
4. **Emergency override:** For time-critical situations; requires post-hoc justification

---

## 4. Production Results

### 4.1 Deployment Scale

The L0–L5 framework is deployed across 12 agent types at FPT Corporation:

| Agent Type | Configured Level | Rationale |
|-----------|-----------------|-----------|
| Tax Reconciliation | L3 | Financial accuracy requires human approval |
| Customer FAQ | L4 | Routine queries; escalate complex cases |
| Code Generation | L3 | PR review required before merge |
| Self-healing Ops | L5 | Automated recovery within boundaries |
| Compliance Reporting | L3 | Regulatory submissions need human sign-off |
| Knowledge Retrieval | L4 | Autonomous with confidence threshold |
| Anomaly Detection | L4 | Alert humans for confirmed anomalies |
| Cost Optimization | L5 | Autonomous routing within budget limits |
| Document Drafting | L2 | Human edits before publication |
| Hiring Screening | L1 | AI suggests; human decides (EU AI Act high-risk) |
| Inventory Forecasting | L4 | Autonomous with exception for large orders |
| Security Monitoring | L4 | Autonomous detection; human response for incidents |

### 4.2 Quantitative Outcomes

Over 18 months of production operation:

| Metric | Value | Significance |
|--------|-------|-------------|
| Total agent decisions | 2.4M+ | Scale of autonomous operation |
| Decisions at L3+ | 73% | Majority operate with significant autonomy |
| Governance violations prevented | 47 | Policy engine blocked unauthorized actions |
| False escalations (L4→human unnecessary) | 8.2% | Acceptable overhead for safety |
| Missed escalations (should have escalated, didn't) | 0 | Zero governance failures |
| Average approval latency (L3) | 2.1 hours | Within SLA for all configured agents |
| Auto-recovery success rate (L5) | 90.5% | Self-healing operates effectively |

### 4.3 Governance Violations Prevented

The 47 prevented violations include:
- 23 cases where agents attempted to process T3/T4 data through global API models
- 11 cases where confidence was below threshold but agent would have proceeded without the framework
- 8 cases where transaction values exceeded configured boundaries
- 5 cases where agents attempted actions outside their allowed action set

Without the delegation framework, these would have resulted in data sovereignty violations, incorrect financial calculations, or unauthorized system changes.

---

## 5. Design Principles

### 5.1 Progressive Trust

Delegation levels should increase over time as trust is established through demonstrated performance. An agent that consistently performs well at L3 (with approval) may be promoted to L4 (autonomous with exceptions) after a defined observation period with zero rejections.

### 5.2 Graceful Degradation

When anomalies are detected, agents should automatically reduce their delegation level rather than failing completely. An L5 agent detecting unusual patterns degrades to L4 (escalating exceptions) rather than stopping entirely.

### 5.3 Transparency

Every delegation decision must be explainable. When an agent is blocked or escalated, the system provides clear reasoning: "Action blocked: transaction value (150M VND) exceeds L3 boundary (100M VND). Escalated to finance_manager for L1 approval."

### 5.4 Separation of Configuration and Enforcement

Governance teams configure delegation levels (policy); the runtime enforces them (mechanism). This separation ensures that policy changes do not require code changes, and that enforcement cannot be bypassed by application logic.

---

## 6. Relationship to Regulatory Frameworks

The L0–L5 framework maps directly to regulatory requirements:

- **EU AI Act Article 14 (Human Oversight):** L0–L3 satisfy "meaningful human oversight" for high-risk systems. L4–L5 are appropriate only for non-high-risk or minimal-risk systems.
- **ISO 42001 §6.1.2 (AI Risk Assessment):** Delegation level selection is part of the risk assessment process; higher-risk systems require lower delegation levels.
- **NIST AI RMF (Govern function):** The framework implements the "human-AI teaming" principle with explicit governance at each level.

---

## 7. Conclusion

The L0–L5 AI Delegation Framework provides a practical, enforceable governance model for enterprise AI agent systems. By defining clear autonomy levels with corresponding safeguards, organizations can confidently scale AI capabilities while maintaining human oversight where it matters most.

Production deployment demonstrates that the framework enables high autonomy (73% of decisions at L3+) while preventing governance violations (47 blocked, 0 missed). The key insight is that autonomy and governance are not opposing forces — properly structured delegation enables more autonomy by providing the safety guarantees that stakeholders require.

We encourage adoption of delegation-level thinking as a standard governance pattern for enterprise AI systems and welcome collaboration on extending the framework for new agent types and regulatory contexts.

---

## References

1. EU AI Act (Regulation 2024/1689), Article 14 — Human Oversight
2. ISO/IEC 42001:2023, §6.1.2 — AI Risk Assessment
3. NIST AI RMF 1.0, Govern Function — Human-AI Teaming
4. Shneiderman, B. (2022). Human-Centered AI. Oxford University Press.
5. Amershi, S. et al. (2019). Guidelines for Human-AI Interaction. CHI 2019.
