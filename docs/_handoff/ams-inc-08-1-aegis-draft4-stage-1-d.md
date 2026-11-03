# ams-inc-08-1-aegis draft 4 — stage 1, agent D: generic "Kết quả" card (T-15, OQ-11)

## Location (G4.1)
Harness: **Context** (definition declares `result_steps`) + **Validation** (install/lint check;
tables = the steps' own persisted outputs). Template: `run_summary.compute_numbers` /
`row_details` (frame readers), `pack_checks.check_degrade_declaration` (definition check),
`RunSummaryCard` + `preview/SheetsPreview.tsx` (FE card + table styling).

## Files
- NEW `services/runtime/run_result_tables.py` — `declared_result_steps`, pure `result_tables(steps, definition, *, max_rows=200, read_spilled=…)`, `load_results(run_id, *, run, store)`.
- `services/runtime/workforce_seed/pack_checks.py` — `check_result_steps(definition)`.
- `services/runtime/workforce_seed/loader.py` — `_validate_workflow` calls it (install + `scripts/pack_lint.py` both go through `_validate_workflow`).
- `services/api/routes_run_summary.py` — adds `results` (off the event loop) for stored AND just-finalized summaries.
- `contracts/openapi/agentos-core.yaml` (`RunSummary.results`, new `RunSummaryResultTable`), `contracts/schemas/worker-pack.schema.json` (`WorkerPackDefinition.result_steps`), `contracts/generated/*` regenerated.
- FE: NEW `components/runs/RunResultTables.tsx` (105 LOC) + `.test.tsx`, NEW `components/runs/useRunSummary.ts` (one shared query, same key as before), `RunSummaryCard.tsx` (uses the hook), `pages/RunResult.tsx` (card after RunSummaryCard), `pages/RunResult.test.tsx` (mocks the new card), `lib/teachRunResultApi.ts` (type), `i18n/en/work.json` + `i18n/vi.json` (extract).
- Docs: `docs/guide/user-guide.html` (bullet + row in the page table), `docs/guide/agentops-user-guide.html` (bullet).
- NEW `services/tests/test_run_result_tables.py`.

## API shape
Before: `RunSummary {run_id, numbers, narrative, narrative_status, artifacts, diff?, summary?, recovery?, created_at}`.
After: + `results?: [{step_id, title, status, columns: string[], rows: any[][] (≤200, aligned with columns, missing key = null), row_count, truncated}]`
— present ONLY when the run's pinned definition declares `result_steps`; computed at read time from `run_steps` (not stored in `run_summaries`, not on the chat card).
`status`: step status (`succeeded`/`skipped`/`failed`/…) or `not_run` | `no_table` | `unreadable`; only `succeeded` has rows.
Table rule: first `type: table` output declared in the step's `config.skill_spec.outputs` holding a frame (or `[]`), else first direct frame output by NAME order (JSONB loses key order), else the whole output if it is a frame. Formats: inline records, frame-envelope, TableRef (head(200) via `resolve_ref` → `to_json`).
Definition: `result_steps: [step_id, …]` — optional; non-empty, distinct, every id a step of the definition ⇒ else `PackValidationError` at install/lint.

## Autonomous decisions
- AD-D1: builder lives in a NEW module `run_result_tables.py`, not in `run_summary.py` (487 LOC, budget 500).
- AD-D2: `results` added in the route, not in `run_summary.load`, so the worker hook / chat card path is unchanged and the TableRef read runs in `asyncio.to_thread`.
- AD-D3: rows are arrays aligned with `columns` (not dicts); cells raw; FE formats (numbers `fmtNumber` vi-VN with `maximumFractionDigits: 20` = no FE rounding; null/""/undefined → "chưa có"; bool → Có/Không; object/array → compact JSON). Added `row_count` so the truncated note can say "N dòng".
- AD-D4: one unreadable spilled table degrades that entry to `unreadable` (logged), never 500s the summary.
- AD-D5: `result_steps` naming a step the definition lacks at RUN time (definition not from a pack) ⇒ entry `not_run` + warning log.
- EN copy uses "shift" (i18n glossary gate forbids "run" noun).

## Gates (outputs)
- `cd services/ui-v2 && npm run check:fe` → lint OK, `[fe-tokens] OK`, `[fe-i18n] OK` (6103 ids, en=6103), tsc + tsc e2e OK.
- `npx vitest run src/components/runs/ src/pages/RunResult.test.tsx` → 10 files, 62 passed (RunResultTables: 6 tests).
- `npm run test` (full) → 2358 passed, 2 failed — **pre-existing, unrelated**: `auditEventCatalog.test.ts` (BE events `approval.auto_rule.*`, `http.client.connect` from unchanged `routes_approval_auto.py`) and `Approvals.test.tsx` R-13 (Approvals.tsx untouched).
- `ruff check` on the 5 changed/new py files → All checks passed.
- `pytest --noconftest -o addopts='' services/tests/test_run_result_tables.py services/tests/test_pack_result_refs.py` (venv) → 25 passed (new: 16). PG harness run (route + `test_teach_rec_summary.py`) **pending** — no DB here (MR pipeline / `scripts/test-eks.sh`).
- `make contracts-gen` OK (ts typecheck, py import, rs parse); re-running gen leaves `git diff contracts/generated` byte-identical (sha 87e9992f…). `make contracts-check` reports drift ONLY because it diffs against the git index: it passes once `contracts/` + `contracts/generated/` are staged together.
- `scripts/secret-scan.sh` on new files → CLEAN.

## Environment notes
Worktree had no `node_modules`: ran `npm ci` in `services/ui-v2` (main checkout's copy lacks `@formatjs/cli`), APFS-cloned `scripts/contracts/{node_modules,.venv}` from the main checkout. All gitignored.

## Not done / for later stages
INC-08.1 pack must declare `result_steps: [s03a_detect, s01d_totals, s01c_payment_table, s02_reconcile]` (stage 2, agent E). No E2E through ingress yet.
