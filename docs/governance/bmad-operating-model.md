# BMAD Operating Model — AgentOps Team

> **Document ID:** CASAN-GOV-001
> **Version:** 1.0
> **Created:** 2026-05-23
> **Owner:** Engineering Manager
> **Charter Sign-off:** `[PENDING]` CAIXO + Engineering Manager

---

## 1. BMAD Role Definitions (per CASAN §4.5 / §12.6)

| Role | Actor | Responsibility |
|------|-------|---------------|
| **B (Builder/Architect)** | Human (EM / Tech Lead) | Sets vision, constraints, architecture decisions. Defines WHAT and WHY. |
| **M (Maker/AI Agent)** | AI (Kiro CLI / Claude / Copilot) | Handles analysis, code generation, test generation, doc generation. Executes HOW. |
| **A (Approver/Validator)** | Human (Reviewer / Validator Lead) | Reviews + approves AI output via Responsible AI Checklist. Gates quality. |
| **D (Driver/Operator)** | AgentOps Engineer | Ships, monitors, rolls back. Owns production reliability. |

### Decision Authority by Delegation Level

| DelegationLevel | B | M | A | D |
|-----------------|---|---|---|---|
| L0–L2 | Defines task | Drafts output | Reviews (optional) | N/A |
| L3 | Sets constraints | Executes autonomously | **Mandatory approval** (RAI checklist) | Deploys |
| L4 | Architecture only | Full workflow execution | Spot-check + audit | Monitors + intervenes |
| L5 | Vision only | Autonomous | Periodic audit | Automated ops |

---

## 2. Per-Process BMAD Adoption

Each process below is "AI-first" with a mandatory human checkpoint.

### 2.1 Sprint Planning

| Step | Role | AI-first? | Human Checkpoint |
|------|------|-----------|-----------------|
| Backlog generation from requirements | M | ✅ YES | B prioritizes |
| Risk assessment per item | M | ✅ YES | A reviews risk ratings |
| Capacity estimation | M | ✅ YES | B adjusts based on team context |
| Sprint goal definition | B | NO | B owns |

### 2.2 Code Review

| Step | Role | AI-first? | Human Checkpoint |
|------|------|-----------|-----------------|
| Convention check (ruff, type-checker) | M | ✅ YES | Automated gate |
| Security scan (prompt guardrail, secrets) | M | ✅ YES | Automated gate |
| Logic review + edge cases | M | ✅ YES | A approves merge |
| Architecture impact assessment | M | ✅ YES | B reviews if L3+ change |

### 2.3 Documentation

| Step | Role | AI-first? | Human Checkpoint |
|------|------|-----------|-----------------|
| Generate from code/spec/ADRs | M | ✅ YES | A reviews accuracy |
| API docs auto-generation | M | ✅ YES | A spot-checks |
| ADR drafting (alternatives + tradeoffs) | M | ✅ YES | B chooses + signs |
| User-facing docs | M | ✅ YES | A reviews clarity + correctness |

### 2.4 Incident Postmortem

| Step | Role | AI-first? | Human Checkpoint |
|------|------|-----------|-----------------|
| Timeline synthesis from logs | M | ✅ YES | D verifies accuracy |
| Root cause hypothesis | M | ✅ YES | D + A confirm |
| Action items generation | M | ✅ YES | B prioritizes; D owns execution |
| Lessons learned | B | NO | B writes from experience |

### 2.5 ADR Drafting

| Step | Role | AI-first? | Human Checkpoint |
|------|------|-----------|-----------------|
| Summarize alternatives + tradeoffs | M | ✅ YES | B reviews completeness |
| Impact analysis | M | ✅ YES | A validates |
| Decision | B | NO | B chooses + signs |
| Documentation | M | ✅ YES | A reviews final |

---

## 3. Measurable KPI

### Target
**≥60% of tasks where AI is first-pass executor** by end of Phase 1.

### Measurement Method
- Script: `scripts/measure-bmad-kpi.py`
- Heuristic: classify commits via:
  - Commit message contains `Co-authored-by:` trailer with AI tool name
  - Commit author is a known AI-assisted tool (Kiro CLI, Claude, Copilot)
  - Commit message prefix matches AI-generated patterns
- Window: rolling 30 days
- Baseline: measured at BMAD adoption date (see script output)

### Reporting
- Weekly: automated report via `scripts/measure-bmad-kpi.py` → Slack #agentops-metrics
- Monthly: included in CAIXO report
- Quarterly: trend analysis in sprint retrospective

---

## 4. Integration with Existing Governance

### Responsible AI Checklist (AIMS-RAI-001)
- **A (Approver)** completes checklist for L3+ changes before production
- Checklist items map to BMAD validation gates
- See: `docs/governance/responsible-ai-checklist.md`

### CASAN Self-Assessment
- `scripts/casan-assess.py` axis "Roles & Skills" now includes BMAD adoption score
- Target: axis score ≥4.0 when team fully staffed + BMAD operational

### Delegation Level Enforcement
- L3+ changes require A (human approval) before merge
- Enforced via: `services/runtime/agents/delegation_hint.py` → `requires_human_approval()`
- D (operator) checks deploy readiness via `casan-assess` + responsible-ai-checklist

---

## 5. Charter Sign-off

| Role | Name | Date | Signature |
|------|------|------|-----------|
| CAIXO | `[PENDING]` | | |
| Engineering Manager | `[PENDING]` | | |
| Validator Lead (L3) | `[PENDING — not yet hired]` | | |
| Senior AgentOps Engineer | `[PENDING — not yet hired]` | | |

---

## 6. Review Cadence

- **Monthly:** KPI review (% AI-first-pass)
- **Quarterly:** Process effectiveness review (are human checkpoints adding value?)
- **Annually:** Full BMAD model revision (roles, processes, thresholds)
