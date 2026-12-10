# kb-chat-intent-access Rev 2 — Execution Prompt
> Plan: docs/specs/kb-chat-intent-access.html (Rev 2 approved 2026-12-10) · Stages: 3 · Deliverables: T-9..T-17

## TASK
One access rule for "see / run / use a tool": workflow list+detail filtered by assignment (R-7), explicit roster membership grants run (R-9), tool access as data `mcp_servers.allowed_roles` + tenant-scoped tool labels (R-11, R-12). Data steps R-8, R-10, R-13 after deploy.

## WORKING DIR
`tmp/wt-3031`, branch `fix/3031-access-by-role` (from origin/ci). One MR: Closes #3031 #3032 #3033.

## CONTEXT
- Code facts (file:line) were mapped 2026-12-10; spec §Context B07–B09 and §Design Rev 2 hold them.
- `membership.py` is 499 LOC (budget 500) → new logic goes in `workers/membership_access.py`. `routes_workflows.py` is 443 (ratchet, budget 400) → may not grow.
- PG tests cannot run on the dev box (no local PG, G13) and `scripts/test-eks.sh` is blocked (no ecr:GetAuthorizationToken). Stage agents run DB-free tests with `--noconftest`; the orchestrator runs PG tests in an ad-hoc EKS pod (Stage 3).

## OWNER DECISIONS
- OQ-2: open the leave workflow to `tenant.member` via explicit roster (R-9 + R-10), NOT by widening `runs.trigger` (AD-6).
- OQ-4: `allowed_roles = [hr.operator, hr.lead, hr.approver, hr.auditor]` on the 13 HR servers (spec OQ-4), both tenants; others NULL.
- Commit/push/MR/merge allowed when green; data via API with factory.admin(.fpt).

## CONSTRAINTS
G0, G4 (read module + callers + one example; no second path), G5 (size budgets, no raw env), P2.3, P3.2 (idempotent migrations). No commit inside a stage. No FE changes (OQ-5). Other workflow read doors out of scope (OQ-6).

## STAGES (DAG)
### Stage 1 (parallel)
| Agent | T | Files to write | Canonical path |
|---|---|---|---|
| A | T-9, T-10 | NEW `services/runtime/workers/membership_access.py`; `services/api/routes_workflows.py`; NEW `services/tests/test_workflow_visibility_rev2.py` | `membership.assignment_predicate`/`assignment_params`; owner rule of `intent/context.py::_WORKFLOW_SQL_TEMPLATE` |
| C | T-12, T-13 | `services/runtime/tools/mcp_schema_ddl.py`; `services/api/routes_mcp_servers.py`; NEW `services/runtime/tools/mcp_access.py`; `services/runtime/ai/mcp_tool_choice.py`; NEW `services/tests/test_mcp_allowed_roles.py` | `auth.VALID_ROLES` like `membership_store.validate_member`; `tenant_mcp_tools` |
- Exit gate: `ruff check` on changed files; `pytest --noconftest` on the new pure tests green; `scripts/lint-guardrails.sh` size check; handoff `docs/_handoff/kb-chat-intent-access-rev2-stage-1-done.md`.

### Stage 2 — Reads stage-1 handoff
| Agent | T | Files |
|---|---|---|
| B | T-11, T-14 | `services/runtime/workers/membership.py`; `services/api/routes_runs.py`; `services/api/routes_v2_workflows.py`; `services/api/routes_kb_chat_intent.py`; `services/api/routes_chat_gateway.py`; `services/runtime/intent/dispatch.py`; `services/runtime/intent/context.py`; tests |
- Exit gate: same as Stage 1 + existing pure tests of touched modules green; handoff `…-stage-2-done.md`.

### Stage 3 — orchestrator
PG tests in an EKS pod (new + touched suites; failing list vs origin/ci baseline) → senior review (strongest model) → scan → commit → push → MR → merge → auto-deploy → data (R-8, R-10, R-13) → E2E (spec §Verification E2E Rev 2) → spec §Tasks + issues.

## FINAL EXIT
R-7..R-13 ✅ · PG tests: no new red vs baseline · E2E table matches · review 0 P0–P1 · scan clean.
