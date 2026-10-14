# CASAN Diagnostic — 40-Question Assessment Template

> **Version:** 1.0
> **Purpose:** Structured assessment tool for customer-discovery workshops. Evaluates an organization's AI maturity across 8 CASAN dimensions, producing a 1–5 score per axis.
> **Usage:** Printable MD for in-person workshops; also available as web tool at `/diagnostic/`
> **Duration:** 60–90 minutes (facilitated workshop) or 30 minutes (self-service)

---

## Customer Selection Criteria

Before administering the diagnostic, verify the customer meets minimum engagement criteria:

| Criterion | Minimum | Ideal |
|-----------|---------|-------|
| Annual revenue | ≥ ₫500B (~$20M USD) | ≥ ₫2T |
| IT headcount | ≥ 20 engineers | ≥ 50 |
| AI awareness | Leadership acknowledges AI opportunity | Active AI exploration/POC |
| Data maturity | Structured data in databases (not just Excel) | Data warehouse or lake |
| Budget authority | Identified sponsor with budget | Approved AI budget line |
| Timeline | Willing to commit 8–12 weeks for pilot | Immediate start possible |
| Industry | Manufacturing, retail, finance, healthcare, logistics | FPT existing relationship |
| Pain point | Identifiable manual process costing ≥ 5 FTE | Quantified cost of inaction |

---

## Scoring Guide

Each question uses a 1–5 Likert scale:
- **1 — Not started:** No awareness or capability in this area
- **2 — Ad hoc:** Some awareness, no formal process or tooling
- **3 — Defined:** Formal process exists but inconsistently applied
- **4 — Managed:** Process consistently applied, measured, and improved
- **5 — Optimized:** Industry-leading, continuously innovating, measurable outcomes

---

## Axis 1: Architecture (5 questions)

### Q1. Platform Foundation
**Question:** Does your organization have a centralized platform for AI/ML workloads, or are AI initiatives siloed across teams?

| Score | Interpretation |
|-------|---------------|
| 1 | No AI platform; individual teams use ad-hoc tools |
| 2 | Some shared infrastructure (e.g., shared GPU cluster) but no platform |
| 3 | Platform exists but limited adoption; most teams still use own tools |
| 4 | Centralized platform with >50% adoption; standard APIs and deployment |
| 5 | Unified platform with >90% adoption; self-service, multi-tenant, observable |

**Follow-up probe:** What percentage of AI workloads run on the centralized platform vs. shadow IT?

### Q2. API and Integration Layer
**Question:** How are AI capabilities exposed to business applications? Direct model calls, or through a managed API layer?

| Score | Interpretation |
|-------|---------------|
| 1 | No API layer; direct notebook/script execution |
| 2 | Some REST APIs but no versioning, auth, or rate limiting |
| 3 | Managed API gateway with basic auth; manual deployment |
| 4 | Full API lifecycle management; versioning, monitoring, auto-scaling |
| 5 | Self-service API creation; automatic documentation; consumer-driven contracts |

**Follow-up probe:** How long does it take to expose a new AI capability as a production API?

### Q3. Modularity and Reuse
**Question:** Can AI components (models, pipelines, agents) be reused across different business domains, or is each implementation bespoke?

| Score | Interpretation |
|-------|---------------|
| 1 | Every implementation is built from scratch |
| 2 | Some code reuse via copy-paste; no formal component library |
| 3 | Shared libraries exist but poorly documented; adoption varies |
| 4 | Component registry with versioning; >50% reuse rate for new projects |
| 5 | Domain-pack architecture; new use cases assembled from existing components in days |

**Follow-up probe:** What is your average time-to-production for a new AI use case?

### Q4. Infrastructure Sovereignty
**Question:** Where do your AI workloads run? Public cloud only, hybrid, or on-premises? How much control do you have over the infrastructure?

| Score | Interpretation |
|-------|---------------|
| 1 | No dedicated AI infrastructure; using SaaS tools only |
| 2 | Public cloud with basic setup; no IaC, manual provisioning |
| 3 | IaC-managed cloud infrastructure; some on-prem for sensitive workloads |
| 4 | Hybrid with clear data residency policies; Kubernetes-based orchestration |
| 5 | Full sovereignty: can run entirely on-prem if needed; multi-cloud capable |

**Follow-up probe:** What are your data residency requirements? Any regulatory constraints on where AI processes data?

### Q5. Observability
**Question:** Can you see what your AI systems are doing in real-time? Traces, metrics, logs, cost attribution?

| Score | Interpretation |
|-------|---------------|
| 1 | No observability for AI workloads; "black box" |
| 2 | Basic logging (stdout); no structured metrics or traces |
| 3 | Metrics dashboards exist but incomplete; no AI-specific instrumentation |
| 4 | Full observability: traces per request, cost per query, quality metrics |
| 5 | Proactive: anomaly detection, auto-alerting, self-healing capabilities |

**Follow-up probe:** If an AI system produces a wrong answer, how quickly can you identify the root cause?

---

## Axis 2: Data (5 questions)

### Q6. Data Quality Standards
**Question:** Do you have formal data quality standards (completeness, accuracy, timeliness, consistency) applied to AI training and inference data?

| Score | Interpretation |
|-------|---------------|
| 1 | No data quality standards; "garbage in, garbage out" accepted |
| 2 | Informal quality checks by individual data engineers |
| 3 | Formal standards defined but enforcement is manual and inconsistent |
| 4 | Automated quality gates in data pipelines; dashboards tracking quality metrics |
| 5 | Continuous quality monitoring with auto-remediation; quality SLAs enforced |

**Follow-up probe:** What happens when data quality drops below threshold? Is there an automated response?

### Q7. Data Governance and Lineage
**Question:** Can you trace where data comes from, how it's transformed, and where it's used in AI systems?

| Score | Interpretation |
|-------|---------------|
| 1 | No data lineage tracking; unclear data origins |
| 2 | Manual documentation of data flows; quickly outdated |
| 3 | Automated lineage for some pipelines; gaps in coverage |
| 4 | Full lineage tracking; impact analysis possible for schema changes |
| 5 | Real-time lineage with automated impact alerts; regulatory compliance built-in |

**Follow-up probe:** If a source system changes its schema, how quickly do you detect the impact on downstream AI models?

### Q8. Data Privacy and Protection
**Question:** How do you handle PII and sensitive data in AI pipelines? Redaction, anonymization, access control?

| Score | Interpretation |
|-------|---------------|
| 1 | No PII handling; sensitive data flows freely through AI systems |
| 2 | Manual redaction for known sensitive fields; no systematic approach |
| 3 | Automated PII detection for some data types; access control exists |
| 4 | Comprehensive redaction policies; per-field sensitivity classification; audit trail |
| 5 | Zero-trust data access; differential privacy; automated compliance reporting |

**Follow-up probe:** Can you demonstrate to a regulator exactly what personal data your AI systems have accessed in the last 30 days?

### Q9. Data Freshness and Timeliness
**Question:** How current is the data your AI systems use? Real-time, daily batch, or stale?

| Score | Interpretation |
|-------|---------------|
| 1 | Data is weeks/months old; no refresh mechanism |
| 2 | Daily batch updates for some sources; others are stale |
| 3 | Most data refreshed daily; some near-real-time for critical sources |
| 4 | Streaming ingestion for critical data; freshness SLAs defined and monitored |
| 5 | Real-time data with staleness detection; auto-refresh triggers; freshness guarantees |

**Follow-up probe:** What is the maximum acceptable data staleness for your most critical AI use case?

### Q10. Business Outcomes Measurement
**Question:** Do you measure the business impact of AI systems (ROI, cost savings, revenue uplift) or just technical metrics (accuracy, latency)?

| Score | Interpretation |
|-------|---------------|
| 1 | No measurement of AI business impact |
| 2 | Anecdotal evidence of value; no formal measurement |
| 3 | Some KPIs defined but measurement is manual and infrequent |
| 4 | Automated business outcome tracking; regular reporting to leadership |
| 5 | Real-time business impact dashboards; AI investment decisions data-driven |

**Follow-up probe:** Can you quantify the ROI of your top AI initiative in VND/year?

---

## Axis 3: Agent & Tool (5 questions)

### Q11. Agent Capabilities
**Question:** Do your AI systems operate as autonomous agents (taking actions, using tools) or only as passive responders (Q&A, classification)?

| Score | Interpretation |
|-------|---------------|
| 1 | AI is passive only: chatbots, classifiers, no autonomous action |
| 2 | Some AI-triggered actions but fully human-supervised (every action approved) |
| 3 | Agents can take low-risk actions autonomously; high-risk requires approval |
| 4 | Multi-step agent workflows with clear delegation levels; tool use orchestrated |
| 5 | Autonomous multi-agent systems with self-correction, debate, and optimization |

**Follow-up probe:** What is the most complex autonomous action your AI systems currently take?

### Q12. Tool Integration
**Question:** Can your AI agents interact with enterprise systems (ERP, CRM, databases, APIs) through structured tool interfaces?

| Score | Interpretation |
|-------|---------------|
| 1 | No tool integration; AI operates on static data only |
| 2 | Manual integration with 1–2 systems; brittle, custom code |
| 3 | Structured tool interfaces for key systems; some standardization |
| 4 | Tool registry with versioning; >10 tools available; sandbox testing |
| 5 | MCP-like protocol; self-describing tools; dynamic discovery; security sandboxing |

**Follow-up probe:** How many enterprise systems can your AI agents currently interact with?

### Q13. Agent Evaluation
**Question:** How do you measure whether your AI agents are performing well? Golden datasets, A/B tests, production monitoring?

| Score | Interpretation |
|-------|---------------|
| 1 | No evaluation; "it seems to work" |
| 2 | Manual spot-checking by developers |
| 3 | Golden datasets exist for some agents; periodic evaluation |
| 4 | Automated evaluation in CI/CD; regression detection; multiple metrics |
| 5 | Continuous production evaluation; LLM-as-judge; statistical rigor; trend analysis |

**Follow-up probe:** If agent quality degrades by 5%, how quickly would you detect it?

### Q14. Agent Lifecycle Management
**Question:** How do you manage agent versions, updates, rollbacks, and deprecation?

| Score | Interpretation |
|-------|---------------|
| 1 | No versioning; agents updated in-place with no rollback |
| 2 | Git-based versioning but manual deployment; rollback is "redeploy old version" |
| 3 | CI/CD for agent deployment; canary releases for some agents |
| 4 | Full lifecycle: versioning, canary, rollback, A/B, deprecation notices |
| 5 | Self-managing: auto-rollback on quality degradation; zero-downtime updates |

**Follow-up probe:** What is your mean time to rollback a problematic agent update?

### Q15. Agent Security
**Question:** How do you protect against prompt injection, privilege escalation, and other agent-specific security threats?

| Score | Interpretation |
|-------|---------------|
| 1 | No awareness of agent-specific security threats |
| 2 | Aware of risks but no systematic defenses |
| 3 | Input validation and output filtering for some agents |
| 4 | Comprehensive security: adversarial testing, privilege separation, monitoring |
| 5 | Red-team exercises; continuous adversarial evaluation; zero-trust agent architecture |

**Follow-up probe:** Have you conducted adversarial testing (prompt injection, jailbreak) on your AI agents?

---

## Axis 4: Orchestration & Harness (5 questions)

### Q16. Workflow Orchestration
**Question:** How are multi-step AI workflows managed? Manual scripts, workflow engines, or intelligent orchestration?

| Score | Interpretation |
|-------|---------------|
| 1 | Manual scripts; no workflow engine |
| 2 | Basic workflow engine (cron + scripts) with no retry or error handling |
| 3 | Proper workflow engine (Airflow, Temporal) with retry and monitoring |
| 4 | Intelligent orchestration: dynamic routing, conditional branching, human-in-loop |
| 5 | Self-optimizing: learns from execution patterns; auto-scales; cost-aware routing |

**Follow-up probe:** What happens when a step in your AI workflow fails? Is recovery automatic?

### Q17. Evaluation Harness
**Question:** Do you have a systematic framework for evaluating AI system quality before and after deployment?

| Score | Interpretation |
|-------|---------------|
| 1 | No evaluation framework; deploy and hope |
| 2 | Ad-hoc testing before deployment; no post-deployment monitoring |
| 3 | Pre-deployment evaluation with golden datasets; basic post-deploy monitoring |
| 4 | Comprehensive eval harness: pre-deploy gates, post-deploy sampling, regression alerts |
| 5 | Continuous evaluation: production traffic sampling, LLM-as-judge, statistical significance |

**Follow-up probe:** What is your false positive rate for quality alerts? Do you suffer from alert fatigue?

### Q18. CI/CD for AI
**Question:** Is your AI deployment pipeline automated? How long from code commit to production?

| Score | Interpretation |
|-------|---------------|
| 1 | Manual deployment; days to weeks from change to production |
| 2 | Some automation but manual gates; hours to deploy |
| 3 | Automated CI/CD with quality gates; deploy in <1 hour |
| 4 | Full automation: commit → test → eval → canary → production in minutes |
| 5 | GitOps with auto-rollback; feature flags; progressive delivery; zero-downtime |

**Follow-up probe:** What is your deployment frequency for AI components? Daily? Weekly? Monthly?

### Q19. Cost Management
**Question:** Do you track and optimize AI infrastructure and API costs? Per-query, per-tenant, per-use-case attribution?

| Score | Interpretation |
|-------|---------------|
| 1 | No cost tracking for AI workloads |
| 2 | Monthly cloud bill reviewed; no per-workload attribution |
| 3 | Per-service cost tracking; manual optimization efforts |
| 4 | Per-query cost attribution; automated anomaly detection; optimization recommendations |
| 5 | Real-time cost optimization: model routing, caching, auto-scaling based on cost/quality tradeoff |

**Follow-up probe:** What is your cost per AI-processed transaction? Is it trending up or down?

### Q20. Scalability
**Question:** Can your AI systems handle 10× current load without architectural changes?

| Score | Interpretation |
|-------|---------------|
| 1 | System breaks at 2× current load |
| 2 | Can handle 2–3× with manual intervention |
| 3 | Auto-scaling for compute; some bottlenecks at data layer |
| 4 | Horizontally scalable; tested at 10× load; graceful degradation |
| 5 | Elastic: scales to any load; multi-region; disaster recovery tested |

**Follow-up probe:** What is your peak-to-average load ratio? How do you handle seasonal spikes?

---

## Axis 5: Governance (5 questions)

### Q21. AI Policy
**Question:** Does your organization have a formal AI policy covering acceptable use, risk management, and accountability?

| Score | Interpretation |
|-------|---------------|
| 1 | No AI policy exists |
| 2 | Informal guidelines; not enforced |
| 3 | Formal policy exists but awareness is low; enforcement inconsistent |
| 4 | Policy well-communicated; training provided; compliance monitored |
| 5 | Living policy: regularly updated, integrated into workflows, automated enforcement |

**Follow-up probe:** When was your AI policy last updated? Who is accountable for AI decisions?

### Q22. Risk Management
**Question:** Do you systematically identify, assess, and mitigate risks specific to AI systems?

| Score | Interpretation |
|-------|---------------|
| 1 | No AI-specific risk management |
| 2 | Risks discussed informally; no register or tracking |
| 3 | Risk register exists; periodic review; some mitigations in place |
| 4 | Comprehensive risk management: automated risk indicators, regular review, mitigation tracking |
| 5 | Proactive: threat modeling for every new AI system; continuous risk monitoring; near-miss tracking |

**Follow-up probe:** How many AI-specific risks are in your risk register? When was the last risk review?

### Q23. Audit Trail
**Question:** Can you reconstruct every AI decision your systems have made? Who requested it, what data was used, what was the output?

| Score | Interpretation |
|-------|---------------|
| 1 | No audit trail for AI decisions |
| 2 | Basic logging but incomplete; cannot reconstruct decisions |
| 3 | Structured audit logs for some systems; retention policy exists |
| 4 | Complete audit trail: input, output, model version, confidence, human override |
| 5 | Tamper-evident audit; real-time compliance monitoring; regulatory-ready export |

**Follow-up probe:** If a regulator asks "why did your AI make this decision 6 months ago," can you answer?

### Q24. Human Oversight
**Question:** How do you ensure humans remain in control of AI decisions, especially high-risk ones?

| Score | Interpretation |
|-------|---------------|
| 1 | No human oversight; AI operates autonomously without checks |
| 2 | Human review for some decisions but no formal framework |
| 3 | Delegation levels defined; high-risk decisions require approval |
| 4 | Systematic HITL: delegation matrix, approval workflows, override capability |
| 5 | Adaptive oversight: AI suggests delegation level; human can always override; escalation paths clear |

**Follow-up probe:** What is the highest-risk decision your AI makes autonomously today?

### Q25. Compliance Readiness
**Question:** Are you prepared for AI-specific regulations (EU AI Act, Vietnamese PDPD, industry-specific)?

| Score | Interpretation |
|-------|---------------|
| 1 | No awareness of AI regulations |
| 2 | Aware of regulations but no preparation |
| 3 | Gap analysis done; some controls in place |
| 4 | Compliance program active; evidence collection automated; regular self-assessment |
| 5 | Certification-ready (ISO 42001 or equivalent); proactive regulatory engagement |

**Follow-up probe:** Have you conducted a gap analysis against ISO 42001 or EU AI Act requirements?

---

## Axis 6: Roles & Skills (5 questions)

### Q26. AI Team Structure
**Question:** Do you have dedicated roles for AI operations (MLOps, AI governance, prompt engineering) or is AI a side responsibility?

| Score | Interpretation |
|-------|---------------|
| 1 | No dedicated AI roles; developers do AI as side project |
| 2 | 1–2 data scientists; no dedicated ops or governance roles |
| 3 | Dedicated AI team but missing key roles (no MLOps, no governance) |
| 4 | Full team: data scientists, ML engineers, MLOps, AI governance, prompt engineers |
| 5 | Mature org: specialized roles, career paths, training programs, community of practice |

**Follow-up probe:** How many FTEs are dedicated to AI operations (not development)?

### Q27. AI Training and Certification
**Question:** Do your engineers receive formal training on AI tools, responsible AI, and security?

| Score | Interpretation |
|-------|---------------|
| 1 | No AI training; self-taught only |
| 2 | Occasional workshops or conference attendance |
| 3 | Formal training program exists but optional; low completion rate |
| 4 | Mandatory training with certification; regular updates; high completion |
| 5 | Continuous learning: certification program, co-certs, community of practice, mentoring |

**Follow-up probe:** What percentage of engineers working on AI have completed formal AI training?

### Q28. Knowledge Management
**Question:** How do you capture and share AI knowledge (best practices, lessons learned, patterns) across teams?

| Score | Interpretation |
|-------|---------------|
| 1 | Knowledge in individual heads; no documentation |
| 2 | Some documentation but scattered and outdated |
| 3 | Central knowledge base exists; contribution is voluntary |
| 4 | Active knowledge management: templates, playbooks, regular updates, search |
| 5 | AI-powered knowledge system: auto-ingestion, semantic search, freshness monitoring |

**Follow-up probe:** How long does it take a new team member to become productive on AI projects?

### Q29. Cross-Functional Collaboration
**Question:** How well do AI teams collaborate with business stakeholders, legal, compliance, and security?

| Score | Interpretation |
|-------|---------------|
| 1 | AI team works in isolation; no business engagement |
| 2 | Occasional meetings with business; reactive to requests |
| 3 | Regular cadence with business stakeholders; joint planning |
| 4 | Embedded model: AI engineers sit with business teams; shared OKRs |
| 5 | Fully integrated: business defines outcomes, AI team delivers; joint accountability |

**Follow-up probe:** Who defines the success criteria for AI projects — the AI team or the business?

### Q30. Talent Pipeline
**Question:** Can you attract, develop, and retain AI talent? Is there a career path for AI specialists?

| Score | Interpretation |
|-------|---------------|
| 1 | Struggling to hire; high turnover; no career path |
| 2 | Can hire but retention is challenging; limited growth opportunities |
| 3 | Competitive compensation; some career path; moderate retention |
| 4 | Strong employer brand for AI; clear career ladder; good retention |
| 5 | Talent magnet: industry-leading programs, research opportunities, community leadership |

**Follow-up probe:** What is your AI team turnover rate? What is your average time-to-fill for AI roles?

---

## Axis 7: Process & BMAD (5 questions)

### Q31. AI Development Process
**Question:** Do you have a defined process for developing AI systems (requirements → design → build → test → deploy → monitor)?

| Score | Interpretation |
|-------|---------------|
| 1 | No defined process; ad-hoc development |
| 2 | Some process but inconsistently followed |
| 3 | Defined process with templates; most projects follow it |
| 4 | Mature process: gates, reviews, automation; continuous improvement |
| 5 | AI-assisted process: AI helps plan, design, test, and monitor AI systems |

**Follow-up probe:** How many review gates does a new AI feature pass through before production?

### Q32. Human-AI Collaboration Model
**Question:** Is there a clear model for how humans and AI collaborate in your workflows? Who does what?

| Score | Interpretation |
|-------|---------------|
| 1 | No model; AI usage is ad-hoc |
| 2 | Informal understanding; varies by team |
| 3 | Documented roles (e.g., AI drafts, human reviews) for some workflows |
| 4 | Formal collaboration model (like BMAD) with clear roles, responsibilities, and escalation |
| 5 | Adaptive model: collaboration patterns evolve based on AI capability and trust level |

**Follow-up probe:** If AI makes a mistake, who is accountable? Is this documented?

### Q33. Change Management
**Question:** How do you manage changes to AI systems (model updates, prompt changes, policy updates)?

| Score | Interpretation |
|-------|---------------|
| 1 | No change management; updates happen without tracking |
| 2 | Git-based tracking but no formal review process |
| 3 | Change review process exists; impact assessment for major changes |
| 4 | Full change management: impact analysis, approval workflow, rollback plan, communication |
| 5 | Automated: AI assesses impact, suggests rollback criteria, monitors post-change |

**Follow-up probe:** What was the last AI-related change that caused a production incident? How was it handled?

### Q34. Incident Management
**Question:** Do you have AI-specific incident management (detection, triage, resolution, RCA) or rely on general IT processes?

| Score | Interpretation |
|-------|---------------|
| 1 | No incident management for AI systems |
| 2 | General IT incident process applied to AI; no AI-specific playbooks |
| 3 | AI-specific playbooks for common failures; dedicated on-call |
| 4 | Mature: automated detection, severity classification, escalation, RCA templates |
| 5 | Self-healing: auto-detection, auto-mitigation for known patterns; human for novel issues |

**Follow-up probe:** What is your MTTR for AI-specific incidents? Do you track it separately from general IT?

### Q35. Continuous Improvement
**Question:** Do you systematically learn from AI system performance and improve over time?

| Score | Interpretation |
|-------|---------------|
| 1 | No improvement loop; same issues recur |
| 2 | Post-mortems for major incidents; lessons rarely applied |
| 3 | Regular retrospectives; improvement backlog maintained |
| 4 | Data-driven improvement: metrics → insights → actions → measurement |
| 5 | Automated improvement: AI identifies optimization opportunities; human approves |

**Follow-up probe:** Can you show measurable improvement in AI system quality over the last 6 months?

---

## Axis 8: Outcomes (5 questions)

### Q36. Business Value Realization
**Question:** Are your AI investments delivering measurable business value (cost savings, revenue, efficiency)?

| Score | Interpretation |
|-------|---------------|
| 1 | No measurable business value from AI |
| 2 | Anecdotal value; "it helps" but not quantified |
| 3 | Some use cases with measured ROI; others unclear |
| 4 | Most AI initiatives have measured ROI; regular reporting to leadership |
| 5 | AI is a strategic differentiator; board-level reporting; competitive advantage demonstrated |

**Follow-up probe:** What is the total ROI of your AI portfolio? Which use case delivers the most value?

### Q37. Customer Impact
**Question:** Do your customers directly benefit from your AI capabilities? Is it visible to them?

| Score | Interpretation |
|-------|---------------|
| 1 | AI is internal only; no customer-facing impact |
| 2 | Some customer-facing AI but impact not measured |
| 3 | Customer-facing AI with satisfaction metrics; positive trend |
| 4 | AI is a key differentiator for customers; NPS improvement attributed to AI |
| 5 | Customers choose you because of AI capabilities; AI is part of brand promise |

**Follow-up probe:** What percentage of customer interactions involve AI? What is the customer satisfaction delta?

### Q38. Operational Efficiency
**Question:** Has AI measurably improved your operational efficiency (reduced manual work, faster processing, fewer errors)?

| Score | Interpretation |
|-------|---------------|
| 1 | No operational efficiency gains from AI |
| 2 | Some tasks automated but overall efficiency unchanged |
| 3 | Measurable efficiency gains in specific areas (e.g., 30% faster processing) |
| 4 | Significant gains across multiple areas; FTE reallocation to higher-value work |
| 5 | Transformational: entire processes redesigned around AI; order-of-magnitude improvement |

**Follow-up probe:** How many FTE-equivalents has AI freed up? What are those people doing now?

### Q39. Innovation Velocity
**Question:** Has AI accelerated your ability to innovate (faster time-to-market, more experiments, new capabilities)?

| Score | Interpretation |
|-------|---------------|
| 1 | AI has not impacted innovation speed |
| 2 | Slightly faster for some tasks; overall pace unchanged |
| 3 | Measurably faster: AI-assisted development reduces time-to-market by 20–30% |
| 4 | Significantly faster: AI enables capabilities that were previously impossible |
| 5 | AI is the innovation engine: generates ideas, prototypes, and validates at scale |

**Follow-up probe:** What is your time-to-market for a new AI-powered feature? How has it changed over the last year?

### Q40. Sustainability and Scalability
**Question:** Can your current AI approach scale to 10× more use cases without proportional cost/headcount increase?

| Score | Interpretation |
|-------|---------------|
| 1 | Every new use case requires proportional new investment |
| 2 | Some reuse but mostly bespoke; scaling is expensive |
| 3 | Platform approach enables some reuse; 3× scale with 2× cost |
| 4 | Efficient scaling: 10× use cases with 3× cost; component reuse high |
| 5 | Near-zero marginal cost for new use cases; self-service platform; community-driven |

**Follow-up probe:** What is your cost per new AI use case? Is it decreasing over time?

---

## Scoring Summary

After completing all 40 questions, calculate per-axis average:

| Axis | Questions | Raw Total | Average (÷5) | Level |
|------|-----------|-----------|---------------|-------|
| Architecture | Q1–Q5 | /25 | /5 | |
| Data | Q6–Q10 | /25 | /5 | |
| Agent & Tool | Q11–Q15 | /25 | /5 | |
| Orchestration | Q16–Q20 | /25 | /5 | |
| Governance | Q21–Q25 | /25 | /5 | |
| Roles & Skills | Q26–Q30 | /25 | /5 | |
| Process & BMAD | Q31–Q35 | /25 | /5 | |
| Outcomes | Q36–Q40 | /25 | /5 | |
| **Overall Average** | | /200 | **/5** | |

### CASAN Level Mapping

| Average Score | CASAN Level | Description |
|---------------|-------------|-------------|
| 1.0–1.9 | Level 1 — Initial | Ad-hoc AI usage, no governance |
| 2.0–2.9 | Level 2 — Developing | Some structure, inconsistent |
| 3.0–3.9 | Level 3 — Defined | Formal processes, partial coverage |
| 4.0–4.4 | Level 4 — Managed | Comprehensive, measured, improving |
| 4.5–5.0 | Level 5 — Optimized | Industry-leading, self-improving |

---

## Workshop Facilitation Notes

- **Facilitator:** CASAN-certified consultant (Professional level)
- **Participants:** CTO/CIO + 2–3 technical leads + 1 business sponsor
- **Duration:** 90 minutes (5 min intro, 70 min questions, 15 min scoring + discussion)
- **Output:** Scored radar chart + gap analysis + recommended pilot scope
- **Follow-up:** Blueprint design session within 2 weeks of diagnostic
