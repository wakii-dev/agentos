# run-rerun — stage 1 (frontend) done: T-5, T-6

> Spec: `docs/specs/run-rerun.html` (approved 2026-12-03) · Issue #2684 · branch `feat/2684-run-rerun`

## Files changed

| File | Change |
|---|---|
| `services/ui-v2/src/components/runs/RunRerunActions.tsx` (new, 116 LOC) | "Chạy lại" + "Sửa dữ liệu rồi chạy"; confirm dialog on `Modal` (focus trap, Esc, aria-modal) |
| `services/ui-v2/src/components/runs/RunRerunActions.test.tsx` (new) | 6 cases |
| `services/ui-v2/src/components/runs/useRunPrefill.ts` (new) | `?from=` → `getRunInputs` (TanStack Query) → `prefillFromRun`; router-state errors `rerunErrors` |
| `services/ui-v2/src/components/runs/runFormModel.ts` | `prefillFromRun`, `rerunPayload`, `fieldErrorsFromCoded` (moved from WorkflowRun, + `file_missing` label), `codedErrorKey` |
| `services/ui-v2/src/components/runs/RunFileField.tsx` | props `reusedNames` ("Dùng lại tệp của ca trước: …"), `error` (role=alert, aria-describedby/aria-invalid) |
| `services/ui-v2/src/pages/RunResult.tsx` | PageHeader actions: Badge + `<RunRerunActions key={id}>` when `data.can_rerun && data.workflow_id` |
| `services/ui-v2/src/pages/WorkflowRun.tsx` (250 → 256 LOC) | prefill applied once (state-adjust-during-render), spinner while loading, notes (prefilled / dropped / prefill error), carried errors on fields, submit carries `rerun_of` |
| `services/ui-v2/src/lib/api.ts` | `runWorkflow(id, inputs, { rerunOf? })`, `getRunInputs(id)` |
| `services/ui-v2/src/lib/types.ts` | `RunDetail.can_rerun?`, `RunInputs`, `RunInputFile` |
| `services/ui-v2/src/lib/auditEventCatalogExtra.ts` | label `run.rerun_requested` = "Chạy lại ca làm" (see decisions) |
| `services/ui-v2/src/i18n/en/{work,admin}.json`, `src/i18n/vi.json` | 19 new ids (EN + generated vi) |
| tests: `pages/RunResult.test.tsx` (+2), `pages/WorkflowRun.upload.test.tsx` (+4), `components/runs/runFormModel.test.ts` (+3), `components/runs/RunFileField.test.tsx` (+2) | |
| `docs/guide/user-guide.html` (§ Chi tiết ca làm → "6. Chạy lại ca làm" + table row), `docs/guide/agentops-user-guide.html` (`#s5-rerun` bullet) | T-6 / R-9 |

## Contract assumptions (from spec "Hợp đồng (boundary)")

- `GET /v2/runs/{id}` → `can_rerun: boolean` (optional on FE type; absent = hidden).
- `GET /v2/runs/{id}/inputs` → `{workflow_id, has_clock, inputs, files: {field: [{key, filename}]}, dropped_inputs}`; 403/404/409 surface via `formatApiError`.
- `POST /v2/workflows/{wf}/run` body `{inputs, rerun_of}`; `rerun_of` sent ONLY on rerun (plain runs keep `{inputs}` — existing tests pin 2-arg `runWorkflow`).
- File fields in the rerun payload: single-file input → key string, `file[]` input → key array (decided from the latest workflow definition, fetched via `queryClient.fetchQuery(["workflow", wf])`); field unknown to the definition → array when >1 key.
- 422 coded errors (`{detail: [{loc, msg, type, key?, reason?}]}`) with a resolvable field key ⇒ navigate to `/workflows/<wf>/run?from=<run_id>` with router state `{ rerunErrors: CodedFieldError[] }`; other errors stay in the dialog. `reason: "file_missing"` → FE copy "Tệp của ca trước không còn — chọn lại tệp."

## Decisions (autonomous)

1. Confirm dialog uses `components/sessions/Modal` directly, not `ConfirmDialog`: `ConfirmDialog` closes on confirm and has a `danger` button, but the rerun dialog must stay open to show errors/pending.
2. Audit label lives in `auditEventCatalogExtra.ts` (not `auditEventCatalog.ts`, which is exactly 500 LOC = budget; the Extra file exists for this reason).
3. `rerun_of` on the edit form is sent only after `/inputs` loaded (same permission gate as the server); prefill error ⇒ ErrorNote, empty form, plain run.
4. Prefill covers visible inputs only (`runFormSections`, `handoff_only` excluded); array values → "a, b" when round-trippable, else JSON; objects → JSON.
5. Prefill note says whether the time reference is kept (`has_clock`).

## Exit gate (run 2026-12-03)

- `npm run check:fe` — green (eslint, tokens, i18n `ids=6740 en=6740`, tsc, tsc e2e).
- `npm run test` — 3419 passed / 1 failed. The single failure is `auditEventCatalog.test.ts > MỌI loại sự kiện BE ghi đều có nhãn riêng` reporting `http.client.connect`, which comes from `scripts/contracts/.venv/lib/python3.12/site-packages/pip/_vendor/urllib3/connection.py` — a gitignored venv created during this run (04:02) by the backend `make contracts-gen`; the test's `SKIP_DIRS` does not skip `.venv`. Not caused by FE code; `run.rerun_requested` (now emitted in `_run_start_flow.py`) is labelled and NOT in the missing list. Disappears when that venv is removed.
- Targeted: 21 files / 162 tests in `pages/WorkflowRun*`, `pages/RunResult.test.tsx`, `components/runs` green; model + file-field tests 22 green.

## Not done here

- T-7 real E2E on EKS (needs backend deployed).
- Spec §Tasks status cells not edited (spec owned by orchestrator).
