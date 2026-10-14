# AgentOps Remaining Work — Execution Prompt

> Auto-generated from: docs/plans/phase3-db-migration-plan.html + backlog audit 2026-05-22
> Stages: 4 | Total deliverables: 16

## TASK

Complete all remaining work: Phase 3 Stage 3 (Schedule + Retry + AI), remove SQLite/file-based reads, Builder cleanup, UX polish.

## WORKING DIR

`/Users/koi/Documents/workspaces/frt-aix-bo`

## CONTEXT

AgentOps platform. PostgreSQL on k8s (kind). Agents + workflows now in DB. Builder has Agent Catalog + dynamic config. Remaining: schedule/retry UI, AI chat, cleanup legacy code (SQLite in session_vault, file-based workflow reads in start_run, raw apiCall in Builder).

## CONSTRAINTS

- PostgreSQL only — no SQLite in production code (`.kiro/steering/infrastructure.md`)
- FE conventions: `docs/conventions/frontend-architecture.md`
- Vision: `docs/vision/agentops-product-vision.md`
- All tests must pass (477 BE + 128 FE current baseline)
- Temporal for scheduling (already running in k8s)

## EXECUTION — 4-STAGE CHAIN

> ⚠️ Orchestrator prompt. Chạy từng stage tuần tự via sub-agent.

---

### Stage 1: Remove legacy code (SQLite + file reads + dead deps)

**Sub-agents**: 1

- Agent 1 (BE + FE cleanup):
  - D1: Remove SQLite from `session_vault.py` — use PostgreSQL only (add sessions table to main DB if needed, or use existing `sessions` table)
  - D2: Remove file-based fallback in `app.py` get_workflow (line 339) — DB only
  - D3: Remove file-based template read in `start_run` endpoint (line 502) — read workflow from DB
  - D4: Remove `react-hook-form` from `services/ui/package.json` (dead dependency)
  - D5: Migrate Builder's 9 remaining `apiCall` usages to `lib/api.js` methods

**Key files to read**:
- `services/runtime/session_vault.py`
- `services/api/app.py` (lines 335-345, 498-510)
- `services/ui/src/pages-next/Builder.tsx` (grep `apiCall`)
- `services/ui/package.json`

**Exit gate**:
- [ ] `grep -rn "sqlite" services/ --include="*.py" | grep -v test_ | grep -v __pycache__` returns 0 results
- [ ] `grep -rn "TEMPLATE_DIR.*glob" services/ --include="*.py" | grep -v test_ | grep -v seed` returns 0 results
- [ ] `grep "react-hook-form" services/ui/package.json` returns nothing
- [ ] `grep -c "apiCall" services/ui/src/pages-next/Builder.tsx` returns 0
- [ ] All tests pass (477 BE + 128 FE)

**Handoff**: `docs/_handoff/remaining-stage-1-done.md`

---

### Stage 2: Schedule + Retry config (BE + FE)

**Reads**: `docs/_handoff/remaining-stage-1-done.md`
**Assumes done**: All legacy code removed, DB-only

**Sub-agents**: 2 parallel

- Agent 1 (BE): Schedule + Retry API
  - D6: `POST /workflows/:id/schedule` — create Temporal schedule from cron expression + default_inputs
  - D7: `PUT /workflows/:id/schedule` — update schedule (enable/disable, change cron)
  - D8: `DELETE /workflows/:id/schedule` — delete Temporal schedule
  - D9: Agent retry_policy field → inject into Temporal activity options in executor.py

- Agent 2 (FE): Schedule + Retry UI
  - D10: Workflow detail: Schedule section (cron input, timezone select, enable toggle, next 5 run times preview)
  - D11: Agent edit dialog: Retry policy section (max_attempts, backoff, initial_interval, max_interval)
  - D12: Add `api.createSchedule`, `api.updateSchedule`, `api.deleteSchedule` to lib/api.js

**Key files to read**:
- `services/runtime/executor.py` (activity options)
- `services/api/app.py` (Temporal client usage)
- `services/ui/src/pages-next/AgentCatalog.tsx`
- `services/ui/src/pages-next/Templates.tsx`
- `infra/helm/bootstrap/values/temporal.values.yaml`

**Exit gate**:
- [ ] `POST /workflows/{id}/schedule` with cron → returns schedule_id
- [ ] Agent with retry_policy → Temporal activity uses those retry options
- [ ] UI: workflow card shows schedule status (active/paused/none)
- [ ] UI: agent edit shows retry config fields
- [ ] All tests pass

**Handoff**: `docs/_handoff/remaining-stage-2-done.md`

---

### Stage 3: AI Assist (Claude chat sidebar)

**Reads**: `docs/_handoff/remaining-stage-2-done.md`
**Assumes done**: Schedule + Retry working

**Sub-agents**: 1

- Agent 1 (FE + BE):
  - D13: BE endpoint `POST /ai/chat` — accepts message + context (current page, selected agent/workflow) → calls Claude API → returns response
  - D14: FE: Chat sidebar component (slide-in from right, persistent across pages)
  - D15: Context-aware: sends current page path + selected entity to AI
  - D16: AI can suggest: filter rules, workflow connections, config values, debug run errors

**Key files to read**:
- `services/api/app.py` (existing Claude/LLM integration if any)
- `services/ui/src/components/AppShell.tsx` (where to mount sidebar)
- `docs/vision/agentops-product-vision.md` §5

**Exit gate**:
- [ ] Chat sidebar opens/closes via button in AppShell
- [ ] User types message → gets Claude response
- [ ] Context includes current page + selected entity
- [ ] All tests pass

**Handoff**: `docs/_handoff/remaining-stage-3-done.md`

---

### Stage 4: UX Polish + Senior Review

**Reads**: `docs/_handoff/remaining-stage-3-done.md`
**Assumes done**: All features complete

**Sub-agents**: 1

- Agent 1 (FE):
  - D17: Builder Inspector: ensure config loads correctly when clicking nodes (verify transform_bi shows filters)
  - D18: Audit page P2 fixes: date range filter, pagination "Tải thêm 50"
  - D19: Auto-seed on deploy: add seed step to Helm chart (initContainer or Job)

**Exit gate**:
- [ ] Builder: click "Transform BI file" node → inspector shows filters + group_columns
- [ ] Audit page: date range filter works
- [ ] All tests pass
- [ ] Senior review: 0 P0-P1 findings

**Handoff**: `docs/_handoff/remaining-stage-4-done.md`

---

## ORCHESTRATOR INSTRUCTIONS

1. Chạy Stage 1 bằng `subagent` tool (blocking mode, role: kiro_default)
2. Verify exit gate (chạy test/grep/build)
3. PASS → ghi handoff file → proceed Stage 2
4. FAIL → fix trong context, re-verify, KHÔNG skip
5. Lặp cho đến hết stages
6. Stage 4: include senior review (per workflow §5)
7. Final verify: all exit criteria

## ERROR RECOVERY

- Sub-agent fail / partial output → đọc output, identify missing items, re-run stage với scope thu hẹp
- Context approaching limit → ghi progress vào handoff file, báo user resume point
- Test fail sau stage → fix trong stage đó trước khi proceed

## FINAL EXIT CRITERIA

1. 0 SQLite references in production code (services/ excluding test files)
2. 0 file-based workflow reads at runtime
3. User can schedule workflow via UI → Temporal schedule created
4. Agent retry_policy wired to Temporal activity options
5. AI chat sidebar functional (Claude responds with context)
6. Builder inspector shows full config when clicking any node
7. All tests pass
8. Senior review 0 P0-P1
