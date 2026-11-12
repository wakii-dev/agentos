# ams-inc-15-1-aegis (Draft 4: Excel report + highlighted evidence) — Execution Prompt
> Plan: docs/specs/ams-inc-15-1-aegis.html (Draft 4 approved by B 2026-11-13) · Stages: 3 · Deliverables: R-9…R-12, T-10…T-14
> Issue #2035 (claimed, milestone ams-inc-15-1-aegis). Worktree `tmp/wt-2035`, branch `feat/2035-ams-inc-15-1-aegis`
> (from origin/ci, which already has Draft 3 = MR !454). No commit inside a stage. B's goal: merge into ci, pipeline deploys,
> then rerun E2E on AIN-1525 / AIN-1526 / AIN-1527.

## TASK
INC-15.1 evidence becomes (a) one Excel report filled from a stored workflow template (2 sheets) and (b) two PNG images
whose "main" ledger rows (every row of the order) are highlighted yellow, with up to 10 surrounding rows (5 newer + 5
older, the short side topped up from the other). Excel + 2 images go to W1-02 as `evidence_files`.

## CONTEXT
- WF `wf_ams_inc_15_1` 1.2.0 on CI (stage-2 handoff: `docs/_handoff/ams-inc-15-1-aegis-stage-2-done.md`): steps
  s03c…s03f build the ledger rows; s02c / s03f use `table_evidence_image@1.0.0`; s04d hands off to W1-02.
- Capabilities found (explore 2026-11-13): `template_report_fill` (library-report, modes fill / marker / update_by_key;
  `report_delivery/template_marker.py` = exactly ONE `{{field}}` data row per sheet, conditionalFormatting grows with
  rows; stored templates via `template_store.py`, input `{type:file, stored:true}`, example HR-12 `wf_hr_12a` s08_fill).
  `table_evidence_image` → `renderers._png_bytes` (PDF → pymupdf PNG), fixed style, no per-row style. No row-number /
  window op in transform rules (`drop_rows, keep_rows, rename, cast, derive, fill, dedupe, normalize, select, sort,
  explode`), no rank in aggregate.
- Template asset: `docs/specs/assets/inc-15-1-evidence-template.xlsx` (sheets "Voucher", "Lịch sử điểm"; info rows with
  `{{order_code}}` …; one marker data row; conditional formatting yellow on column "Dòng chính" = "x").
- Tests: `/home/hungnt49/agentos/.venv` offline; PG pytest skipped (B 2026-11-12, no ECR).

## OWNER DECISIONS (B 2026-11-13)
window 5 before + 5 after, top up the other side · main = every row whose transactionCode == order_code (none ⇒ window
around cancel time, nothing highlighted) · attach Excel + 2 images · phone/name unmasked (OQ-4).

## CONSTRAINTS
G0/P1.2 generic tier only (no INC-15.1 names in production code) · R-20 published skills never edited (new versions) ·
G4.1 read module + callers + one example first · finished pack = draft + overlay.

## STAGES
### Stage 1 (parallel, disjoint files)
| Agent | Deliverables | FILES TO WRITE |
|---|---|---|
| W window | T-10 (R-10) | transform op module(s) + its schema entry + tests (`services/runtime/operations/…`, `services/runtime/specs/schemas/…` transform part, new test file) — NOT library-report.json, NOT report_delivery/ |
| R report | T-11 (R-11) + T-12 (R-12) | `services/runtime/report_delivery/{renderers,template_marker,…}.py`, `services/runtime/operations/report*.py`, report params schema, `packs/library-report.json` (new versions of table_evidence_image / template_report_fill), tests `test_report_png.py`, template-marker tests |
- Exit gate: each agent's tests green offline; ruff; existing report/transform tests unchanged-green.
- Handoff: `docs/_handoff/ams-inc-15-1-aegis-draft4-stage-1-done.md`

### Stage 2 — WF (reads stage 1): T-13
### Stage 3 — scan → commit → MR → merge → pipeline → upload template (via API as maintainer) → E2E AIN-1525/1526/1527
