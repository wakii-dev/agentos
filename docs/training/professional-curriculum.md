# Professional Certification Curriculum — AI-Native Engineer (FPT Academy)

> **Version:** 1.0
> **Duration:** 4–6 weeks (bootcamp format, 20–30 hours/week)
> **Target audience:** Engineers pursuing AgentOps specialization (Validator Engineers, AgentOps Engineers, AI Builders)
> **Prerequisite:** Foundation certification (valid); 6+ months production experience with AI systems
> **Certification:** FPT Academy AI-Native Engineer — Professional Level
> **Validity:** 24 months (biennial recertification)

---

## Program Overview

The Professional certification develops deep expertise in building, operating, and governing enterprise AI agent systems. Graduates are qualified to lead AgentOps implementations, conduct internal audits, design multi-agent architectures, and manage production AI workloads at scale.

The program runs as a 4–6 week intensive bootcamp with daily lectures (2h), lab sessions (3h), and a capstone project (final 2 weeks). Assessment is project-based: candidates must deliver a working multi-agent system with full governance compliance.

**Cohort size:** 20 engineers maximum (ensures instructor attention and lab resource availability)
**Instructor ratio:** 1 lead instructor + 2 TAs per cohort

---

## Module 1: Retrieval-Augmented Generation (RAG) Engineering

**Duration:** Week 1, Days 1–3 (9 hours lecture + lab)
**Prerequisites:** Foundation Module B (Prompt Engineering)

**Learning Outcomes:**
- Design and implement a production RAG pipeline with citation tracking
- Select appropriate vector stores based on scale, latency, and cost requirements
- Implement chunking strategies optimized for different document types
- Build re-ranking pipelines that improve retrieval precision
- Monitor RAG quality metrics and implement freshness guarantees

**Content Outline:**
1. RAG architecture patterns (3h)
   - Naive RAG vs. Advanced RAG vs. Modular RAG
   - Embedding model selection: multilingual considerations for Vietnamese
   - Vector store comparison: pgvector (integrated) vs. Qdrant (dedicated) vs. Weaviate
   - Hybrid search: dense + sparse (BM25) fusion
   - Knowledge graph augmentation for structured domains
2. Chunking and ingestion (3h)
   - Document type-specific chunking: code, legal contracts, financial reports, conversations
   - Metadata extraction and enrichment
   - Incremental ingestion: handling updates without full re-index
   - Multi-tenant isolation in vector stores
   - Freshness monitoring: staleness detection and re-ingestion triggers
3. Retrieval optimization (3h)
   - Query transformation: HyDE, multi-query, step-back prompting
   - Re-ranking: cross-encoder models, LLM-based re-ranking
   - Citation tracking: source attribution for every generated statement
   - Evaluation: retrieval metrics (MRR, NDCG, recall@k) + generation metrics (faithfulness, relevance)
   - Cost optimization: caching, pre-computation, tiered retrieval

**Lab Project:** Build a RAG system over FPT internal documentation (Confluence + runbooks) with citation tracking, achieving ≥ 85% faithfulness on a 50-question evaluation set.

**Assessment:** Lab project delivery + oral defense (15 min) explaining architecture decisions

---

## Module 2: MLOps for LLM-Powered Systems

**Duration:** Week 1, Days 4–5 + Week 2, Day 1 (9 hours)
**Prerequisites:** Module 1 (RAG)

**Learning Outcomes:**
- Design CI/CD pipelines for LLM-powered applications (prompt versioning, model updates)
- Implement evaluation harnesses that detect regressions before deployment
- Manage model lifecycle: selection, fine-tuning triggers, deprecation, rollback
- Operate cost monitoring and optimization at scale
- Implement observability for AI systems (traces, metrics, logs with semantic context)

**Content Outline:**
1. LLM application lifecycle (3h)
   - Prompt versioning and migration strategies
   - Model selection framework: capability vs. cost vs. latency matrix
   - A/B testing for prompt and model changes
   - Canary deployments for AI components
   - Rollback strategies: prompt rollback vs. model rollback vs. full system rollback
2. Evaluation harness engineering (3h)
   - Golden dataset creation and maintenance
   - LLM-as-judge patterns: when to use, calibration, bias detection
   - Regression detection: statistical significance testing for AI metrics
   - Continuous evaluation: production traffic sampling
   - Multi-dimensional scoring: accuracy, safety, cost, latency, user satisfaction
3. Observability and cost management (3h)
   - OpenTelemetry integration for AI traces (span per LLM call, per tool use)
   - Token usage tracking and attribution (per-tenant, per-workflow, per-agent)
   - Cost anomaly detection and alerting
   - Model mix optimization: routing simple queries to cheaper models
   - Capacity planning: token budget forecasting

**Lab Project:** Set up a complete MLOps pipeline for an existing AgentOps workflow: evaluation harness with 3 metrics, CI gate that blocks deployment on regression, cost dashboard with per-tenant attribution.

**Assessment:** Pipeline demonstration + written report on cost optimization opportunities identified

---

## Module 3: AI Governance and Policy Engineering

**Duration:** Week 2, Days 2–4 (9 hours)
**Prerequisites:** Foundation Module C (Ethics), Module 2 (MLOps)

**Learning Outcomes:**
- Design and implement policy engines for AI system governance
- Write policy rules in DSL format for delegation, redaction, and access control
- Conduct risk assessments for AI systems using ISO 42001 framework
- Implement audit trails that satisfy regulatory requirements
- Design human-in-the-loop workflows for high-risk AI decisions

**Content Outline:**
1. Policy engine architecture (3h)
   - Policy DSL design: declarative rules for AI behavior constraints
   - Rule evaluation: priority, conflict resolution, default-deny
   - Dynamic policy updates: hot-reload without system restart
   - Policy testing: unit tests for rules, integration tests for enforcement
   - Multi-tenant policy isolation: per-tenant rule overrides
2. Risk management for AI systems (3h)
   - ISO 42001 risk assessment methodology
   - Risk register maintenance: identification, scoring, mitigation, monitoring
   - Threat modeling for AI: MAESTRO 7-layer approach
   - Incident classification and response for AI-specific failures
   - Continuous risk monitoring: automated risk indicator collection
3. Audit and compliance (3h)
   - Audit trail design: what to log, retention, tamper-evidence
   - Regulatory landscape: Vietnamese PDPD, EU AI Act awareness, sector-specific
   - Evidence collection for compliance demonstrations
   - Internal audit methodology: planning, execution, reporting, follow-up
   - Management review preparation and presentation

**Lab Project:** Design a complete governance framework for a new domain pack (contract review): risk assessment, policy rules, redaction policies, audit trail specification, delegation level assignment.

**Assessment:** Governance framework document + policy rules (executable) + peer review presentation

---

## Module 4: ISO 42001 Readiness and Internal Auditing

**Duration:** Week 2, Day 5 + Week 3, Day 1 (6 hours)
**Prerequisites:** Module 3 (Governance)

**Learning Outcomes:**
- Interpret ISO 42001 clauses and map them to AgentOps implementation
- Conduct internal audits following ISO 19011 methodology
- Write audit findings with appropriate severity classification
- Prepare evidence packages for external certification audits
- Maintain the Statement of Applicability (SoA) and AI Management System (AIMS)

**Content Outline:**
1. ISO 42001 deep-dive (3h)
   - Clause-by-clause walkthrough (Clauses 4–10 + Annex A/B)
   - Mapping to AgentOps: which platform features satisfy which controls
   - Gap analysis methodology: current state vs. required state
   - Documentation requirements: policies, procedures, records, evidence
   - Continuous improvement: Plan-Do-Check-Act cycle for AIMS
2. Internal audit practice (3h)
   - Audit planning: scope, criteria, schedule, team composition
   - Audit execution: opening meeting, evidence collection, interviews, observation
   - Finding classification: Major NC, Minor NC, Observation, Opportunity for Improvement
   - Audit reporting: findings, conclusions, recommendations
   - Follow-up: corrective action verification, effectiveness review

**Lab Project:** Conduct a mock internal audit of the AgentOps platform against 3 selected ISO 42001 clauses. Produce a complete audit report with findings, evidence references, and corrective action recommendations.

**Assessment:** Audit report quality (completeness, accuracy, actionability) + oral defense

---

## Module 5: Agent Design and Multi-Agent Patterns

**Duration:** Week 3, Days 2–4 (9 hours)
**Prerequisites:** Module 1 (RAG), Module 3 (Governance)

**Learning Outcomes:**
- Design agent architectures using established patterns (PEC, debate, routing)
- Implement multi-agent orchestration with proper isolation and communication
- Apply cost optimization strategies for multi-agent systems
- Design agent evaluation frameworks that measure end-to-end quality
- Handle failure modes in multi-agent systems (cascading failures, deadlocks, infinite loops)

**Content Outline:**
1. Agent design patterns (3h)
   - Single-agent patterns: ReAct, tool-use, structured output
   - Multi-agent patterns: Planner-Executor-Critic (PEC), debate, ensemble
   - Routing patterns: cost-based routing, capability-based routing, load balancing
   - Memory patterns: short-term (conversation), long-term (persistent), shared (team)
   - Communication patterns: message passing, shared state, event-driven
2. Implementation with AgentOps (3h)
   - Agent type registration and lifecycle management
   - Tool integration via MCP protocol
   - Workflow DSL for multi-agent orchestration
   - Sandbox isolation for untrusted tool execution
   - Error handling: retry, fallback, circuit breaker, human escalation
3. Evaluation and optimization (3h)
   - End-to-end evaluation: task completion rate, quality, cost, latency
   - Per-agent contribution analysis: which agent adds value, which is redundant
   - Cost optimization: model mix (haiku critic, sonnet executor), caching, early termination
   - A/B testing multi-agent configurations
   - Production monitoring: agent health, communication patterns, bottleneck detection

**Lab Project:** Design and implement a 3-agent system (planner + executor + critic) for a document review task. Demonstrate ≥ 10% quality improvement over single-agent baseline with ≤ 30% cost increase.

**Assessment:** Working implementation + evaluation report + architecture decision document

---

## Module 6: Evaluation Harness Engineering

**Duration:** Week 3, Day 5 + Week 4, Day 1 (6 hours)
**Prerequisites:** Module 2 (MLOps), Module 5 (Agent Design)

**Learning Outcomes:**
- Design comprehensive evaluation frameworks for AI agent systems
- Implement automated evaluation pipelines with multiple judge types
- Create and maintain golden datasets for regression testing
- Analyze evaluation results to identify improvement opportunities
- Integrate evaluation into CI/CD pipelines as quality gates

**Content Outline:**
1. Evaluation framework design (3h)
   - Evaluation dimensions: correctness, safety, cost, latency, user experience
   - Judge types: rule-based, LLM-as-judge, human evaluation, composite
   - Golden dataset creation: sampling strategies, annotation guidelines, inter-rater agreement
   - Benchmark design: representative scenarios, edge cases, adversarial inputs
   - Statistical rigor: sample size, confidence intervals, significance testing
2. Implementation and automation (3h)
   - Eval harness architecture in AgentOps
   - Custom evaluator development: writing domain-specific judges
   - CI integration: evaluation gates, regression alerts, trend dashboards
   - Production evaluation: traffic sampling, shadow evaluation, user feedback loops
   - Cost of evaluation: balancing thoroughness with budget

**Lab Project:** Build a complete evaluation harness for an existing AgentOps workflow: 3 evaluation dimensions, golden dataset (50+ examples), CI gate integration, trend dashboard.

**Assessment:** Evaluation harness demonstration + analysis report identifying 3 improvement opportunities

---

## Module 7: Observability for AI Systems

**Duration:** Week 4, Days 2–3 (6 hours)
**Prerequisites:** Module 2 (MLOps), Module 6 (Evaluation)

**Learning Outcomes:**
- Implement end-to-end observability for AI agent systems (traces, metrics, logs)
- Design alerting strategies for AI-specific failure modes
- Build dashboards that surface actionable insights for operators
- Implement SLO/SLA monitoring with automated escalation
- Conduct incident response for AI system failures

**Content Outline:**
1. AI observability architecture (3h)
   - OpenTelemetry for AI: custom spans for LLM calls, tool executions, agent decisions
   - Metric design: what to measure, cardinality management, aggregation strategies
   - Log enrichment: semantic context, correlation IDs, tenant attribution
   - Distributed tracing across multi-agent systems
   - Dashboard design: operator view, business view, cost view
2. Alerting and incident response (3h)
   - SLO definition for AI systems: availability, latency, quality, cost
   - Alert design: avoiding alert fatigue, actionable alerts, escalation paths
   - AI-specific failure modes: hallucination spikes, cost anomalies, quality degradation
   - Incident response playbook: detection → triage → mitigation → RCA → prevention
   - Chaos engineering for AI: fault injection, model degradation simulation

**Lab Project:** Instrument an existing AgentOps workflow with full observability: traces, 5 custom metrics, 3 alerts, operator dashboard. Conduct a simulated incident response exercise.

**Assessment:** Observability implementation + incident response exercise performance

---

## Module 8: Cost Optimization at Scale

**Duration:** Week 4, Days 4–5 (6 hours)
**Prerequisites:** All previous modules

**Learning Outcomes:**
- Analyze AI system costs across all dimensions (compute, tokens, storage, human time)
- Implement cost optimization strategies without sacrificing quality
- Design cost allocation and chargeback models for multi-tenant systems
- Forecast costs for capacity planning and budgeting
- Present cost-benefit analyses to business stakeholders

**Content Outline:**
1. Cost analysis and optimization (3h)
   - Cost decomposition: LLM tokens, embedding compute, vector storage, infrastructure
   - Optimization levers: model routing, caching, batching, prompt compression
   - Quality-cost tradeoff analysis: Pareto frontier identification
   - Per-tenant cost attribution and chargeback
   - Cost anomaly detection and automated response
2. Business case and forecasting (3h)
   - ROI calculation methodology for AI systems
   - Total Cost of Ownership (TCO) modeling
   - Capacity planning: token budget forecasting, infrastructure scaling
   - Vendor comparison: build vs. buy analysis framework
   - Presenting to stakeholders: translating technical metrics to business value

**Lab Project:** Conduct a complete cost analysis of an AgentOps deployment: current cost breakdown, 3 optimization opportunities with projected savings, implementation plan, and ROI projection.

**Assessment:** Cost analysis report + optimization implementation (at least 1 lever) + stakeholder presentation (10 min)

---

## Capstone Project (Weeks 5–6)

**Duration:** 2 weeks full-time
**Template:** `docs/training/labs/professional-project-template.md`

**Requirements:**
- Design and implement a complete AI agent system for a new domain (chosen from approved list)
- Must include: multi-agent orchestration, RAG integration, governance framework, evaluation harness, observability, cost optimization
- Must pass: CASAN self-assessment ≥ 4.0 for the implemented domain
- Must demonstrate: responsible AI compliance (checklist complete), ISO 42001 alignment (3+ clauses)
- Deliverables: working system, architecture document, evaluation report, cost analysis, governance framework, 15-minute presentation

**Assessment Criteria:**
- Technical quality (40%): architecture soundness, code quality, test coverage
- Governance compliance (25%): policy rules, redaction, audit trail, delegation levels
- Evaluation rigor (20%): golden dataset quality, metric selection, CI integration
- Communication (15%): documentation clarity, presentation quality, peer review feedback

**Passing criteria:** ≥ 75% overall, no dimension below 50%

---

## Final Certification

**Award criteria:**
- All 8 module assessments passed (≥ 70% each)
- Capstone project passed (≥ 75% overall)
- Attendance ≥ 90% of scheduled sessions
- Peer review participation: reviewed ≥ 2 other candidates' work

**Certification validity:** 24 months
**Recertification:** Abbreviated assessment (Modules 3, 4, 8 only) + evidence of continued practice (3 production deployments or 2 internal audits conducted)
