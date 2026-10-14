---
id: ws-1.1
phase: 1
title: OWASP Agentic Top 10 — Gap Analysis & Mitigation Mapping
status: TODO
priority: P0
owner_agent: none
owner_human: <Security & Compliance Lead>
estimated_effort: 2 FTE × 4 weeks
dependencies: []
created: 2026-05-23
updated: 2026-05-23
---

# WS-1.1 — OWASP Agentic Top 10 Mapping

## Context & Why

CASAN bắt buộc OWASP Agentic Top 10 là **baseline cho mọi Agent vận hành luồng công việc thật ở Cấp 4**. Đây là 1 trong 3 P0 gaps blocking Phase 1 exit.

Hiện AgentOps có technical controls baseline (RBAC, redactor, session vault, audit log, agent identity) nhưng chưa có **explicit mapping** vào OWASP Agentic Top 10 v1.0 (công bố đầu 2026). Mapping này:
- Documents what's covered, what's gap, what's accepted-risk
- Drives implementation của missing controls
- Is reviewed by Tổ Chiến lược AIX as Phase 1 exit gate
- Becomes input cho ws-1.2 (CSA MAESTRO) and ws-1.4 (Prompt Injection Test Suite)

References:
- Roadmap: `docs/architecture/agentops-casan-roadmap-to-level-5.html` §2.1 WS 1.1
- CASAN doc: §5.1 Quản trị và Bảo mật, §14.2 Bảo mật trong Agentic AI
- OWASP Agentic Top 10 v1.0: https://owasp.org/www-project-agentic-security-initiative/
- Existing controls: `services/runtime/agents/` (registry, runtime, policy_engine, governance_agent), `services/runtime/ai/redactor.py`, `services/runtime/session_vault.py`, `services/api/auth.py`, `services/runtime/agent_observability.py`

## Scope

### In scope
- Map all 10 OWASP Agentic risks to existing AgentOps controls
- Identify gaps (risks with no/weak control)
- Implement at least 5 new mitigations to close P0 gaps
- Add CI gate (`scripts/check-agentic-controls.mjs`) that verifies mapping completeness
- Publish mapping doc + ADR for accepted-risk decisions

### Out of scope
- Full implementation of every gap (some go to Phase 2/3 — accept and document)
- External red-team (that's ws-3.2)
- Penetration testing (separate engagement)
- Modifying existing RBAC roles (locked by ADR-0006)

## Acceptance Criteria

1. **AC-1:** File `docs/security/owasp-agentic-mapping.md` exists with:
   - Section per OWASP Agentic risk (LLM01-LLM10 equivalents adapted for agentic + agentic-specific: Tool Misuse, Agent Identity Abuse, Memory Poisoning, Cascading Hallucinations, Excessive Agency, Supply Chain Compromise, Prompt Injection direct+indirect, Insecure Output Handling, Inadequate Sandboxing, Excessive Privileges)
   - For each risk: **Description**, **Current Control(s)** with file:line refs, **Gap**, **Mitigation Plan**, **Status** (Covered / Partial / Gap / Accepted-Risk)
   - Verified by: `test -f docs/security/owasp-agentic-mapping.md && grep -c "^## " docs/security/owasp-agentic-mapping.md` returns ≥ 10
2. **AC-2:** ≥ 5 new mitigations implemented (commit-tracked). Examples:
   - Prompt injection sentinel pattern in `services/runtime/ai/`
   - Agent identity strict validation (reject if mismatch user JWT)
   - Memory poisoning detection (anomaly check on long-term memory writes)
   - Tool registry signature verification
   - Excessive privileges audit (CI rule)
   - Verified by: `git log --oneline | grep "ws-1.1" | wc -l` returns ≥ 5
3. **AC-3:** CI gate script `scripts/check-agentic-controls.mjs` exists and passes:
   - Reads mapping doc
   - Asserts each risk has Status field set
   - Asserts no risk is "Gap" without ADR ref or scheduled WS
   - Verified by: `node scripts/check-agentic-controls.mjs && echo OK` returns 0
4. **AC-4:** ADR(s) added to `docs/roadmap/decisions/` for any "Accepted-Risk" status
   - Verified by: every "Accepted-Risk" in mapping doc references existing ADR file
5. **AC-5:** Mapping doc reviewed + signed off by Security & Compliance Lead
   - Verified by: PR description references reviewer username + approval timestamp
6. **AC-6:** Test suite to verify mitigations are active in runtime
   - Location: `services/tests/security/test_owasp_agentic_controls.py`
   - Coverage: each new mitigation has ≥ 1 unit + 1 integration test
   - Verified by: `.venv/bin/pytest services/tests/security/test_owasp_agentic_controls.py -v` all green

## Technical Approach

### Design summary

3-pass workflow:

1. **Discovery** (week 1): Read OWASP Agentic Top 10 v1.0; for each risk, search codebase for related controls; categorize Covered/Partial/Gap.
2. **Mitigation design** (week 2): For each Gap or Partial, design mitigation. Decide: implement now (P0) vs defer (file ws ticket) vs accept (ADR).
3. **Implementation** (weeks 3-4): Implement P0 mitigations + tests + CI gate.

### Key decisions

- **Use existing patterns** — extend `policy_engine.py` and `governance_agent.py` rather than create new components.
- **Test-first** — write security test → fail → implement mitigation → green.
- **Accept-risk needs ADR** — không silent accept; document trade-off explicitly.

### Existing code to leverage
- `services/runtime/agents/policy_engine.py` — extend with new policy rules per risk
- `services/runtime/agents/governance_agent.py` — extend with pre-execution checks
- `services/runtime/ai/redactor.py` — already covers LLM06 (sensitive info disclosure) for finance domain
- `services/api/auth.py:23-52` — agent identity baseline (extend strict mode)
- `services/runtime/agent_observability.py` — log new mitigation events
- `services/tests/test_phase4c_policy.py` — pattern for testing policy enforcement

### Patterns to follow
- Backend: `docs/conventions/backend-architecture.md` §2 (FastAPI), §3 (Temporal), §5 (Auth & RBAC)
- Test patterns: `services/tests/test_phase4c_policy.py`
- ADR template: `docs/roadmap/decisions/0006-rbac-matrix.md`

## Files to Create / Modify

### New files
- `docs/security/owasp-agentic-mapping.md` (~300 lines) — mapping doc
- `scripts/check-agentic-controls.mjs` (~80 lines) — CI gate
- `services/tests/security/__init__.py` — test package marker
- `services/tests/security/test_owasp_agentic_controls.py` (~250 lines) — security tests
- `services/runtime/agents/agentic_sentinels.py` (~150 lines) — new mitigations

### Modified files
- `services/runtime/agents/policy_engine.py` — add 5+ new policy rules
- `services/runtime/agents/governance_agent.py` — add pre-execution checks
- `services/runtime/agent_observability.py` — emit new mitigation events
- `.gitlab-ci.yml` — add `agentic-controls` gate
- `services/runtime/agents/__init__.py` — register new sentinels
- `docs/conventions/backend-architecture.md` — add §6 "Agentic Security Controls" referencing mapping doc

### Documentation
- `docs/roadmap/decisions/00XX-owasp-agentic-baseline.md` — ADR for baseline adoption
- `docs/roadmap/decisions/00XX-accepted-risks-agentic.md` (if any) — ADR per accepted risk

## Tests Required

| Type | Location | Count | Coverage |
|---|---|---|---|
| Unit | `services/tests/security/test_owasp_agentic_controls.py` | ≥ 10 | Each new sentinel function |
| Integration | same file | ≥ 5 | Full agent execution with sentinel active |
| Security | same file | ≥ 5 | Adversarial inputs (extends ws-1.4) |
| CI gate | `scripts/check-agentic-controls.mjs` | 1 script | Mapping doc completeness |

### Specific test cases (representative)
- `test_tool_misuse_blocked` — Agent tries to call tool outside its declared capabilities → blocked
- `test_agent_identity_strict` — JWT user ≠ agent owner → execution denied
- `test_memory_poisoning_detection` — Anomalous memory write pattern → flagged + audit event
- `test_excessive_privileges_caught_by_ci` — PR with overly-broad role grants → CI fails
- `test_supply_chain_signature_check` — Tool with invalid signature → rejected
- `test_indirect_prompt_injection_in_document` — Malicious instruction in fetched document → sanitized

## Dependencies

### Internal (other WS)
- None as prerequisite (this is a Phase 1 starting WS)
- **Outputs feed:** ws-1.2 (MAESTRO threat model), ws-1.4 (Prompt Injection tests)

### External
- OWASP Agentic Top 10 v1.0 spec (publicly available)
- Anthropic Claude API (existing dependency, no new)

## Definition of Done

- [ ] All 6 acceptance criteria pass (verified by listed commands/tests)
- [ ] Mapping doc reviewed + signed off by Security & Compliance Lead
- [ ] ≥ 5 new mitigations committed with `[ws-1.1]` prefix
- [ ] CI gate `check-agentic-controls.mjs` integrated into `.gitlab-ci.yml`
- [ ] Test suite green: `pytest services/tests/security/ -v`
- [ ] All existing tests still green: `pytest services/tests/ -m "not real" -n auto`
- [ ] `ruff check services/` green
- [ ] No new secrets/credentials in commits
- [ ] At least 1 ADR added (for baseline adoption)
- [ ] PR/MR opened with linked spec + AC checkboxes
- [ ] Status = REVIEW + verifier identified (Security & Compliance Lead)
- [ ] Master plan row updated

## Status Log

### 2026-05-23T13:25:00+07:00 — Spec authored
- Author: koi
- Status: TODO

## Risks & Mitigations

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| OWASP Agentic Top 10 v1.0 still evolving (recent publication) | M | M | Pin to specific version; document version + date in mapping doc; revisit quarterly |
| Mapping reveals more gaps than P0 budget allows | H | M | Time-box discovery to 2 weeks; classify gaps as P0/P1/P2; only P0 must close in this WS, P1/P2 file as new WS for Phase 2-3 |
| Mitigation breaks existing tests/workflows | M | H | Behind feature flags initially; gradual rollout; pre-prod canary |
| False positives block legitimate agent operations | M | M | Tunable thresholds; staging soak test; monitoring + adjust |
| Reviewer unavailable for sign-off | L | H | Identify backup reviewer at WS start; calendar slot pre-booked at week 4 |

## Notes

### How to spawn agent for this spec

```
Execute spec at docs/plans/casan/phase-1-hardening/ws-1.1-owasp-agentic-mapping.md.

Rules:
- Follow docs/plans/casan/00-conventions.md strictly.
- Read OWASP Agentic Top 10 v1.0 spec first; pin exact version in mapping doc.
- Update Status Log every checkpoint.
- Set BLOCKED if Security & Compliance Lead unavailable for review.
- Branch: casan/ws-1.1-owasp-agentic-mapping
- PR title: [CASAN ws-1.1] OWASP Agentic Top 10 mapping & baseline mitigations
```

### Research starting points
- OWASP Agentic Security Initiative homepage
- Comparison: OWASP LLM Top 10 vs Agentic Top 10 (overlap + new agentic-specific)
- Anthropic safety research papers on agent safety
- LangChain security guidelines (cross-reference)
- Existing CASAN doc §14.2 risk list (9 nhóm rủi ro Agentic)
