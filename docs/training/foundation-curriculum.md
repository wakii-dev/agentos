# Foundation Certification Curriculum — AI-Native Engineer (FPT Academy)

> **Version:** 1.0
> **Duration:** 8–16 hours (self-paced online)
> **Target audience:** All engineers joining AgentOps-enabled projects
> **Prerequisite:** Basic programming proficiency (any language); familiarity with REST APIs
> **Certification:** FPT Academy AI-Native Engineer — Foundation Level
> **Validity:** 12 months (annual recertification required)

---

## Program Overview

The Foundation certification ensures every engineer working with AI-powered systems understands the fundamentals of responsible AI usage, prompt engineering, data protection, and security awareness. This is the mandatory baseline before any engineer interacts with production AI systems at FPT.

Completion of all 6 modules + passing the final assessment (≥ 80%) awards the Foundation certificate. Engineers who fail may retake after a 7-day cooling period (max 3 attempts per cohort cycle).

---

## Module A: AI Tools Usage in Enterprise Context

**Duration:** 2–3 hours
**Learning Outcomes:**
- Identify the AI tools available in the AgentOps platform (LLM APIs, agent runtime, builder copilot, knowledge layer)
- Demonstrate correct usage of the AI Builder to create a simple workflow from natural language
- Explain the 5-tier CASAN architecture and where AI tools fit within each tier
- Distinguish between L0–L5 delegation levels and identify which tasks require human approval

**Content Outline:**
1. Introduction to AgentOps platform architecture (30 min)
   - 5-tier overview: Architecture → Data → Agent & Tool → Orchestration → Governance
   - Platform components: runtime, API, UI, domain packs, templates
2. AI Builder Copilot hands-on (45 min)
   - Creating workflows from natural language descriptions
   - Multi-turn refinement: providing feedback to improve AI output
   - Validation and testing before deployment
3. Delegation Levels deep-dive (30 min)
   - L0 (Full Human) through L5 (Full Autonomous)
   - Decision matrix: when to escalate vs. when to trust AI output
   - Real examples from FPT Retail and Long Châu deployments
4. Tool ecosystem (30 min)
   - MCP protocol and tool registry
   - Knowledge layer and RAG retrieval
   - Agent memory and context management

**Lab Exercise:** `docs/training/labs/foundation-lab-1.md`
**Time Budget:** 45 min hands-on
**Assessment:** Multiple-choice quiz (20 questions, 80% pass threshold) + 1 practical task (create a workflow using AI Builder)

---

## Module B: Prompt Engineering Basics

**Duration:** 2–3 hours
**Learning Outcomes:**
- Apply structured prompting techniques (role, context, task, format, constraints)
- Write effective system prompts for domain-specific agents
- Evaluate prompt quality using the eval harness framework
- Optimize prompts for cost efficiency (token usage, model selection)

**Content Outline:**
1. Prompt anatomy and structure (30 min)
   - Role assignment and persona definition
   - Context injection: what information the model needs
   - Task specification: clear, measurable instructions
   - Output format constraints: JSON, markdown, structured data
   - Guardrails: what the model should NOT do
2. Advanced techniques (45 min)
   - Chain-of-thought prompting for complex reasoning
   - Few-shot examples: when and how to use them
   - Retrieval-augmented generation (RAG) prompt patterns
   - Multi-turn conversation design
3. Cost optimization (30 min)
   - Token counting and budget awareness
   - Model selection strategy: haiku for simple tasks, sonnet for complex
   - Caching strategies for repeated queries
   - Batch processing patterns
4. Evaluation and iteration (30 min)
   - Using the eval harness to measure prompt effectiveness
   - A/B testing prompts with golden datasets
   - Regression detection when prompts change

**Lab Exercise:** `docs/training/labs/foundation-lab-2.md`
**Time Budget:** 60 min hands-on
**Assessment:** Practical assignment — write 3 prompts for given scenarios, evaluated against rubric (clarity, specificity, cost-efficiency, safety)

---

## Module C: Ethics and Responsible AI

**Duration:** 1.5–2 hours
**Learning Outcomes:**
- Articulate FPT's Responsible AI principles and their application in daily work
- Identify ethical risks in AI system design (bias, fairness, transparency, accountability)
- Apply the Responsible AI Checklist before deploying any AI-powered feature
- Explain the BMAD operating model and the role of human oversight (Approver role)

**Content Outline:**
1. FPT Responsible AI principles (30 min)
   - Transparency: users know when AI is involved
   - Fairness: no discriminatory outcomes
   - Accountability: clear ownership chain (BMAD roles)
   - Privacy: data minimization, purpose limitation
   - Safety: fail-safe defaults, human override capability
2. Bias and fairness in practice (30 min)
   - Sources of bias: training data, prompt design, evaluation criteria
   - Vietnamese-specific considerations: language bias, cultural context
   - Mitigation strategies: diverse test sets, adversarial evaluation, human review
3. Responsible AI Checklist walkthrough (30 min)
   - 12-item checklist for L3+ deployments
   - Evidence requirements for each item
   - Integration with PR review process
4. Case studies: ethical dilemmas (30 min)
   - HR domain: salary prediction fairness across gender/region
   - Customer support: escalation bias
   - Financial reconciliation: error attribution fairness

**Lab Exercise:** `docs/training/labs/foundation-lab-3.md`
**Time Budget:** 30 min case analysis
**Assessment:** Written analysis of an ethical scenario (500 words minimum) + checklist completion for a sample deployment

---

## Module D: Data Loss Prevention (DLP) Basics

**Duration:** 1.5–2 hours
**Learning Outcomes:**
- Classify data sensitivity levels (public, internal, confidential, restricted)
- Apply PII redaction policies correctly when working with AI systems
- Configure tenant data isolation in multi-tenant environments
- Identify and report data leakage risks in AI pipelines

**Content Outline:**
1. Data classification framework (30 min)
   - 4-level classification: Public → Internal → Confidential → Restricted
   - Vietnamese regulatory context: PDPD (Personal Data Protection Decree), Cybersecurity Law
   - Industry-specific requirements: banking (SBV), healthcare (MOH), retail (consumer protection)
2. PII redaction in AgentOps (30 min)
   - Redaction policies r1–r12 (financial, HR, health data)
   - How the redactor works: pre-LLM scrubbing, post-LLM verification
   - Testing redaction: golden dataset approach
   - Audit trail: what gets logged, what doesn't
3. Multi-tenant data isolation (30 min)
   - Tenant boundary enforcement in the platform
   - Cross-tenant leak prevention: query filters, namespace isolation
   - GDPR-aligned data lifecycle: retention, deletion, portability
4. AI-specific DLP risks (30 min)
   - Prompt injection leading to data exfiltration
   - Model memorization and training data leakage
   - Context window overflow exposing previous conversation data
   - Third-party API data retention policies

**Lab Exercise:** `docs/training/labs/foundation-lab-4.md`
**Time Budget:** 45 min hands-on
**Assessment:** Practical task — identify 5 DLP violations in a sample workflow configuration + propose fixes

---

## Module E: Prompt Injection Awareness

**Duration:** 1.5–2 hours
**Learning Outcomes:**
- Explain direct and indirect prompt injection attack vectors
- Identify prompt injection vulnerabilities in workflow configurations
- Apply defensive patterns: input validation, output filtering, privilege separation
- Use the adversarial test suite to validate prompt safety

**Content Outline:**
1. Attack taxonomy (30 min)
   - Direct injection: user input overrides system prompt
   - Indirect injection: poisoned data in retrieval context
   - Jailbreak: bypassing safety guardrails
   - Memory poisoning: corrupting agent long-term memory
   - Privilege escalation: tricking agent into unauthorized actions
2. Real-world examples (30 min)
   - OWASP Agentic Top 10 mapping to AgentOps
   - CSA MAESTRO 7-layer threat model overview
   - Case studies: injection attacks in production systems (anonymized)
3. Defensive patterns (30 min)
   - Input sanitization and validation layers
   - System prompt hardening techniques
   - Output filtering and content safety checks
   - Privilege separation: least-privilege tool access
   - Canary tokens for injection detection
4. Testing and validation (30 min)
   - Using the adversarial corpus (57 test cases)
   - Writing custom injection tests for domain-specific agents
   - CI integration: security test gates
   - Incident response: what to do when injection is detected

**Lab Exercise:** `docs/training/labs/foundation-lab-5.md`
**Time Budget:** 45 min hands-on
**Assessment:** Practical task — run adversarial test suite against a sample agent, identify 3 vulnerabilities, propose mitigations

---

## Module F: Responsible-Use Case Studies

**Duration:** 1.5–2 hours
**Learning Outcomes:**
- Analyze real deployment scenarios for responsible AI compliance
- Apply the complete CASAN governance framework to evaluate a system
- Propose improvements to existing systems based on responsible AI principles
- Document lessons learned in a structured format for team knowledge sharing

**Content Outline:**
1. Case Study 1: Tax Reconciliation (Customer Zero) (30 min)
   - Architecture decisions and their ethical implications
   - Human oversight design: where L3+ gates are placed
   - Data handling: PII in financial records, redaction strategy
   - Outcome measurement: fairness of error attribution
2. Case Study 2: HR Payroll Processing (30 min)
   - Salary data sensitivity and access control
   - Bias risks in performance-linked calculations
   - Regulatory compliance: Vietnamese labor law requirements
   - Audit trail requirements for HR decisions
3. Case Study 3: Multi-tenant Customer Support (30 min)
   - Tenant isolation failures: what could go wrong
   - Escalation bias: ensuring fair treatment across customer tiers
   - Knowledge base contamination: preventing cross-tenant information leakage
   - SLA compliance monitoring and alerting
4. Synthesis and reflection (30 min)
   - Common patterns across case studies
   - Building a personal responsible AI checklist
   - Contributing to team knowledge base
   - Continuous improvement: how to report and fix governance gaps

**Lab Exercise:** `docs/training/labs/foundation-lab-6.md`
**Time Budget:** 45 min case analysis + written reflection
**Assessment:** Written report (800 words minimum) analyzing a new scenario using CASAN framework, identifying risks, proposing mitigations, and documenting governance controls

---

## Final Assessment

**Format:** Combined practical + written (2 hours total)
- Part 1: Multiple-choice (40 questions, 30 min) — covers all 6 modules
- Part 2: Practical tasks (60 min) — create a workflow, identify security issues, apply redaction
- Part 3: Written analysis (30 min) — ethical scenario evaluation

**Passing criteria:** ≥ 80% overall, no module below 60%
**Retake policy:** 7-day cooling period, max 3 attempts per cohort cycle
**Proctoring:** Online proctored via FPT Academy platform

---

## Certification Maintenance

- Valid for 12 months from award date
- Recertification: abbreviated assessment (Part 1 only, 30 min) + evidence of continued practice
- Automatic extension: engineers who complete Professional certification within validity period get 24-month extension on Foundation
- Revocation: serious responsible AI violations may trigger immediate revocation pending investigation
