# hr-07-fptshop — Execution Prompt
> Plan: docs/specs/hr-07-fptshop.html (approved 2026-11-30) · Stages: 4 · Deliverables: T-13…T-16 (+ T-10, T-18 later)

## TASK
Build `wf_hr_07a_fptshop` 1.0.0 — the FPT Shop HR-07a workflow whose rules are DATA of the FPT Shop
mapping file (AD-7) — with its fixture, tests and golden, without touching Long Châu `wf_hr_07a` 1.8.1.

## WORKING DIR
`tmp/wt-2530`, branch `feat/2530-hr-07-fptshop` (cut from `ci`). Uncommitted work from earlier tasks
(T-3/T-4: aegis `ict-hr-profile`, skill `mcp_ict_hr_profile_get_employee_profiles_by_codes` in
`library-inside` 1.5.0, mock + fixture) stays — do not revert it, do not commit.

## CONTEXT
- Spec §Context "Khác biệt BU FPT Shop" K-1…K-11 and §Design D-1…D-10 are the source of truth.
- Template: `services/runtime/workforce_seed/packs/authoring/fragments/wf_hr_07a.json` (1.8.1, Long
  Châu) — same skill types, same read / join / derive / check / fill pattern.
- T-12 (done): `template_report_fill` 1.3.0 has `split_by` (one file per value, `{col}` in filename);
  months via `dt_year`/`dt_month`/`dt_day`; two date formats via `regex_extract` like `qd_txt`;
  legal-entity key = `text_replace(fold_text(x), ' ', '')`.
- Pack build: no workbook on the machine — `scripts/pack_from_template.finished()` on the committed
  drafts (spec AD-4). Fragment `tenants` drives `deployment.workflow_tenants`.

## OWNER DECISIONS
- AD-7: Long Châu untouched (fragment, pack entry, mapping file, golden). FPT Shop gets its own workflow.
- OQ-9: legal entity = column "Pháp nhân" of the uploaded contract list.
- 07b shared later with `${tenant.fchat_bot}` (T-10, waits for the bot — OQ-7).

## AUTONOMOUS DEFAULTS (record in spec §Design "Autonomous Decisions" when used)
- OQ-12: sheet "Hợp đồng" gets the 4 extra columns of D-2; sheet "Pháp nhân" per D-1.
- OQ-14: appendix fields are columns HR fills in the contract list.
- OQ-15: creator Inside code + CC name/email are run inputs (text).
- OQ-10: trial-contract symbol taken from sheet "Hợp đồng" as is (data; no hard-coded THV/HĐTV).
- OQ-17: no PPX output for FPT Shop until BU says so.
- OQ-18: keep the "2 consecutive fixed-term contracts" block (column "Chặn 2 HĐ").

## CONSTRAINTS
rules G0, G4 (no hallucinated symbols, canonical paths), P1.2 (no hard-coded contract codes / legal
entity names / suffixes in the workflow — a test scans the definition), P3.2, G9 (no real names: the
BU file has real people — fixtures use synthetic names only). No commit inside a stage.

## STAGES (DAG)
### Stage 1: data contract + fixture (T-13)
- Synthetic FPT Shop mapping workbook (sheets Pháp nhân, Hợp đồng, Rule warning HĐ, Chức danh), 5
  synthetic marker templates, synthetic contract list, ict-hr-profile mock rows.
- Exit gate: fixture loads through the workflow's intake steps in a pure test.

### Stage 2: workflow + pack (T-14, T-15)
- `authoring/fragments/wf_hr_07a_fptshop.json` (tenants ["fptshop"]), pack hr-h5 authoring
  (`include_workflows`, pack_version 1.6.0, changelog), rebuilt `packs/hr-h5-labor-contract-review.json`.
- Exit gate: `check_pack_versions --base origin/ci` exit 0; pack lint clean; `wf_hr_07a` entry
  byte-equal to `origin/ci`.

### Stage 3: tests + golden (T-16)
- `services/tests/test_hr_07a_fptshop_pack.py` (+ `_golden.py`): one case per row of the spec's
  "Bảng điểm lệch FPT Shop", both legal entities, both appendices, fail-loud cases.
- Exit gate: the new tests + existing `test_hr_07a_*`, `test_s3_h5_pack`, `test_hr_07b_*`,
  `test_intent_router_golden` green (pure tests locally; PG ones via `scripts/test-eks.sh`).

### Stage 4: one file per eContract form (OQ-16 closed, B "ok" 2026-12-01) — Reads stage-3-done
- Orchestrator (generic tier, AD-15): xlsx marker fill drops a split / file-name column that is not
  a marker (`operations/report.py`, `template_marker.xlsx_marker_names`, `test_report_split_by.py`).
- Worker: 6 slots = form layouts of the BU hidden FORM sheets (HDLD36T&KXD → HDLD36T + HDKXD),
  `split_by: form_ec`; marker templates rebuilt from FORM row 1 (no row-2 people data); mapping
  fixture slots / forms; golden + tests; pack rebuilt (1.6.0); spec K-12…K-14, D-5, AD-15/16, OQ-16/24/25.
- Exit gate: the 07a FPT Shop / 07a / s3_h5 / 07b / split tests green; `wf_hr_07a.json` == origin/ci;
  `check_pack_versions --base origin/ci` exit 0; secret scan clean; no BU person name in the diff.

### Stage 5: HĐTV - BO / HĐTV - FO by Khối (AD-28, T-20, B approved 2026-12-16) — Reads stage-4-done
- Worker: `wf_hr_07a_fptshop` 1.9.0 — `tpl_hdtv` = BO (label), new `tpl_hdtv_fo` + branch
  `s09…s11_hdtv_fo`; sheet Hợp đồng column Khối, key (pháp nhân, mã, Khối) with the blank-Khối row as
  fallback (`s04n`, `s05g`, `s05h`); job title joined before the contract; 7 templates; 2 new rules.
  Fixtures from rows 1–2 of the BU forms only; golden + tests; E2E spec; pack rebuilt (1.6.0).
- Exit gate: 07a FPT Shop tests green (58), neighbours green bar the two reds proven on origin/ci;
  `wf_hr_07a.json` unchanged; `check_pack_versions --base origin/ci` clean; secret scan clean.

## FINAL EXIT
R/T ✅ per spec · golden green · Long Châu byte-equal · scan CLEAN · no commit (user commits after test).
