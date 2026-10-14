# Agent Instance Config — Stage B/C Execution Prompt

> Auto-generated from plan: docs/plans/template-rules-dsl-plan.html
> Stages: 2 | Total deliverables: 10

## TASK

Complete remaining deliverables from agent-instance-config plan: Builder dynamic config panel (D7-D9), RunDetail i18n fix (G1-G4 partial), Style P2/P3 (S3-S9).

## WORKING DIR

`/Users/koi/Documents/workspaces/frt-aix-bo`

## CONTEXT

AgentOps platform. Stage A done: BE agent_types registry (9 types) with config_schema JSON Schema, API endpoints `/agent-types` and `/agent-types/{type}/config-schema`, RunDetail components wired with useAgentWork SSE hook. Builder.tsx has hardcoded per-step-type forms (TransformForm, RulesForm, etc.) that need replacing with dynamic JSON Schema form. AgentNode.tsx has `STATUS_LABEL_VI` hardcoded map that should use intl.

## ASSUMES DONE (do not re-implement)

- D1-D6: agent_types registry, executor config injection, BiTransformer refactor, rules.json deleted, API endpoints
- S1-S2: Builder.tsx i18n wired (66 keys), hex hardcodes removed, RunDetail components use intl (except AgentNode STATUS_LABEL_VI)
- RunDetail components exist: AgentWorkDAG, AgentNode, AgentDetailPanel, PhaseHeader, TrustSignalsBanner, RerunAgentModal, RunHeaderCard
- useAgentWork hook with SSE + polling fallback
- FE: 117 tests pass | BE: 487 tests pass

## CONSTRAINTS

- FE conventions: `docs/conventions/frontend-architecture.md`
- No raw Tailwind palette, no hex literals, semantic tokens only
- No raw `fetch()` in components — use `lib/api.js` + TanStack Query
- All strings via `react-intl` `formatMessage` — no hardcoded VN outside i18n JSON
- Existing 117 FE + 487 BE tests must continue passing

## EXECUTION — 2-STAGE CHAIN

> Orchestrator prompt. Chạy từng stage tuần tự via sub-agent.

---

### Stage 1: Builder Agent Config + RunDetail i18n fix

**Sub-agents**: 2 parallel

- Agent 1 (FE — Builder Config): D7-D9
  - Replace hardcoded `FORM_MAP` (TransformForm, RulesForm, ReconcileForm, ReportForm, ApprovalForm, ActionForm) with a single `AgentConfigPanel` that renders dynamic form from JSON Schema fetched via `GET /agent-types/{type}/config-schema`
  - Add `api.getAgentTypes()` and `api.getAgentTypeConfigSchema(type)` to `lib/api.js`
  - Use `useQuery` to fetch schema, render fields from `config_schema.properties` (string→Input, number→Input[type=number], boolean→Checkbox, array→dynamic list, enum→Select)
  - Filter Rules UI: for `type=array` where items match filter_rule schema, render CRUD table with column/match/values/action
  - Wire "Test run" button to pass user config to dry-run endpoint
  - Add tests for AgentConfigPanel rendering

- Agent 2 (FE — RunDetail i18n): G1-G4 partial fix
  - Replace `STATUS_LABEL_VI` hardcoded map in `AgentNode.tsx` with `useIntl().formatMessage({ id: 'agent.status.{status}' })`
  - Note: AgentNode is a xyflow custom node — cannot use hooks directly. Pass intl-resolved label via `data` prop from parent (AgentWorkDAG.tsx)
  - Verify PhaseHeader, TrustSignalsBanner, RerunAgentModal already use intl (they do per code review)
  - Add missing i18n keys if any

**Key files to read**:
- `services/ui/src/pages-next/Builder.tsx` (lines 170-310: FORM_MAP + InspectorPanel)
- `services/ui/src/components/RunDetail/AgentNode.tsx` (STATUS_LABEL_VI)
- `services/ui/src/components/RunDetail/AgentWorkDAG.tsx` (passes data to AgentNode)
- `services/ui/src/lib/api.js`
- `services/ui/src/i18n/vi.json`, `services/ui/src/i18n/en.json`
- `services/runtime/agent_types/__init__.py` (config_schema shapes)

**Exit gate**:
- [ ] Builder: select a step node → inspector shows dynamic form fields matching config_schema for that step's agent type
- [ ] Builder: filter rules render as CRUD table for transform type
- [ ] Builder: "Test run" passes user-edited config to dry-run endpoint
- [ ] AgentNode.tsx: 0 hardcoded VN strings, uses intl-resolved labels
- [ ] `grep -r "STATUS_LABEL_VI" services/ui/src/` returns 0 results
- [ ] All 117+ FE tests pass

**Handoff**: `docs/_handoff/stage-1-done.md`

---

### Stage 2: Style P2/P3 (S3-S9)

**Reads**: `docs/_handoff/stage-1-done.md`
**Assumes done**: Stage 1 complete, Builder has dynamic config panel, AgentNode uses intl

**Sub-agents**: 1 agent

- Agent 1 (FE — Style consistency): S3-S9
  - **S3**: Create `components/composite/PageHeader.tsx` (`title`, `subtitle?`, `action?` props). Replace all page h1 patterns (11 pages) with `<PageHeader>`. Canonical: `text-2xl font-semibold text-ink`.
  - **S4**: Remove double-padding in admin pages (Users, Runners, Policies, Departments) — delete inner `p-4` since AppShell already provides `px-4 md:px-8 py-6`.
  - **S5**: Replace 8 inline `style={{background:'var(--brand)'}}` buttons with `<Button>` component. Remove custom hover/radius.
  - **S6**: Wire `ErrorState` + `EmptyState` composites into pages that have inline error/empty UI (Runs, Templates, Dashboard, admin pages).
  - **S7**: Standardize on shadcn `Card` — replace raw `bg-paper` divs in Runs.tsx, Templates.tsx with `<Card>`.
  - **S8**: Remove dead/orphan components: `AgentWorkGraph`, `HandoffFeed`, `ContributionTimeline`, `AuditDrilldown`, `EventContextRow`. Add `--brand` dark-mode remap to styles.css.
  - **S9**: Extend `scripts/check-fe-tokens.mjs` to catch: (a) hex literals in pages-next/components, (b) `style={{` with raw color values, (c) Vietnamese diacritics in string literals outside i18n JSON.

**Key files to read**:
- `services/ui/src/components/composite/ErrorState.tsx`
- `services/ui/src/components/composite/EmptyState.tsx`
- `services/ui/src/pages-next/*.tsx` (all 11 pages)
- `services/ui/src/components/AppShell.tsx` (padding context)
- `services/ui/src/styles.css` (CSS custom properties)
- `scripts/check-fe-tokens.mjs`

**Exit gate**:
- [ ] `grep -rn "text-2xl\|text-3xl" services/ui/src/pages-next/` shows only PageHeader import usage
- [ ] 0 inline `style={{background:'var(--brand)'}}` in pages-next/
- [ ] `grep -rn "AgentWorkGraph\|HandoffFeed\|ContributionTimeline\|AuditDrilldown\|EventContextRow" services/ui/src/` returns 0 (dead code removed)
- [ ] `node scripts/check-fe-tokens.mjs` passes (extended rules)
- [ ] 0 hex color literals in pages-next/ + components/
- [ ] All FE tests pass

**Handoff**: `docs/_handoff/stage-2-done.md`

---

## ORCHESTRATOR INSTRUCTIONS

1. Chạy Stage 1 bằng `subagent` tool (blocking mode, role: kiro_default)
2. Verify exit gate (run tests, grep checks)
3. PASS → ghi handoff file → proceed Stage 2
4. FAIL → fix trong context, re-verify, KHÔNG skip
5. Stage 2 xong → run senior review (per workflow §5)
6. Final verify: all exit criteria from plan document

## FINAL EXIT CRITERIA (from plan)

1. ~~`rules.json` deleted~~ ✅ (Stage A)
2. ~~BiTransformer same output~~ ✅ (Stage A)
3. User can edit filter rules in Builder UI → test run → see row count change
4. RunDetail shows agent DAG with names, parallel phases, per-agent detail panel
5. 0 hardcoded VN strings outside i18n JSON in `pages-next/`
6. 0 hex color literals in `pages-next/` + `components/`
7. All existing tests pass + new tests for config injection
8. Senior review pass with 0 P0–P1 findings
