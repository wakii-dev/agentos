# Phase 1 — Hardening (Q3 2026, 90 days)

> Goal: đóng 3 P0 gaps về compliance + formalize 2 missing roles + publish Customer Zero case study. **CASAN score 3.4 → 4.0**.

## Timeline

- **Start:** 2026-07-01
- **End:** 2026-09-30
- **Duration:** 90 days (12 weeks)

## Workstreams

| ID | Title | Pri | Spec | Status |
|---|---|---|---|---|
| ws-1.1 | OWASP Agentic Top 10 Mapping | P0 | [spec](./ws-1.1-owasp-agentic-mapping.md) | 📋 TODO |
| ws-1.2 | CSA MAESTRO Threat Model | P0 | (TBD) | 📝 SPEC_TODO |
| ws-1.3 | ISO 42001 System Readiness | P0 | (TBD) | 📝 SPEC_TODO |
| ws-1.4 | Prompt Injection Test Suite | P0 | [spec](./ws-1.4-prompt-injection-test-suite.md) | 📋 TODO |
| ws-1.5 | AI Delegation L0–L5 Mapping | P1 | [spec](./ws-1.5-ai-delegation-l0-l5.md) | 📋 TODO |
| ws-1.6 | Outcome KPI Dashboard | P1 | (TBD) | 📝 SPEC_TODO |
| ws-1.7 | Validator Engineer Team | P1 | (TBD) | 📝 SPEC_TODO |
| ws-1.8 | AgentOps Engineer Team | P1 | (TBD) | 📝 SPEC_TODO |
| ws-1.9 | Data Lineage POC | P2 | (TBD) | 📝 SPEC_TODO |
| ws-1.10 | Customer Zero Case Study | P1 | (TBD) | 📝 SPEC_TODO |

## Suggested execution order (with parallelism)

```mermaid
gantt
    title Phase 1 — Suggested execution order
    dateFormat  YYYY-MM-DD
    axisFormat  W%V

    section Track A (Security)
    ws-1.1 OWASP mapping       :a1, 2026-07-01, 28d
    ws-1.2 MAESTRO threat       :a2, 2026-07-08, 21d
    ws-1.4 Prompt inj tests     :after a1, 21d

    section Track B (Compliance)
    ws-1.3 ISO 42001 readiness :b1, 2026-07-15, 42d

    section Track C (Architecture)
    ws-1.5 AI Delegation L0-L5 :c1, 2026-07-29, 21d

    section Track D (Operations)
    ws-1.6 KPI dashboard       :d1, 2026-08-05, 28d

    section Track E (People)
    ws-1.7 Validator team      :e1, 2026-07-29, 56d
    ws-1.8 AgentOps team       :e2, 2026-07-29, 56d

    section Track F (Other)
    ws-1.9 Lineage POC         :f1, 2026-08-19, 21d
    ws-1.10 Customer Zero      :f2, 2026-09-02, 28d
```

Parallel tracks A-F có thể chạy đồng thời với agents khác nhau.

## Phase 1 Exit Criteria (Stage Gate)

Tất cả các tiêu chí phải pass để chuyển sang Phase 2:

| # | Criterion | Threshold | Verifier |
|---|---|---|---|
| 1 | OWASP Agentic Top 10 control coverage | 10/10 explicit mapping | Security Review |
| 2 | CSA MAESTRO threat model signed off | 7 layers documented | AIX Tổ Chiến lược |
| 3 | ISO 42001 self-assessment + audit-ready bundle | ≥ 75% + bundle export < 5 phút | Internal team |
| 4 | Prompt injection block rate (top 10 OWASP attacks) | ≥ 95% | Pytest CI metric |
| 5 | AI Delegation L0-L5 explicit | 12/12 agent types tagged | Code review + ADR |
| 6 | Outcome KPI dashboard live | Yes, ≥ 4 weeks data | Grafana |
| 7 | Validator Engineer team operational | 3 FTE hired + golden datasets | Eng Manager |
| 8 | AgentOps Engineer team + on-call | 2 FTE hired + 24/7 coverage | SLA report |
| 9 | Production SLA | ≥ 99.0% 4 weeks running | OTel dashboard |
| 10 | Customer Zero case study | Published + leadership approved | CAIXO FPT Retail |
| 11 | **CASAN re-assessment** | **≥ 4.0 avg, ≥ 3.5 each axis** | External CASAN auditor |

## Risks specific to Phase 1

| Risk | Mitigation |
|---|---|
| OWASP Agentic Top 10 mapping reveals more gaps than expected | Time-box gap analysis to 2 weeks; defer non-P0 to Phase 2 if needed |
| Hiring Validator/AgentOps Eng slow (talent shortage) | Internal upskilling FPT pool; remote-friendly; parallel contractor track |
| ISO 42001 self-assessment fails ≥75% threshold | Buffer 2 weeks remediation budget; engage 1-month external advisory if needed |

## How to start

When all 10 specs in this phase are drafted + reviewed:

1. Verify exit criteria of "spec readiness" with human reviewer
2. Spawn 1 AI agent per workstream (parallelism per Gantt above)
3. Each agent reads its spec + 00-conventions.md, then executes
4. Daily standup checks master plan dashboard
5. When all WS = DONE, run Phase 1 exit criteria checklist
6. If pass: proceed to Phase 2; if fail: remediate (max 2 weeks) before re-attempt
