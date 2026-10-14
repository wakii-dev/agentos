# AI-Native Workflow Creation — Execution Prompt

> Auto-generated from plan: `docs/requirements/prd-ai-native-workflow-creation.html`
> Sections: `docs/requirements/prd-sections/section-*.md`
> Stages: 6 | Total deliverables: 14 (G1-G10 + E2E tests + comprehensive tests + CASAN update)

## TASK

Implement the AI-Native Workflow Creation feature end-to-end: document parser, AI analyzer, team composer, orchestration designer, directive interface, agent profile panel, trial run, activate flow, E2E/comprehensive tests, and CASAN scorecard update.

## WORKING DIR

`<repo-root>` (resolved at runtime)

## CONTEXT (≤ 5 lines)

- Platform is Python (FastAPI) backend + React (Vite) frontend. Existing: `services/runtime/`, `services/api/`, `services/ui/`
- LLM integration via `services/runtime/ai/llm_service.py` (Claude, tool_use mode required per addendum B5)
- Workflow DSL v2 in `services/runtime/dsl.py`, validation in `services/runtime/builder_dsl.py`
- Agent Type registry in `services/runtime/agent_types/__init__.py`
- Session = Temporal workflow per addendum B2. Security: 4-layer prompt injection defense per B3.

## CONSTRAINTS

- All LLM calls MUST use `tool_use` mode with JSON schema (never free-form JSON parsing)
- Prompt injection defense: 4-layer (sanitize → delimit → instruct → validate) per `section-addendum-blocking-items.md`
- Uploaded files → MinIO tenant-scoped buckets, redacted before LLM submission
- Session state = Temporal workflow (not in-memory)
- Per-tenant rate limiting: 20 sessions/hr, 100 directives/session, 500K tokens/day
- Existing tests MUST stay green: `pytest services/` + `npm run check:fe`
- Branch: `feature/ai-native-workflow-creation`; conventional commits `feat(ai-team):`, `test(ai-team):`
- API routes registered in `services/api/app.py`

## EXECUTION — 6-STAGE CHAIN

> ⚠️ Đây là orchestrator prompt. Không implement trực tiếp.
> Chạy từng stage tuần tự. Mỗi stage = 1 sub-agent DAG blocking.

---

### Stage 1: Foundation — Parser + Analyzer + Locale (G1, G2, G9)

**Sub-agents**: 2 parallel

- Agent 1 (backend): G1 + G9
  - Create `services/runtime/onboarding/doc_parser.py` — parse .docx (python-docx) + .pdf (PyPDF2) → structured text + tables
  - Create `services/runtime/agent_types/locale.py` — i18n display names (EN + VI) for all registered types
  - Add deps to `pyproject.toml`: `python-docx>=1.1.0`, `PyPDF2>=3.0.0`
  - Unit tests: `services/tests/test_doc_parser.py`, `services/tests/test_agent_types_locale.py`

- Agent 2 (backend): G2
  - Create `services/runtime/ai/job_analyzer.py` — LLM analysis using tool_use mode, 4-layer injection defense
  - Tool schema: `submit_analysis` per `section-prompt-engineering.md`
  - Create `services/runtime/ai/injection_defense.py` — sanitize + delimit + validate layers
  - Unit tests: `services/tests/test_job_analyzer.py`, `services/tests/test_injection_defense.py`
  - Integration test with real file: `docs/requirements/af/long-chau/F-TranBTH-AI_Ready_DoiSoatViDienTu.docx`

**Key files to read**:
- `docs/requirements/prd-sections/section-prompt-engineering.md` (§1 AI Job Analyzer)
- `docs/requirements/prd-sections/section-addendum-blocking-items.md` (B1, B3, B5)
- `services/runtime/ai/llm_service.py` (existing LLM service pattern)
- `services/runtime/ai/redactor.py` (existing redaction)
- `services/runtime/agent_types/__init__.py` (registry to add locale)

**Exit gate**:
- [ ] `pytest services/tests/test_doc_parser.py -v` — all pass
- [ ] `pytest services/tests/test_job_analyzer.py -v` — all pass
- [ ] `pytest services/tests/test_injection_defense.py -v` — all pass
- [ ] `pytest services/tests/test_agent_types_locale.py -v` — all pass
- [ ] `pytest services/` — all existing tests still pass
- [ ] Spike validation: analyzer returns confidence ≥ 0.8 on at least 4/5 Long Châu files

**Handoff**: `docs/_handoff/ai-team-stage-1-done.md`

---

### Stage 2: Team Formation — Composer + Orchestration + New Type (G3, G4, G10)

**Reads**: `docs/_handoff/ai-team-stage-1-done.md`
**Assumes done**: doc_parser, job_analyzer, injection_defense, locale

**Sub-agents**: 2 parallel

- Agent 1 (backend): G3 + G10
  - Create `services/runtime/ai/team_composer.py` — tool_use `submit_team_proposal`, injects agent registry as context
  - Handle new type suggestion: propose type + config_schema draft
  - Unit tests: `services/tests/test_team_composer.py`

- Agent 2 (backend): G4
  - Create `services/runtime/ai/orchestration_designer.py` — generates DSL v2 graph, validates via `builder_dsl.validate_dsl()`
  - Ensures no cycles, correct parallel groups, valid edges
  - Unit tests: `services/tests/test_orchestration_designer.py`

**Key files to read**:
- `docs/requirements/prd-sections/section-prompt-engineering.md` (§2 Team Composer)
- `services/runtime/agent_types/__init__.py` (list_types for context injection)
- `services/runtime/builder_dsl.py` (validate_dsl, STEP_KINDS)
- `services/runtime/dsl.py` (WorkflowStep model)
- `services/runtime/onboarding/workflow_draft_generator.py` (existing pattern)

**Exit gate**:
- [ ] `pytest services/tests/test_team_composer.py -v` — all pass
- [ ] `pytest services/tests/test_orchestration_designer.py -v` — all pass
- [ ] Generated graph passes `validate_dsl()` for 3+ test cases
- [ ] `pytest services/` — all pass

**Handoff**: `docs/_handoff/ai-team-stage-2-done.md`

---

### Stage 3: API + Directive Engine (G5 backend, API routes)

**Reads**: `docs/_handoff/ai-team-stage-2-done.md`
**Assumes done**: doc_parser, job_analyzer, team_composer, orchestration_designer

**Sub-agents**: 2 parallel

- Agent 1 (backend): G5 directive parser
  - Create `services/runtime/ai/directive_parser.py` — tool_use `submit_changes`, handles 6 operation types
  - Supports: reorder, add_agent, remove_agent, update_config, add_branch, update_schedule
  - Undo stack (in-memory per session, backed by Temporal workflow history)
  - Unit tests: `services/tests/test_directive_parser.py`

- Agent 2 (API): routes_teams
  - Create `services/api/routes_teams.py` — all 7 endpoints per `section-api-contract.md`
  - Register in `services/api/app.py`
  - SSE streaming endpoint: `GET /api/v1/teams/{session_id}/stream`
  - Rate limiting integration with existing `services/api/middleware/rate_limiter.py`
  - Integration tests: `services/tests/test_routes_teams.py`

**Key files to read**:
- `docs/requirements/prd-sections/section-api-contract.md` (full endpoint specs)
- `docs/requirements/prd-sections/section-prompt-engineering.md` (§3 Directive Parser)
- `services/api/routes_builder_v3.py` (existing pattern for AI routes)
- `services/api/sse_bus.py` (existing SSE infrastructure)
- `services/api/middleware/rate_limiter.py` (extend for per-tenant limits)

**Exit gate**:
- [ ] `pytest services/tests/test_directive_parser.py -v` — all pass
- [ ] `pytest services/tests/test_routes_teams.py -v` — all pass (7 endpoints)
- [ ] `pytest services/` — all pass
- [ ] Manual curl test: upload file → get analysis → propose → directive → approve → undo

**Handoff**: `docs/_handoff/ai-team-stage-3-done.md`

---

### Stage 4: UI — Directive Interface + Agent Profile (G5 frontend, G6)

**Reads**: `docs/_handoff/ai-team-stage-3-done.md`
**Assumes done**: all backend (G1-G5), API routes

**Sub-agents**: 1

- Agent 1 (frontend):
  - Create `services/ui/src/pages-next/TeamCreation.tsx` — main 6-phase flow (recruit → propose → orchestrate → train → trial → activate)
  - Create `services/ui/src/components/builder/DirectivePanel.tsx` — prompt input + suggestion chips + preview + approve/undo
  - Create `services/ui/src/components/builder/AgentProfilePanel.tsx` — click agent → view/edit mission, rules, KPI via directives
  - SSE integration for streaming progress
  - Route registration in `App.tsx`
  - Component tests: `services/ui/src/__tests__/TeamCreation.test.tsx`

**Key files to read**:
- `docs/requirements/prd-ai-native-workflow-creation.html` (§2 Use Case phases, §3 Interaction Model)
- `docs/conventions/frontend-architecture.md` (stack, tokens, rules)
- `docs/conventions/ux-design-system.md` (8 states, accessibility)
- `services/ui/src/pages-next/Builder.v3.tsx` (existing canvas pattern)
- `services/ui/src/pages-next/onboarding/OnboardingWizard.tsx` (existing wizard pattern)
- `services/ui/src/hooks/useBuilderGraph.ts` (graph state management)

**Exit gate**:
- [ ] `cd services/ui && npm run check:fe` — pass
- [ ] `cd services/ui && npx vitest run` — all pass
- [ ] New page accessible at `/teams/new` route
- [ ] DirectivePanel renders with suggestion chips
- [ ] AgentProfilePanel shows on node click

**Handoff**: `docs/_handoff/ai-team-stage-4-done.md`

---

### Stage 5: Trial + Activate + Tests (G7, G8, E2E, Comprehensive)

**Reads**: `docs/_handoff/ai-team-stage-4-done.md`
**Assumes done**: full feature (G1-G6, UI, API)

**Sub-agents**: 2 parallel

- Agent 1 (backend): G7 + G8
  - Create `services/runtime/ai/sample_data_generator.py` — AI generates realistic test data from requirement context
  - Extend activate flow: schedule parsing (NL → cron), department RBAC scope, Temporal schedule creation
  - Create audit_events table migration: `services/runtime/migrations/ai_team_audit.py`
  - Unit tests: `services/tests/test_sample_data_generator.py`, `services/tests/test_activate_flow.py`

- Agent 2 (testing): E2E + Comprehensive
  - Create `services/ui/e2e/flows/team-creation.spec.ts` — full UI flow: upload → analysis → propose → directive → trial → activate
  - Create `services/ui/e2e/comprehensive/ai-native-workflow.spec.ts` — comprehensive test covering:
    - Happy path (finance requirement)
    - Non-finance domain (HR requirement)
    - Directive operations (all 6 types)
    - Error cases (invalid file, LLM timeout, injection attempt)
    - Undo/redo flow
    - Rate limiting behavior
  - Create `services/tests/test_ai_team_e2e.py` — backend integration E2E (API-level, no UI)

**Key files to read**:
- `docs/requirements/prd-sections/section-acceptance-criteria.md` (G7, G8 criteria)
- `docs/plans/comprehensive-ui-e2e-test-plan.md` (existing E2E patterns)
- `services/ui/e2e/flows/` (existing flow test patterns)
- `services/ui/e2e/comprehensive/` (existing comprehensive patterns)
- `services/ui/playwright.config.ts` (test config)

**Exit gate**:
- [ ] `pytest services/tests/test_sample_data_generator.py -v` — all pass
- [ ] `pytest services/tests/test_activate_flow.py -v` — all pass
- [ ] `pytest services/tests/test_ai_team_e2e.py -v` — all pass
- [ ] `cd services/ui && npx playwright test e2e/flows/team-creation.spec.ts` — all pass
- [ ] `cd services/ui && npx playwright test e2e/comprehensive/ai-native-workflow.spec.ts` — all pass
- [ ] `pytest services/` — all pass (full suite)

**Handoff**: `docs/_handoff/ai-team-stage-5-done.md`

---

### Stage 6: CASAN Update + Senior Review

**Reads**: `docs/_handoff/ai-team-stage-5-done.md`
**Assumes done**: all implementation + all tests passing

**Sub-agents**: 1

- Agent 1 (docs + review):
  - Update `docs/architecture/agentops-casan-readiness-scorecard.html`:
    - Add evidence for Cấp 5 strengthening: AI-Native Workflow Creation feature
    - Document new capabilities: directive-first interaction, AI workforce composition, domain-agnostic onboarding
    - Update score evidence table with new deliverables
  - Update `docs/vision/agentops-product-vision.md` §8 (UI Flows): add "Team Creation" flow
  - Update `docs/vision/agentops-product-vision.md` §11 (Roadmap): mark relevant phases as done
  - Senior review checklist:
    - All 10 gaps (G1-G10) acceptance criteria met
    - No P0-P1 security findings (injection defense verified)
    - API contract matches implementation
    - E2E tests cover all 6 phases of the flow
    - CASAN scorecard reflects new evidence

**Key files to read**:
- `docs/architecture/agentops-casan-readiness-scorecard.html`
- `docs/vision/agentops-product-vision.md`
- `docs/_handoff/ai-team-stage-5-done.md` (what was built)
- `docs/_handoff/casan-phase-4-done.md` (current CASAN state)
- `docs/requirements/prd-sections/section-acceptance-criteria.md` (verify all met)

**Exit gate**:
- [ ] CASAN scorecard updated with ≥ 3 new evidence items
- [ ] Vision doc §8 + §11 updated
- [ ] `pytest services/` — all pass (regression)
- [ ] `cd services/ui && npx playwright test` — all pass (regression)
- [ ] Senior review: 0 P0-P1 findings

**Handoff**: `docs/_handoff/ai-team-stage-6-done.md`

---

## ORCHESTRATOR INSTRUCTIONS

1. Chạy Stage 1 bằng `subagent` tool (blocking mode, role: kiro_default)
2. Sau khi sub-agents return → verify exit gate (chạy test/grep/build trực tiếp)
3. Nếu exit gate PASS → ghi handoff file → proceed Stage 2
4. Nếu exit gate FAIL → fix ngay trong context hiện tại, re-verify, KHÔNG skip
5. Lặp cho đến hết stages
6. Stage cuối: include senior review trong sub-agent prompt
7. Final verify: check ALL exit criteria từ acceptance criteria doc

## ERROR RECOVERY

- Sub-agent fail / partial output → đọc output, identify missing items, re-run stage với scope thu hẹp
- Context approaching limit → ghi progress vào handoff file, báo user resume point
- Test fail sau stage → fix trong stage đó trước khi proceed
- LLM integration tests may need mock mode (`LLM_MOCK=1`) for CI — ensure both mock + real modes work

## FINAL EXIT CRITERIA

Per `docs/requirements/prd-sections/section-acceptance-criteria.md`:
- [ ] G1: .docx + .pdf parsed in < 5s, Vietnamese preserved
- [ ] G2: Correct analysis for finance + non-finance, confidence ≥ 0.8 on 4/5 real files
- [ ] G3: ≥ 80% archetype match, new type suggestion works
- [ ] G4: Valid DSL v2 graph, no cycles, passes validate_dsl()
- [ ] G5: 6 directive types work, < 2s response, undo works
- [ ] G6: Profile shows on click, directive editing validates against schema
- [ ] G7: AI-generated sample data, per-agent trial results shown
- [ ] G8: NL schedule → cron, department RBAC, Temporal schedule created
- [ ] G9: All types have EN + VI display names
- [ ] G10: Gap detection → type proposal → review queue
- [ ] E2E: Full UI flow passes (upload → activate)
- [ ] Comprehensive: 6+ scenarios including error cases
- [ ] CASAN: Scorecard updated with new evidence
- [ ] Security: Prompt injection defense verified (test with adversarial input)
- [ ] All existing tests still pass (zero regression)
