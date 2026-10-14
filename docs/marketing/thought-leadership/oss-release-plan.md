# Open-Source Release Plan

> **Owner:** AgentOps Platform Team
> **Status:** Planning — target Q4 2026 for first release
> **License proposal:** Apache 2.0 (permissive, enterprise-friendly)
> **Last updated:** 2026-05-23

---

## 1. Release Strategy

Release selected components that demonstrate CASAN methodology value without exposing FPT-proprietary business logic, customer data, or competitive advantages. Goal: build community, establish thought leadership, attract contributors, and create ecosystem effects.

### Principles
- **No customer data:** All examples use synthetic/anonymized data
- **No FPT-specific rules:** Redaction policies, domain packs, and routing rules are generic
- **No competitive secrets:** Business model details, pricing logic, and customer-specific configurations excluded
- **Useful standalone:** Each released component must be independently valuable without the full AgentOps platform

---

## 2. Component Releases

### 2.1 CASAN Assessment CLI

**Source:** `scripts/casan-assess.py` + `scripts/casan_assess_rubric.yaml`
**Scope:** Self-assessment tool + configurable rubric format
**What's included:**
- Assessment engine (Python CLI)
- Rubric YAML schema and example rubric
- Documentation on creating custom rubrics
- CI/CD integration examples (GitHub Actions, GitLab CI)

**What's excluded:**
- FPT-specific rubric indicators (paths, internal tool names)
- Internal scoring history and benchmarks

**README draft:**
```markdown
# CASAN Assess — AI Maturity Self-Assessment CLI

Measure your organization's AI agent system maturity across 8 axes.
Define custom rubrics in YAML, run automated checks against your codebase.

## Quick Start
pip install casan-assess
casan-assess --rubric my-rubric.yaml --target 4.0

## Features
- 8-axis maturity model (configurable)
- YAML-based rubric definition
- CI/CD gate integration
- JSON output for dashboards
```

**License:** Apache 2.0
**Target release:** Q4 2026

---

### 2.2 Eval Framework

**Source:** `services/runtime/ai/eval/` (selected modules)
**Scope:** Model evaluation harness for accuracy, cost, latency comparison
**What's included:**
- Eval runner (Python)
- Metric collectors (accuracy, latency, cost, faithfulness)
- Comparison framework (model A vs model B)
- Report generator (Markdown + JSON)
- Example eval suites (generic NLU tasks)

**What's excluded:**
- FPT-specific eval datasets
- Production model configurations
- Fine-tuned model evaluation results
- Customer-specific quality thresholds

**README draft:**
```markdown
# AgentOps Eval — AI Model Evaluation Harness

Compare AI models on accuracy, cost, and latency for your use cases.
Run evaluations locally or in CI/CD pipelines.

## Quick Start
pip install agentops-eval
agentops-eval run --suite my-suite.yaml --models claude,gpt4,llama

## Features
- Multi-model comparison
- Cost tracking per evaluation
- Latency percentile reporting
- Faithfulness scoring (RAG)
- CI/CD integration
```

**License:** Apache 2.0
**Target release:** Q4 2026

---

### 2.3 MCP Protocol JSON Schema

**Source:** `templates/_schema/` (MCP-related schemas)
**Scope:** JSON Schema definitions for Model Context Protocol tool registration
**What's included:**
- Tool definition schema
- Tool invocation schema
- Tool response schema
- Validation library (Python + TypeScript)
- Example tool definitions (generic: calculator, web-search, file-read)

**What's excluded:**
- FPT-specific tool implementations
- Internal tool registry data
- Customer-specific tool configurations

**README draft:**
```markdown
# MCP Schema — Model Context Protocol JSON Schema

Formal JSON Schema definitions for MCP tool registration and invocation.
Validate your MCP tool definitions before deployment.

## Quick Start
npm install @agentops/mcp-schema
npx mcp-validate my-tool.json

## Features
- JSON Schema for tool definition, invocation, response
- Python + TypeScript validation libraries
- Example tool definitions
- Schema versioning (v1, v2)
```

**License:** Apache 2.0
**Target release:** Q1 2027

---

### 2.4 Redactor Base Policies

**Source:** `services/runtime/ai/redactor.py` (base patterns only)
**Scope:** PII redaction patterns for common data types (no FPT-specific rules)
**What's included:**
- Base redaction engine (Python)
- Generic PII patterns: email, phone (international formats), credit card (Luhn), SSN patterns
- Vietnamese-specific patterns: CCCD/CMND format, Vietnamese phone numbers, Vietnamese names (common patterns)
- Configurable policy YAML format
- Test suite with synthetic data

**What's excluded:**
- FPT-specific redaction rules (r7–r12 for HR domain)
- Customer-specific PII patterns
- Production redaction logs or statistics
- Domain-specific redaction (medical, financial beyond generic)

**README draft:**
```markdown
# AgentOps Redactor — PII Redaction for AI Systems

Detect and redact personally identifiable information before sending to AI models.
Configurable policies, Vietnamese language support, audit logging.

## Quick Start
pip install agentops-redactor
from agentops_redactor import Redactor
r = Redactor(policy="default")
safe_text = r.redact("Call me at 0912345678")

## Features
- 15+ PII pattern types
- Vietnamese PII support (CCCD, phone, names)
- Configurable policies (YAML)
- Audit logging (what was redacted, where)
- Reversible redaction (with key)
```

**License:** Apache 2.0
**Target release:** Q1 2027

---

## 3. Release Process

### Per-component checklist

- [ ] Code extracted to standalone repository
- [ ] All FPT-specific references removed (paths, names, internal URLs)
- [ ] All customer data removed; synthetic examples only
- [ ] License file (Apache 2.0) added
- [ ] CONTRIBUTING.md with DCO sign-off requirement
- [ ] CI/CD pipeline (GitHub Actions) for tests + lint
- [ ] Documentation (README + docs/ folder)
- [ ] PyPI / npm package published
- [ ] Security audit (no secrets, no internal infra references)
- [ ] Legal review completed [DEFERRED-HUMAN]
- [ ] Marketing announcement prepared

### Governance

- **Maintainers:** AgentOps Platform Team (2 primary + 2 backup)
- **Contribution model:** Fork + PR; DCO sign-off required; 1 maintainer approval to merge
- **Issue triage:** Weekly (Monday) by rotating maintainer
- **Release cadence:** Monthly patch releases; quarterly minor releases
- **Security:** Responsible disclosure via security@[HUMAN-FILL]; 90-day fix window

---

## 4. Community Building

- GitHub organization: `fpt-agentops` (or similar) [HUMAN-FILL]
- Documentation site: GitHub Pages with MkDocs
- Community channel: GitHub Discussions (not Slack — lower barrier)
- Conference talks: Reference OSS components in speaking pipeline
- Academic partnerships: Encourage university contributions
- Metrics: Stars, forks, contributors, issues closed, PyPI downloads

---

## 5. Risk Assessment

| Risk | Likelihood | Impact | Mitigation |
|------|-----------|--------|------------|
| Accidental secret leak in OSS code | Low | High | Automated secret scanning in CI; manual review before first release |
| Competitor uses code without attribution | Medium | Low | Apache 2.0 requires attribution; monitor forks |
| Community expects full platform OSS | Medium | Medium | Clear scope documentation; "these are components, not the platform" |
| Maintenance burden exceeds capacity | Medium | Medium | Start with 4 components only; add more only if team capacity allows |
| Legal challenge on IP ownership | Low | High | Legal review before release [DEFERRED-HUMAN] |

---

## 6. Timeline

| Milestone | Target Date | Status |
|-----------|------------|--------|
| Legal review initiated | 2026-Q3 | [DEFERRED-HUMAN] |
| Code extraction (4 components) | 2026-Q3 | Planning |
| Security audit | 2026-Q3 | Planning |
| First release (CASAN Assess + Eval) | 2026-Q4 | Planning |
| Second release (MCP Schema + Redactor) | 2027-Q1 | Planning |
| Conference announcement | 2027-Q1 (FOSSASIA or FPT Forum) | Planning |
