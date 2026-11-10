# hr-16-work-assignment-decision — empty-day surface (GitLab #1931, follow-up of MR !368)

Branch `fix/1931-empty-day-surface` (from `origin/ci`), not committed. Spec: `docs/specs/hr-16-work-assignment-decision.html` (Changelog v1.4, AD-13 bổ sung, T-13).

Observed on CI (run `run_d0af5a43aab949f7`, `wf_hr_16.long_chau`, 19/10/2026, source returns 0 rows): run `Hoàn thành`, no .docx — but two gaps.

## GAP 1 — `report.csv` listed under "Báo cáo"
- **Root cause:** `services/runtime/specs/report_artifact_output.py::materialize_report_artifacts` treated
  "`deliveries` empty" as the legacy frame-only artifact and invented `f"{name}.csv"`. A `report` op on the
  deliverables path (`format == "bundle"`) whose `split_by` yields 0 files lands there.
- **Fix (the layer that adds the fallback):** a `bundle` artifact without deliveries writes nothing; the
  frame → csv/xlsx branch stays for the legacy csv/xlsx artifact only.
- **Tests:** `services/tests/test_report_empty_split_artifact.py` (3). Red before (2 failed: `report.csv` written),
  green after; legacy frame artifact still gets its default file.

## GAP 2 — step notes not visible on the result screen
- **Root cause:** the notes (`EMPTY_INPUT_WARNING`, split_by "bảng không có dòng nào…") travel
  `ctx.extra["warnings"]` → `RunResult.warnings` → `outputs["_warnings"]` (`run_skill_spec_exec.py:306`) →
  `run_steps.outputs_json`. No API read it back (only the per-step Output tab), so neither `GET /runs/{id}/summary`
  nor the run page had a channel for it.
- **Fix (existing channel, minimal contract):**
  - new `services/runtime/run_step_notes.py::collect_notes` (distinct, step order, last row of a step wins, ≤20 × ≤300 chars);
  - `services/api/routes_run_summary.py` adds optional `notes` (read at request time, like `results`; key absent when none);
  - contract: `contracts/openapi/agentos-core.yaml` `RunSummary.notes`; `contracts/generated/{ts/openapi.ts,python/openapi_models.py}`
    updated (TS regenerated with `openapi-typescript`, Python hand-applied — `datamodel-codegen` and `cargo-typify` could not run in
    this worktree; run `make contracts-gen` where the toolchain exists to confirm no drift; Rust is schemas-only, unaffected);
  - UI: `RunSummaryNumbers.tsx` (the one renderer for the run page and the chat card) lists "Lưu ý của các bước";
    `summaryHasContent` counts notes; `teachRunResultApi.ts` `RunSummary.notes`; `i18n/en/work.json` + regenerated `vi.json`.
  - docs: `docs/guide/user-guide.html` (VN) + `docs/guide/agentops-user-guide.html` (EN).
- **Tests:** `services/tests/test_run_step_notes.py` (5: collect + route with/without notes), `RunSummaryCard.test.tsx` (+1).

## Verification (local)
- pytest (`--noconftest -p no:cacheprovider -o addopts=''`): `test_interpreter_empty_passthrough`, `test_hr_work_assignment_pack`,
  `test_report_split_by`, `test_interpreter`, `test_report_empty_split_artifact`, `test_run_step_notes`, `test_run_result_tables`,
  `test_report_delivery`, `test_report_png`, `test_library_versions_no_major_bump` → 245 passed.
- ruff clean on changed py; `scripts/lint-guardrails.sh` no BLOCK (warnings pre-existing).
- ui-v2: `npm run check:fe` exit 0; vitest `src/components/runs src/components/teach src/lib` → 1070 passed, 1 failed:
  `src/lib/auditEventCatalog.test.ts` (6 backend audit events without label — not touched by this change).
- `services/runtime/specs/interpreter.py` untouched (748-line ceiling).

## Not done
- Re-run of 19/10/2026 on CI after deploy (needs MR merge + deploy) — T-13 ⬜ for that step.
