# Agent Instance Config + Multi-Agent Visibility + Style Consistency

> Handoff prompt for PM sub-agent DAG execution
> Created: 2026-05-22

---

## TASK

Implement full scope of `docs/plans/template-rules-dsl-plan.html` — Agent Instance Config + Multi-Agent Visibility + Style Consistency.

## PLAN DOCUMENT

`/Users/koi/Documents/workspaces/frt-aix-bo/docs/plans/template-rules-dsl-plan.html`

## UX BACKLOG

`/Users/koi/Documents/workspaces/frt-aix-bo/docs/ux/run-detail-multi-agent-ux-backlog.md`

## WORKING DIR

`/Users/koi/Documents/workspaces/frt-aix-bo`

## CONTEXT

AgentOps platform — user tạo agent instances từ agent types, config rules/logic/inputs, ghép thành workflow, test run, schedule auto-run. Hiện tại rules hardcoded trong source (`rules.json`) — cần xoá hoàn toàn, chuyển vào template definition do user quản lý qua UI. Đồng thời fix RunDetail multi-agent visibility + style consistency.

Bug trigger: `bi_filters` column name mismatch (`"Tên SP"` vs `"TenSP"`) đã hotfix tạm trong `rules.json`. File này sẽ bị xoá khi plan hoàn thành.

---

## EXECUTION STRATEGY — 3 parallel tracks, 3 weeks

### TRACK 1 — BE: Agent Type Config + Runtime Refactor (W1)

- **D1**: Agent Type Config Schema Registry (`services/runtime/agent_types/`) — 8 types with `config_schema` JSON Schema
- **D2**: Executor injects `step.config` into activity kwargs (`services/runtime/executor.py`)
- **D3**: BiTransformer + TaxReconciler refactor — accept config dict, no file reads
- **D4**: Delete `rules.json` + all hardcoded rules references
- **D5**: Seed config into `templates/finance.tax_reconciliation.v2.json`
- **D6**: API endpoints `GET /api/agent-types`, `GET /api/agent-types/{type}/config-schema`
- **Tests**: unit + integration covering config injection, real BI data (48K rows), e2e diff-zero vs current output

### TRACK 2 — FE: Builder Agent Config + RunDetail Multi-Agent (W2–W3)

- **D7**: Builder UI — Agent Config panel (dynamic form from `config_schema`)
- **D8**: Filter Rules UI component (table CRUD, column autocomplete from sample data, preview "N rows excluded")
- **D9**: Test run with user config (change rule → see different output)
- **G1–G4**: RunDetail multi-agent DAG (agent nodes with name + config + status, parallel lanes, per-agent detail panel)
- **P1**: RunDetail parity (title, breadcrumb, header actions, rich timeline, report cards, audit stats, inline approval)

### TRACK 3 — FE: Style Consistency (W1–W2)

- **S1** [P1]: Builder.tsx i18n + remove hex hardcode (dark-mode fix)
- **S2** [P1]: RunDetail/* wire `formatMessage`, remove hardcode VN maps
- **S3–S7** [P2]: PageHeader component, double-padding fix, Button canonical, ErrorState/EmptyState routing, Card canonical
- **S8–S9** [P3]: Dark-mode brand remap, dead code cleanup, lint hardening (`check-fe-tokens.mjs` extend)

---

## CONSTRAINTS

- FE conventions: `docs/conventions/frontend-architecture.md` (no raw Tailwind palette, no `window.location.href`, no raw fetch, semantic tokens only)
- No fallback to `rules.json` — cut clean, raise error if config missing
- Existing tests must pass (446 tests currently green)
- Template DSL schema (`templates/_schema/workflow-dsl.v1.json`) must remain backward-compatible for existing templates
- Agent types are platform code; agent instances are user config — never hardcode business rules in source

---

## DEPENDENCIES BETWEEN TRACKS

- Track 2 D7/D8 depends on Track 1 D1/D6 (needs API + schema to render forms)
- Track 2 G1–G4 can start immediately (data shape from existing `/runs/:id/agent-work` endpoint)
- Track 3 S1–S2 should land BEFORE Track 2 new components (so new code follows correct patterns)

---

## SUGGESTED DAG

```
Stage A (parallel):
  - Track 1 BE (D1–D6)
  - Track 3 S1–S2 (P1 style fixes)

Stage B (depends on A):
  - Track 2 D7–D9 (Builder Config)
  - Track 2 G1–G4 + P1 (RunDetail)

Stage C (depends on B):
  - Track 3 S3–S9 (P2/P3 style)
  - D9 test-run integration
  - Final verification
```

---

## EXIT CRITERIA

1. `rules.json` deleted; grep confirms zero file-based rule loading in `services/`
2. BiTransformer on real BI data (`bi_faf001_17052026.csv`, 48K rows) produces same output with config from template as before
3. User can edit filter rules in Builder UI → test run → see row count change
4. RunDetail shows agent DAG with names, parallel phases, per-agent detail panel
5. 0 hardcoded VN strings outside i18n JSON in `pages-next/`
6. 0 hex color literals in `pages-next/` + `components/`
7. All existing tests pass + new tests for config injection
8. Senior review pass with 0 P0–P1 findings
