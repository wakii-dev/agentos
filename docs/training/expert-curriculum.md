# Expert Certification Curriculum — Harness Architect (FPT Academy)

> **Version:** 1.0
> **Duration:** 12 weeks intensive (20–30 hours/week)
> **Target audience:** Senior engineers and architects pursuing Harness Architect certification
> **Prerequisite:** Professional certification (valid); 18+ months production AgentOps experience; portfolio of 2+ deployed AI workflows
> **Certification:** FPT Academy Harness Architect — Expert Level
> **Validity:** 36 months (triennial recertification via capstone defense update)
> **Cohort size:** 15 maximum (ensures deep mentorship and lab resource availability)
> **Target:** 30 certified Harness Architects across FPT Retail by end of program cycle

---

## Program Overview

The Expert certification develops mastery-level capability in designing, building, and governing AI-native enterprise systems. Graduates are qualified to architect complete AgentOps deployments, lead sovereign AI initiatives, design responsible AI governance frameworks, create vertical industry solutions, and develop AI-native business models that drive measurable business outcomes.

This is the capstone of the three-tier certification path (Foundation → Professional → Expert). The 12-week intensive combines advanced lectures, hands-on architecture labs, industry mentorship, peer review sessions, and a capstone project requiring candidates to design an AI-native business model for a real enterprise use case.

Assessment is capstone-based: candidates must deliver a complete architecture proposal with governance framework, present to a defense panel of senior architects and business leaders, and demonstrate measurable business impact potential. Minimum passing score: 80% across all rubric dimensions.

---

## Track Structure (5 Parallel Tracks)

The curriculum is organized into 5 tracks that run in parallel across the 12 weeks. Each week combines elements from multiple tracks, building toward the integrated capstone project.

| Track | Focus | Weight |
|-------|-------|--------|
| T1 | AI-Native Enterprise Architecture | 25% |
| T2 | AgentOps Mastery | 25% |
| T3 | Responsible AI & Governance | 20% |
| T4 | Vertical AIX (Industry Solutions) | 15% |
| T5 | Business Model Design | 15% |

---

## Week 1: Foundations of AI-Native Architecture

**Track T1 — AI-Native Enterprise Architecture**

**Learning Outcomes:**
- Articulate the 5-tier CASAN architecture at expert depth (Architecture → Data → Agent & Tool → Orchestration → Governance)
- Evaluate architectural trade-offs between monolithic AI, microservice AI, and agent-mesh patterns
- Design sovereign AI stack deployments across the 4 layers (Infrastructure, Models, Harness, Knowledge)
- Apply the CASAN maturity model (L1–L5) to assess enterprise AI readiness

**Content:**
1. CASAN 5-tier deep dive: each tier's responsibilities, interfaces, failure modes (3h)
2. Sovereign AI stack architecture: L1 Infrastructure (FPT AI Factory, FPT Cloud, on-prem), L2 Models (foundation + fine-tuned), L3 Harness (AgentOps platform), L4 Knowledge (CASAN methodology + data standards) (3h)
3. Architecture patterns comparison: event-driven agents, orchestrated pipelines, autonomous swarms (2h)
4. Hands-on: Map an existing enterprise system to CASAN 5-tier; identify gaps (2h)

**Lab:** `docs/training/labs/expert-lab-01-architecture-mapping.md` — Decompose a legacy ERP module into AI-native architecture with sovereign stack placement.

**Assessment:** Architecture decision record (ADR) for a hypothetical enterprise migration. Evaluated on completeness, trade-off analysis, and sovereign stack alignment.

---

## Week 2: Data Architecture for AI Systems

**Track T1 — AI-Native Enterprise Architecture (continued)**

**Learning Outcomes:**
- Design data pipelines that satisfy all 6 CASAN data standards (lineage, quality, freshness, privacy, sovereignty, interoperability)
- Implement data governance frameworks for multi-tenant AI systems
- Architect knowledge layers with RAG, vector stores, and citation tracking at enterprise scale
- Design data sovereignty controls for cross-border AI deployments

**Content:**
1. 6 data standards deep dive: implementation patterns, audit mechanisms, compliance verification (3h)
2. Multi-tenant data isolation: row-level security, schema separation, encryption boundaries (2h)
3. Knowledge layer architecture at scale: 100k+ document ingestion, freshness guarantees, multi-modal retrieval (3h)
4. Data sovereignty: Vietnamese data residency requirements, cross-border transfer controls, PDPA compliance (2h)

**Lab:** `docs/training/labs/expert-lab-02-data-sovereignty.md` — Design a multi-tenant knowledge layer with Vietnamese data residency, implementing all 6 data standards with automated compliance verification.

**Assessment:** Data architecture document with sovereignty controls, evaluated against CASAN data standards checklist.

---

## Week 3: Agent Architecture & Multi-Agent Systems

**Track T2 — AgentOps Mastery**

**Learning Outcomes:**
- Design multi-agent systems with appropriate delegation levels (L0–L5) for each agent role
- Implement agent communication patterns: direct messaging, event bus, shared memory, tool delegation
- Architect agent observability systems with distributed tracing, cost attribution, and quality monitoring
- Design agent lifecycle management: versioning, A/B testing, graceful degradation, rollback

**Content:**
1. Agent type taxonomy: 12 registered types, their capabilities, constraints, and interaction patterns (2h)
2. Multi-agent orchestration: supervisor patterns, peer collaboration, hierarchical delegation (3h)
3. Agent observability: OpenTelemetry integration, cost per invocation, quality score tracking, anomaly detection (3h)
4. Agent lifecycle: blue-green deployment, canary releases, automatic rollback on quality degradation (2h)

**Lab:** `docs/training/labs/expert-lab-03-multi-agent-design.md` — Design a 5-agent system for a complex business process (e.g., loan approval) with appropriate delegation levels, observability, and failover.

**Assessment:** Multi-agent architecture with sequence diagrams, delegation matrix, and observability dashboard design.

---

## Week 4: Model Strategy & Fine-Tuning

**Track T2 — AgentOps Mastery (continued)**

**Learning Outcomes:**
- Design model selection strategies balancing cost, latency, quality, and sovereignty requirements
- Architect fine-tuning pipelines with data preparation, training, evaluation, and deployment
- Implement A/B testing frameworks for model comparison with statistical rigor
- Design continuous learning loops with production data feedback and quarterly retraining cycles

**Content:**
1. Model routing architecture: adaptive routing based on task complexity, cost budget, latency SLA (3h)
2. Fine-tuning pipeline design: dataset curation, LoRA/QLoRA strategies, evaluation frameworks (3h)
3. A/B testing for models: traffic splitting, statistical significance, business metric correlation (2h)
4. IP protection for fine-tuned models: weight encryption, access control, licensing frameworks (2h)

**Lab:** `docs/training/labs/expert-lab-04-model-strategy.md` — Design a complete model strategy for a vertical (Finance or HR) including routing rules, fine-tuning pipeline, and A/B evaluation framework.

**Assessment:** Model strategy document with cost projections, quality targets, and sovereignty compliance.

---

## Week 5: Responsible AI Frameworks

**Track T3 — Responsible AI & Governance**

**Learning Outcomes:**
- Design comprehensive AI governance frameworks aligned with EU AI Act, ISO 42001, and NIST AI RMF
- Implement risk classification systems (Unacceptable/High-risk/Limited-risk/Minimal) with automated controls
- Architect human oversight mechanisms across the 4 modes (Stop, Override, Intervene, Audit)
- Design conformity assessment processes for high-risk AI systems

**Content:**
1. EU AI Act compliance architecture: risk classification engine, technical documentation (Annex IV), post-market monitoring (3h)
2. ISO 42001 operational maturity: AIMS implementation, internal audit processes, continuous improvement (3h)
3. NIST AI RMF profiles: per-vertical risk registers, compliance gates, automated profile activation (2h)
4. Human oversight design patterns: escalation workflows, intervention points, audit trail requirements (2h)

**Lab:** `docs/training/labs/expert-lab-05-governance-framework.md` — Design a complete governance framework for a high-risk AI system (e.g., credit scoring) including risk classification, human oversight, and conformity assessment.

**Assessment:** Governance framework document with risk register, control matrix, and audit procedures.

---

## Week 6: Security & Red-Teaming

**Track T3 — Responsible AI & Governance (continued)**

**Learning Outcomes:**
- Design adversarial testing programs using MITRE ATLAS framework
- Implement detection engineering for AI-specific threats (prompt injection, data poisoning, model extraction)
- Architect security monitoring systems with Sigma rules and anomaly detection
- Design bug bounty programs and external red-team engagement scopes

**Content:**
1. MITRE ATLAS tactics and techniques: mapping AgentOps attack surface to ATLAS matrix (3h)
2. Detection engineering: Sigma rules for AI threats, behavioral anomaly detection, cost-spike alerts (3h)
3. Red-team methodology: quarterly exercises, tabletop scenarios, continuous adversarial testing in CI (2h)
4. Security governance: bug bounty design, responsible disclosure, external engagement management (2h)

**Lab:** `docs/training/labs/expert-lab-06-red-team-exercise.md` — Conduct a tabletop red-team exercise against a multi-agent system, identifying attack vectors and designing mitigations.

**Assessment:** Red-team report with findings, ATLAS technique mapping, and remediation plan.

---

## Week 7: Self-Healing Operations

**Track T2 — AgentOps Mastery (continued)**

**Learning Outcomes:**
- Design self-healing systems with automatic retry tuning, quality rollback, and model failover
- Architect chaos engineering programs for AI systems with weekly fault injection
- Implement anomaly detection across cost, latency, and quality dimensions
- Design runbook automation that reduces MTTR by ≥50%

**Content:**
1. Self-healing architecture: 7 automation patterns (retry-tune, auto-scale, quality-rollback, model-failover, anomaly-detect, chaos, runbook-execute) (3h)
2. Chaos engineering for AI: fault injection strategies, blast radius control, recovery verification (3h)
3. Anomaly detection: z-score methods, seasonal adjustment, multi-dimensional alerting (2h)
4. MTTR optimization: automated runbooks, escalation chains, post-incident learning loops (2h)

**Lab:** `docs/training/labs/expert-lab-07-self-healing.md` — Design a self-healing system for a production AI workflow with chaos experiments and MTTR measurement.

**Assessment:** Self-healing architecture with chaos experiment design, MTTR targets, and recovery procedures.

---

## Week 8: Vertical Industry Solutions

**Track T4 — Vertical AIX (Industry Solutions)**

**Learning Outcomes:**
- Design AI solutions tailored to specific industry verticals (Finance, HR, Customer Service, Retail, Manufacturing, Public Sector)
- Apply domain-specific compliance requirements (banking regulations, labor law, consumer protection)
- Architect domain pack SDKs that enable self-service vertical solution creation
- Design marketplace ecosystems for domain pack distribution and quality assurance

**Content:**
1. Vertical analysis framework: industry pain points, AI opportunity mapping, regulatory landscape (3h)
2. Domain pack architecture: SDK design (Python + TypeScript), lifecycle management, quality gates (3h)
3. Marketplace design: self-service registration, review queue, sandbox testing, documentation auto-generation (2h)
4. Case studies: FPT Retail tax reconciliation, Long Châu pharmacy operations, HR payroll automation (2h)

**Lab:** `docs/training/labs/expert-lab-08-vertical-solution.md` — Design a complete domain pack for a new vertical (e.g., Insurance claims processing) using the SDK, including compliance gates and marketplace listing.

**Assessment:** Domain pack design with SDK implementation plan, compliance mapping, and go-to-market strategy.

---

## Week 9: Cost Optimization & Scale

**Track T2 — AgentOps Mastery (continued)**

**Learning Outcomes:**
- Design cost optimization strategies across model routing, token budgets, caching, and batching
- Architect multi-tenant cost attribution and chargeback systems
- Implement token budget enforcement with hard limits, soft warnings, and cascade policies
- Design quarterly cost review processes with automated reporting

**Content:**
1. Cost optimization architecture: adaptive routing, prompt caching, batch processing, context compression (3h)
2. Token budget design: per-agent, per-user, per-tenant budgets with period rollover and cascade (3h)
3. Multi-tenant cost attribution: per-invocation tracking, department chargeback, budget forecasting (2h)
4. Scale planning: capacity modeling, auto-scaling strategies, cost-performance Pareto optimization (2h)

**Lab:** `docs/training/labs/expert-lab-09-cost-optimization.md` — Design a cost optimization strategy for a 1000-user deployment with budget constraints, including routing rules and caching policies.

**Assessment:** Cost optimization plan with projected savings, implementation roadmap, and monitoring dashboard design.

---

## Week 10: Business Model Design for AI

**Track T5 — Business Model Design**

**Learning Outcomes:**
- Design AI-native business models that create sustainable competitive advantage
- Evaluate build-vs-buy-vs-partner decisions for AI capabilities
- Architect service catalog offerings (5 SKU tiers) with pricing models
- Design customer success frameworks for AI product adoption

**Content:**
1. AI-native business model canvas: value proposition, customer segments, revenue streams, cost structure (3h)
2. Service catalog design: SKU tiering (Starter → Enterprise → Sovereign), pricing strategies, SLA commitments (3h)
3. Customer success: onboarding frameworks, adoption metrics, expansion playbooks, churn prevention (2h)
4. Competitive positioning: sovereign AI differentiation, FPT ecosystem leverage, regional market strategy (2h)

**Lab:** `docs/training/labs/expert-lab-10-business-model.md` — Design an AI-native business model for a specific vertical, including service catalog, pricing, and go-to-market strategy.

**Assessment:** Business model canvas with financial projections, competitive analysis, and customer acquisition strategy.

---

## Week 11: Thought Leadership & Industry Contribution

**Track T5 — Business Model Design (continued)**

**Learning Outcomes:**
- Develop thought leadership content (white papers, conference talks, open-source contributions)
- Design academic partnership programs for research collaboration
- Contribute to industry standards (OWASP, NIST, ISO) through working group participation
- Build internal communities of practice that accelerate organizational learning

**Content:**
1. Thought leadership strategy: white paper development, conference speaking, media engagement (3h)
2. Open-source strategy: component selection for release, licensing decisions, community building (2h)
3. Standards contribution: OWASP Agentic Top 10, NIST AI RMF, ISO 42001 working groups (3h)
4. Community of practice: internal meetups, capstone showcases, external event reporting, knowledge sharing (2h)

**Lab:** `docs/training/labs/expert-lab-11-thought-leadership.md` — Draft a white paper abstract and conference talk proposal on a topic from the candidate's capstone domain.

**Assessment:** White paper outline (2000+ words) and conference abstract, evaluated on technical depth and industry relevance.

---

## Week 12: Capstone Defense & Certification

**Track: All tracks integrated**

**Learning Outcomes:**
- Synthesize all 5 tracks into a cohesive AI-native enterprise architecture proposal
- Present and defend architectural decisions to a panel of senior architects and business leaders
- Demonstrate measurable business impact potential through financial modeling and KPI projections
- Receive certification as FPT Academy Harness Architect — Expert Level

**Content:**
1. Capstone preparation: final architecture refinement, presentation coaching, defense rehearsal (4h)
2. Peer review sessions: cross-review of capstone projects, feedback incorporation (4h)
3. Defense panel presentation: 45-minute presentation + 30-minute Q&A with panel (1.5h per candidate)
4. Certification ceremony and next steps: community of practice membership, mentorship obligations (2h)

**Lab:** Final capstone defense — no separate lab this week.

**Assessment:** Capstone defense evaluated by 3-person panel (senior architect, business leader, external advisor). Rubric dimensions: technical depth (25%), business viability (25%), governance compliance (20%), innovation (15%), presentation quality (15%). Minimum 80% overall to pass.

---

## Capstone Project Requirements

The capstone is the culminating assessment of the Expert certification. Each candidate designs an AI-native business model for a real enterprise use case, integrating all 5 tracks.

**Scope:** Design a complete AI-native solution for one vertical use case, including:
- Architecture (CASAN 5-tier compliant, sovereign stack placement)
- Agent design (multi-agent with appropriate delegation levels)
- Governance framework (EU AI Act + ISO 42001 + NIST profile)
- Cost model (token budgets, routing strategy, ROI projection)
- Business model (service catalog positioning, pricing, go-to-market)
- Security posture (MITRE ATLAS mapping, red-team scope)
- Self-healing operations (MTTR targets, chaos experiments)

**Deliverables:**
1. Architecture document (≥5000 words)
2. Prototype implementation (working demo, not production-ready)
3. Business case with financial projections (3-year horizon)
4. Governance compliance matrix
5. 45-minute presentation deck
6. 5-minute video demo

**Timeline:** Weeks 8–12 (5 weeks, with mentorship sessions weekly)

**Mentor pairing:** Each candidate is paired with a senior architect mentor who provides weekly 1:1 guidance (30 min/week). Mentors are drawn from the pool of previously certified Harness Architects and senior technical leadership.

---

## Assessment & Grading

| Component | Weight | Minimum Pass |
|-----------|--------|--------------|
| Weekly labs (11 labs) | 30% | 70% average |
| Peer review participation | 10% | Active in ≥8/11 weeks |
| Capstone document | 30% | 80% on rubric |
| Capstone defense | 30% | 80% on rubric |

**Overall pass threshold:** 80% weighted average across all components.

**Distinction:** ≥90% overall + panel unanimous recommendation → "Harness Architect with Distinction"

**Failure policy:** Candidates who fail may resubmit capstone once (within 4 weeks). Second failure requires repeating the full program in the next cohort cycle.

---

## Certification Maintenance

- **Validity:** 36 months from certification date
- **Recertification:** Submit updated capstone reflecting current platform capabilities + 1-hour defense
- **Continuing education:** Minimum 40 hours/year of AI-related professional development (conferences, papers, courses)
- **Community obligation:** Mentor at least 1 Professional-level candidate per year
- **Revocation:** Certification may be revoked for ethical violations or failure to maintain continuing education

---

## Program Logistics

- **Schedule:** 2 cohorts per year (Q1 start, Q3 start)
- **Format:** Hybrid (2 days/week in-person at FPT Academy campus + remote labs)
- **Instructor team:** 2 lead instructors (certified Harness Architects) + 3 TAs + guest lecturers from industry
- **Lab infrastructure:** Dedicated kind cluster per candidate with full AgentOps stack
- **Cost:** Internal FPT employees — sponsored by business unit; external — contact FPT Academy for pricing
- **Prerequisites verification:** Portfolio review + 30-minute technical interview before admission

---

## Appendix: Track-Week Matrix

| Week | T1 Architecture | T2 AgentOps | T3 Responsible AI | T4 Vertical | T5 Business |
|------|----------------|-------------|-------------------|-------------|-------------|
| 1 | ★★★ | ★ | | | |
| 2 | ★★★ | | ★ | | |
| 3 | ★ | ★★★ | | | |
| 4 | | ★★★ | | ★ | |
| 5 | | | ★★★ | | ★ |
| 6 | | | ★★★ | | |
| 7 | | ★★★ | | | |
| 8 | | | | ★★★ | ★ |
| 9 | | ★★★ | | | ★ |
| 10 | | | | ★ | ★★★ |
| 11 | | | ★ | | ★★★ |
| 12 | ★★ | ★★ | ★★ | ★★ | ★★ |

★ = minor focus, ★★ = moderate, ★★★ = primary focus for the week
