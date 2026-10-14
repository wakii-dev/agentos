# Conference Talk Abstracts — 2027 Speaking Pipeline

> **Owner:** `[HUMAN-FILL: VP Engineering / Head of Research]`
> **Status:** Drafts for CFP submission
> **Speaker bio:** See end of document

---

## Talk 1: "From CASAN 3.4 to 5.0 — A Practitioner's Guide to AI-Native Maturity"

**Target conference:** AI Summit Singapore 2027
**Audience:** Enterprise technology leaders, AI strategy executives (500+ attendees)
**Format:** Keynote (30 min) or breakout (45 min)

**Abstract:** This talk presents the complete journey of transforming a traditional enterprise IT organization into an AI-native operation, measured by the CASAN (Comprehensive AI System Assessment for Native operations) framework. We share concrete metrics from a 4-phase transformation spanning 18 months: how we moved from ad-hoc AI experiments (Level 3.4) to a fully AI-native organization (Level 5.0) where AI is not a tool but the operating system of the business. Attendees will learn the 8-axis assessment methodology, common pitfalls at each maturity level, and practical strategies for overcoming organizational resistance. We present real data: 1,405 automated tests, 35 work streams, 45 architectural decisions, and measurable business outcomes (80% labor reduction, 87% error reduction, 97% speed improvement in anchor use cases). This is not a vendor pitch — it's a practitioner's honest account of what works, what doesn't, and what we'd do differently.

---

## Talk 2: "Outcome-Based Pricing for AI Services — Aligning Vendor and Customer Incentives"

**Target conference:** SaaStr Annual 2027 (San Francisco)
**Audience:** SaaS founders, revenue leaders, pricing strategists (10,000+ attendees)
**Format:** Breakout session (30 min + 15 min Q&A)

**Abstract:** The traditional SaaS pricing model (per-seat, per-feature subscription) fails for AI services because it decouples vendor revenue from customer value. We present a novel pricing framework where the AI service provider's revenue is directly tied to measurable customer outcomes: cost savings, error reduction, speed improvement, and revenue uplift. Drawing on 12 months of production data from enterprise deployments in Vietnam, we share the mechanics of outcome-based pricing: how to establish baselines, measure outcomes independently, handle disputes, and structure contracts that align incentives. We present 5 pricing models (subscription, outcome-based, usage-based, revenue-share, hybrid) with worked examples and customer reaction data. Key finding: outcome-based contracts achieve 50-100% higher total revenue than equivalent subscriptions while delivering higher customer satisfaction (NPS +15 points). We also share failures: cases where outcome measurement was too complex, baselines were disputed, or external factors confounded attribution.

---

## Talk 3: "Sovereign AI in Southeast Asia — Data Residency Without Sacrificing Scale"

**Target conference:** GovTech Summit ASEAN 2027 (Bangkok)
**Audience:** Government CIOs, public sector technology leaders, policy makers (300+ attendees)
**Format:** Panel + presentation (20 min presentation + 25 min panel)

**Abstract:** Southeast Asian governments face a dilemma: adopt AI for citizen services (efficiency, accessibility, cost reduction) while maintaining data sovereignty (citizen data stays within national borders, under national law). This talk presents a practical architecture for sovereign AI deployment that achieves both goals simultaneously. We demonstrate a 4-layer sovereign stack (infrastructure, platform, model, data) with 4 deployment options ranging from full on-premise to managed cloud with data residency guarantees. Case study: deploying AI-powered financial reconciliation for a Vietnamese enterprise with strict Cybersecurity Law compliance, achieving 97% processing time reduction while keeping all citizen data within Vietnam. We address the cost question honestly: sovereign deployment costs 2-3× more than cloud-only, but enables access to regulated markets worth 10× the premium. Practical guidance for government procurement officers evaluating AI platforms.

---

## Talk 4: "Building AI Agent Marketplaces — Platform Economics for the Agentic Era"

**Target conference:** Platform Summit 2027 (London)
**Audience:** Platform builders, marketplace operators, product leaders (400+ attendees)
**Format:** Breakout session (40 min)

**Abstract:** AI agent marketplaces are fundamentally different from traditional software marketplaces. Agents are adaptive (they learn from deployment context), interactive (they work with other agents), and their quality is context-dependent (the same agent performs differently for different customers). This talk examines the economic principles governing AI agent marketplaces, drawing on our experience building and operating a marketplace with 22+ agents and growing. We cover: network effects unique to AI (data network effects, multi-agent complementarity), quality assurance economics (the "lemons problem" for AI agents), revenue share optimization (why 30/70 works), and growth strategies (solving the chicken-and-egg problem). Practical insights for anyone building or participating in AI agent ecosystems.

---

## Talk 5: "Cross-Domain AI Orchestration — Breaking Enterprise Silos with DSL v2"

**Target conference:** QCon London 2027
**Audience:** Software architects, engineering leaders (1,500+ attendees)
**Format:** Track talk (50 min)

**Abstract:** Enterprise AI typically operates in departmental silos: a finance AI, an HR AI, a customer service AI. Each delivers value within its domain but cannot leverage insights from other domains. We present DSL v2 (Domain Specification Language version 2), a declarative workflow language designed for cross-domain AI orchestration. DSL v2 introduces primitives for entity resolution across domain boundaries, typed data contracts between domains, additive RBAC composition, and comprehensive audit trails. We demonstrate a production workflow ("Đối Soát Tổng Quan") that orchestrates finance, tax, and operations domains simultaneously, reducing a 12-day sequential process to 6 hours of parallel execution while discovering cross-domain fraud patterns invisible to single-domain analysis. Technical deep-dive into entity resolution (deterministic + fuzzy + AI-assisted), cross-domain RBAC (intersection-based), and fault isolation patterns. Code examples in DSL v2 JSON format.

---

## Talk 6: "Continuous Red-Teaming for AI Systems — 24/7 Adversarial Testing in Production"

**Target conference:** Black Hat Asia 2027 (Singapore)
**Audience:** Security professionals, red team operators, AI security researchers (2,000+ attendees)
**Format:** Briefing (50 min)

**Abstract:** Traditional penetration testing (annual, point-in-time) is insufficient for AI systems that evolve continuously through fine-tuning, prompt updates, and behavioral drift. We present a continuous red-team program operating at three tiers: automated (every 6 hours via CI), weekly manual (extended attack vectors), and quarterly deep (full MITRE ATLAS coverage). We share our test suite covering 12 ATLAS techniques, 11 Sigma detection rules, and novel attack chains specific to multi-agent systems. Key findings: prompt injection bypass rates, model extraction feasibility, cross-tenant data leakage vectors, and delegation level escalation attacks. We release our fast-subset test framework as open source (37 tests, < 5 min execution) for other organizations to adopt. Honest discussion of what automated testing catches (95% of known vectors) and what it misses (novel attacks, social engineering, supply chain).

---

## Talk 7: "Self-Healing AI Operations — 7 Automation Patterns for Sub-10-Minute MTTR"

**Target conference:** SREcon Asia/Pacific 2027
**Audience:** SREs, platform engineers, DevOps leaders (800+ attendees)
**Format:** Talk (35 min + 10 min Q&A)

**Abstract:** AI systems in production fail in ways traditional software doesn't: model quality degrades silently, token costs spike unexpectedly, prompt injections bypass defenses, and multi-agent workflows deadlock. We present 7 self-healing automation patterns that reduced our Mean Time to Recovery from 32 minutes (P90) to under 7 minutes: retry-tuner (adaptive retry with backoff learning), auto-scaler (predictive scaling based on workflow queue depth), quality-rollback (automatic model version rollback on accuracy drop), model-failover (cascade to backup models on primary failure), anomaly-detector (statistical + ML-based anomaly detection on all metrics), chaos-runner (weekly chaos engineering with auto-remediation verification), and runbook-executor (AI-driven runbook execution for known failure modes). Each pattern presented with architecture diagram, implementation details, failure modes, and production metrics. We share our auto-recovery rate (90.5%) and the 9.5% of incidents that still require human intervention (and why).

---

## Talk 8: "The BMAD Operating Model — Human-AI Collaboration at Enterprise Scale"

**Target conference:** Agile Alliance Conference 2027
**Audience:** Agile practitioners, engineering managers, organizational designers (3,000+ attendees)
**Format:** Experience report (30 min)

**Abstract:** How do you organize a team where AI is a first-class contributor, not just a tool? We present the BMAD (Builder-Maker-Approver-Driver) operating model, a framework for human-AI collaboration that clearly delineates responsibilities: Builders (humans) set vision and constraints, Makers (AI) execute analysis and generation, Approvers (humans) gate quality, and Drivers (humans) ship and monitor. We share 12 months of production data: AI handles 60%+ of first-pass execution (code generation, test generation, documentation, analysis), while humans focus on architecture decisions, quality review, and customer relationships. Key metrics: 4.2% → 65% AI-first task execution rate; 0 P0/P1 quality issues from AI-generated code (with human review gate); 30% faster delivery velocity. We discuss failures: cases where AI overstepped (architecture decisions), where humans under-reviewed (quality gaps), and how we calibrated the delegation levels (L0-L5) through iterative learning.

---

## Talk 9: "Fine-Tuning Domain Models for Vietnamese Enterprise — From Foundation to Specialist"

**Target conference:** SEA ML Conference 2027 (Ho Chi Minh City)
**Audience:** ML engineers, NLP researchers, Vietnamese AI practitioners (500+ attendees)
**Format:** Technical talk (45 min)

**Abstract:** Foundation models (Claude, GPT-4) perform well on general tasks but underperform on Vietnamese enterprise-specific domains: tax reconciliation terminology, pharmaceutical compliance language, banking regulation interpretation. We present our fine-tuning pipeline for creating domain-specialist models that outperform foundation models on domain tasks while costing 60% less per inference. Pipeline components: dataset builder (audit log → redaction → deduplication → 80/10/10 split → synthetic augmentation), training methodology (LoRA on Llama 3.1 8B, 4-bit quantization), evaluation framework (accuracy vs. Sonnet baseline, cost comparison, latency measurement), and A/B routing (90/10 traffic split with automatic kill-switch). Results: domain models achieve 94% accuracy on tax reconciliation (vs. 87% for Sonnet) at 40% of the cost. We discuss IP protection (model weights as trade secret), continuous learning (quarterly retraining), and the decision framework for when to fine-tune vs. when to use foundation models.

---

## Talk 10: "EU AI Act Compliance for AI Platforms — A Technical Implementation Guide"

**Target conference:** AI Governance Global Forum 2027 (Brussels)
**Audience:** Compliance officers, AI governance professionals, regulators (400+ attendees)
**Format:** Workshop (90 min)

**Abstract:** The EU AI Act (Regulation 2024/1689) is now enforceable, but practical implementation guidance remains scarce. This workshop provides a technical implementation guide for AI platform providers, based on our experience achieving full compliance for a multi-tenant enterprise AI platform. We cover: risk classification (how to classify your AI systems across the 4-tier risk taxonomy), conformity assessment (what documentation is required and how to generate it automatically), transparency obligations (AI system cards, user notification, explainability), human oversight (4 implementation modes: Stop, Override, Intervene, Audit), post-market monitoring (continuous performance tracking, drift detection, serious incident reporting), and GPAI compliance (foundation model register, transparency reports). Hands-on exercises: participants will classify sample AI systems, draft system cards, and design human oversight mechanisms. We share our open-source compliance toolkit (system card generator, risk classifier, post-market monitoring dashboard).

---

## Speaker Bio

`[HUMAN-FILL: Speaker name]`, `[HUMAN-FILL: Title]` at FPT Information System Corporation. Led the AgentOps platform from concept to CASAN Cấp 5 (Native) certification — the first Vietnamese enterprise AI platform to achieve the highest AI-native maturity level. Previously: `[HUMAN-FILL: Previous roles]`. Research interests: AI governance, platform economics, sovereign AI architectures. Publications: `[HUMAN-FILL: Key publications]`. Speaking experience: `[HUMAN-FILL: Previous conferences]`.
