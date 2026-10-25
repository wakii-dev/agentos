# digital-worker-factory — Stage 2 slice S2-H4 (H4 "Kiểm soát dữ liệu lương / C&B", WF-HR-02) — 2026-10-25

> Worktree `tmp/wt-factory-s2`, branch `feat/digital-worker-factory-s2` @ `494bc2fa`. Nothing committed. No kind.
> Harness: **Context** (the C&B rule catalogue is a reviewed pack TABLE, bound at install, `${period}` per run) ·
> **Validation** (deterministic rule check / duplicates / system comparison, recall + precision measured) ·
> **Governance** (Tiền lương confirms the result file, `hr.approver`; no write tool) · **Security** (minimal fields).

## Result (gates)
- `pack_from_template.py --template ams=… --template hr=… --finish --check` → **rc 0**.
- `pack_lint.py packs/hr-h4-payroll-data-control.json packs/library-rules.json --json` → **ok, 0 findings** (no `rai` either).
- Goldens on the shared fake engine: `wf_hr_02.jsonl` (3 cases) **exit 0 in fptshop AND long_chau**, decision_strict 1.0,
  unapproved_writes 0, pii 0; `wf_hr_02_broken.jsonl` **exit 1**.
- **C&B detection on the golden: recall 0.882 (15/17) ≥ 0.80, precision 1.0 (0 false flags), every finding names the
  planted class.** The 2 misses are the planted "sai_gia_tri_khong_luat" (plausible wrong amounts — the approval's job).
  Without the rule table recall drops below 0.80 (test); raising the ceiling in the TABLE only un-flags the over-ceiling
  line (test: the catalogue is data).
- PG :5434: libraries installed canonically → `seed_worker_pack.py --pack hr-h4-…` → `tested` in both tenants → publish
  refused (`mcp_credential`) → owner credential bound (1 usage) → **published** in both; published definition carries the
  bound rule rows + `config.tables = [cb_adjustment_rules]`; re-seed keeps it published.

## Design (what was built)
1. **Rule catalogue as a TABLE (platform, generic).** `row_rule_check@1.1.0` (library-rules 1.4.0 → **1.5.0**): adds
   OPTIONAL table input `rules` (source skill — bindable by `${table.<name>}`); op `detect` param **`checks_table: "rules"`**.
   Rule row = `{check_id, column, op, value, ci, reason, severity}`; rows sharing a `check_id` = one check (conditions
   AND-ed, row order); folded (`operations/_rule_rows.py::fold_rule_rows`) into the structured `conditions[]` form and
   ADDED to the usage's const `checks`. Fail loud: empty table, missing check_id/column/op, unknown column, condition the
   engines cannot evaluate (`condition_problem`), reason/severity conflict inside a check, unknown severity, id clash with
   `checks`, `checks_table` without `emit`. Unbound optional input ⇒ no table checks. `infer_bump(1.0.0→1.1.0) = minor`;
   1.0.0 unchanged (immutable). Contract case 1.1.0 added (`trials/library-rules.json`).
2. **H4 rules split:** usage `checks` = field presence ("thông tin cơ bản" bắt buộc: thieu_ma_nv, thieu_so_tien,
   thieu_khoan_muc, thieu_ky); table **`cb_adjustment_rules` 1.0.0** (SYNTHETIC, 9 rows → 5 checks: so_tien_am, vuot_tran
   50 000 000, khoan_muc_sai (4 × `!=`, ci false), sai_ky (`value: "${period}"` — resolved per run by the step-input
   resolver, fail loud when missing), sai_dinh_dang_ma). Real catalogue (HRB-12) = a new table version, no code.
3. **Generator rule `report_fold` (generic, config data)** — `scripts/_pack_from_template_flow.py` (`finding_output`,
   `is_report`, `fold_inputs`), `_pack_from_template_parts.py` (`_fold`, `after_step` records findings, `fill`/`suffix`),
   `_pack_from_template_config.json` (`report_fold`). Gap: WF-HR-02's report ("xuất file kết quả đánh dấu lỗi/trùng")
   was bound to nothing that held all findings — the 3 finding tables (rule exceptions, in-file duplicates, system
   comparison) are separate. Rule: a report part (`table_report_file`/`template_report_fill`) after ≥ 2 finding outputs
   (`exceptions`/`duplicates`/`reconciled`) gets N-1 `table_union` parts (`s05a_fold`, `s05b_fold`) and reports the fold.
   Effect: only WF-HR-02 (`s05_report` → `s05a_fold, s05b_fold, s05c_report`); WF-HR-08 (1 finding output) unchanged;
   AMS unchanged. **Other worker agent: H6 draft/finished `s03_evaluator` now pins `row_rule_check@1.1.0` (generator picks
   the newest version; I/O-compatible, H6 overlay unchanged; H6 tests green).**
4. **Overlay** `packs/authoring/hr-h4-payroll-data-control.json`: owner `hr.lead`, requested_by KhoiPD@fpt.com, inputs
   `file` (table), `period`, `employee_ids`; bindings s01→s02/s03/s04c; s04a `period/employee_ids`; s04b columns
   `employee_id, period, item, amount`; s04c keys `[employee_id, period, item]`, `compare_fields: []` (presence =
   "trùng với hệ thống"); s03 keys same; report filename `payroll-adjustment-check.xlsx`; approver `hr.approver`
   (realm stand-in for Phòng Tiền lương); intent 8 / 4 negatives; data_purpose, data_classes, `status: published`.

## Contracts / shapes
- `params_detect.checks_table`: string `^[A-Za-z_][A-Za-z0-9_]*$` (schema `operation_kinds.schema.json`).
- Rule table columns: `check_id` s, `column` s, `op` s (MULTI_COND_OPS), `value` s (numbers as text — numeric compare via
  the vectorised engine), `ci` boolean|null, `reason` s, `severity` s (info|warn|error, default error).
- `exceptions` rows: input row + `check_id`/`reason`/`severity` (`; `-joined) — unchanged.
- Result file (`s05b_fold.rows`): union of exceptions, duplicates (`_rows`), reconciled (`_match`, `amount_left/right`).

## Files
| File | Change |
|---|---|
| `services/runtime/operations/_rule_rows.py` | **new** (100) |
| `services/runtime/operations/detect.py` | `checks_table` (+27) |
| `services/runtime/specs/schemas/operation_kinds.schema.json` | `checks_table` (+5) |
| `packs/library-rules.json`, `packs/trials/library-rules.json` | row_rule_check@1.1.0 + case |
| `scripts/_pack_from_template_{flow,parts,config}` | `report_fold` rule |
| `packs/drafts/hr-h4-*.json`, `drafts/hr-h6-*.json`, `packs/hr-h6-*.json`, mapping report | regenerated only |
| `packs/authoring/hr-h4-payroll-data-control.json` (new), `packs/hr-h4-payroll-data-control.json` (`--finish`) | pack |
| `fixtures/workflow_golden/wf_hr_02{,_broken}.jsonl`, `fixtures/s2/h4_payroll_system.csv` | synthetic goldens + system rows |
| `services/tests/test_s2_h4_rule_rows.py` (14), `test_s2_h4_pack.py` (12) | **new** tests |
| `test_s1d_finish.py` (PILOTS += h4, h6), `test_s2a_library_defs.py` (WF-HR-02 kinds + 1.1.0 current) | pinned → deliberate change |
- `_golden_fake_engine.py`: tenant pass-through was already added by the H6 agent (used as is; not edited by me).

## Tests (PG :5434, mutex, `-n 0`)
- `test_s2_h4_*` → **26 passed** (rule_rows 14 · pack 12 incl. PG publish).
- Factory regression (every `test_s1*`, `test_s2*` incl. H6, `test_dwf_*`, `test_workflow_golden*`, `test_workforce_seed*`,
  `test_seed_worker*`, `test_op_family`, 93 files) → **1183 passed, 1 skipped**, 4 red = pinned shapes above, fixed → 40 passed.
- Op/detect/conditions/interpreter/validator/schema neighbours (44 files) → **1140 passed, 2 failed — both pre-existing**,
  red identically on a clean detached worktree at HEAD `494bc2fa` (removed): `test_dag_validator::…allows_untyped`,
  `test_er2_operation_provenance::test_concat_join_and_reconcile_union_all_contributing_sources`.
- ruff clean; `secret-scan.sh` on every touched/new file **BLOCK=0 WARN=0 INFO=0 CLEAN**; sizes within budget.

## Red-on-revert (probe applied, run, restored → 25 passed, `--check` rc 0)
detect ignores `checks_table` → **6 failed** · `_fold` disabled → `--finish --check` **rc 2** (overlay names `s05c_report`
which the draft no longer has — fail loud) · findings not recorded → `--check` **rc 2** · rule table unbound (in-test) →
recall < 0.80 · ceiling changed in table (in-test) → L-25 missed.

## Autonomous decisions
- New MINOR version (not a new skill id): same key/capability; a new id would lose `_pick` to `row_rule_check`, and
  changing 1.0.0's provenance would change an immutable hash.
- `checks` stays required (I/O compat ⇒ minor); field-presence checks are the workflow's own, the business catalogue
  is the table.
- `employee_ids` is a run input (the mock contract requires it; no binding projects a column into a list) — see debt.
- The result file includes the full comparison (`missing_right` = new line, `missing_left` = system-only rows of the
  file's employees in the period, 4 columns only); flagged lines = `check_id` set or `_match = match`.
- Workflow input `file` typed `table`; trigger `chat` (monthly upload by Tiền lương).

## Open questions (B)
- **OQ-S2a-1 (still open)** real C&B catalogue from Phòng Tiền lương → replaces `cb_adjustment_rules` rows (v1.1.0+); re-measure
  recall on the anonymised real sample after DPIA (OQ-7).
- **OQ-H4-1** realm has no "Tiền lương" role; `hr.approver` is the stand-in (R-18).
- **OQ-H4-2** real payroll server name / column names (mock: `employee_id, period, item, amount`).

## New debt (orchestrator to ledger)
- **P2** No binding projects a table column into a list (`employee_ids` ← `${s01_form_upload.rows[*].employee_id}`); the user
  types/pastes employee ids today.
- **P2** A comparison's FINDINGS view (match bucket only) needs a bucket filter; the result file carries every bucket.
- **P3** `pack_lint` does not vet rule-TABLE rows (`condition_problem`) before install — the run fails loud instead.
- **P3** A rule-table cell value `${input}` (run binding inside masterdata) is resolved by the step-input resolver; document it
  in the reference-tables admin UI help (Portal edit could break it — fails loud at run).

## Integration requests
1. CI seeding: `library-rules` **1.5.0** (row_rule_check@1.1.0) via owner seed → `maintainer_cli trial` → maintainer seed, then
   `hr-h4-payroll-data-control` (owner `hr.lead` binds the payroll credential). Real data only after DPIA (OQ-7).
2. Spec §Tasks T-20/T-21: H4 pack ✅ (offline + PG); kind E2E and T-22 DPIA/RAI remain ⬜.

## Versions
No new dependency; Context7 not used (no new library API) — `unverified`.
