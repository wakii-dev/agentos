# digital-worker-factory — Stage 2 slice S2a (HR quick wins: library + generator) — 2026-10-25

> Worktree `tmp/wt-factory-s2`, branch `feat/digital-worker-factory-s2` @ `07a9c939`. Nothing committed. No kind.
> Pilot (B): **WF-HR-02** (H4 `hr-h4-payroll-data-control`, C&B file checks) · **WF-HR-08 + WF-HR-12** (H6
> `hr-h6-social-insurance`, BHXH). HR = HO shared ⇒ every definition installs in **fptshop + long_chau**.
> Harness: **Tool** (10 generic library definitions, one capability each) · **Validation** (every definition trialled
> before `mark_tested`; deterministic per-field confidence; C&B recall measured) · **Security** (extraction stays on the
> ONE extract op: redaction fail-closed, quote grounding, token caps; result files are run artifacts, never mail
> attachments) · **Governance** (OCR below threshold ⇒ a person; BHXH submission stays a person step, R-11).

## Result
- **Pilot mapping (regenerated drafts): 0 needs-new, 0 partial** for WF-HR-02 / 08 / 12 (no exception needed —
  the human / external steps are template `approval` rows: HR-02#6, HR-08#5, HR-08#8 "HR xác nhận + nộp BHXH",
  HR-12#4; HR-08#6 is the platform `notify_send` step).
  - WF-HR-02: `uploaded_table_intake` → `row_rule_check` → `row_duplicate_flag` → `mcp_payroll_list_payroll_rows`
    → **`keyed_reconcile`** (new generator rule) → `table_report_file` → approval.
  - WF-HR-08: `mcp_ssc_search_tickets` → `mcp_ssc_get_ticket` → `document_ocr_fields` → `mcp_inside_list_leave_records`
    → **`keyed_reconcile`** → `table_report_file` → approval → notify → `template_report_fill` → approval (HR submits).
  - WF-HR-12: `mcp_inside_list_employee_changes` → `template_columns_select` → `row_rule_check` → approval.
- Whole template (mapping report): steps 425 → **433**, mapped 268 → **292**, cần skill mới 109 → **93**; library
  40 → **50** keyed definitions (18 packs). H5/H7 drafts also reuse the new definitions (form upload, reports).
- `pack_from_template.py --finish --check` **rc 0**; `pack_lint.py packs/library-*.json` **rc 0, 0 findings**;
  draft lint findings of H4/H6 are TODO-class only (`todo`, unbound `inputs`, `TODO_AUTHOR` param values, intent/golden/rai).
- C&B detection **recall 0.905 (19/21) ≥ 0.80**, precision 1.0, 0 false flag, on a synthetic file (51 lines); the 2
  misses are "plausible wrong values" no rule can see (the approval reviews them, "Đảm bảo 80%").
- OCR routing: required field below **0.95** ⇒ `review.route = human` (tested on the validator, through the interpreter
  in trial mode, and at bind/resolve).

## Definitions (all `1.0.0`, published, `ho_shared [fptshop, long_chau]`, no owner)
| id | pack (version) | kind / ops | params | key(s) |
|---|---|---|---|---|
| `mcp_payroll_list_payroll_rows` | `library-payroll` (**new** 1.0.0) | fetch L0, credential required | `period`, `employee_ids` | `mcp:payroll.list_payroll_rows` |
| `mcp_inside_list_leave_records` | `library-inside` (**new** 1.0.0) | fetch L0 | `employee_id`, `from`, `to` | `mcp:inside.list_leave_records` |
| `mcp_inside_list_employee_changes` | `library-inside` | fetch L0 | `period` | `mcp:inside.list_employee_changes` |
| `table_report_file` | `library-report` (**new** 1.0.0) | report: 1 download xlsx | `filename` | `report:báo cáo kết quả`, `report:xuất file kết quả` |
| `template_report_fill` | `library-report` | report: download xlsx filling `template {input, sheet}` | `template_input`, `sheet`, `filename` | `report:lập báo cáo theo` |
| `row_rule_check` | `library-rules` 1.3.0 → **1.4.0** | detect `emit: exceptions`, `check_form: conditions` | `checks` | `evaluator:kiểm tra lỗi thông`, `evaluator:kiểm tra trường bắt` |
| `row_duplicate_flag` | `library-reconcile` 1.1.0 → **1.2.0** | derive `_rows=1` → aggregate per key → merge left back → detect `_rows > 1` | `keys`, `finding`, `reason?` | `detect:phát hiện dòng trùng` |
| `document_ocr_fields` | `library-text` 1.0.0 → **1.1.0** | extract + `review {min_confidence: 0.95, required: ${required_fields}}` | `fields`, `required_fields` | `extractor:ocr chứng từ` |
| `uploaded_table_intake` | `library-table` 1.1.0 → **1.2.0** | form_upload: upload input `file` → merge concat (platform shape, `_intake_build_parts`) | — | `form_upload:file` |
| `template_columns_select` | `library-table` | transform `select` | `columns` | `transform:chuyển đổi sang template` |

Contract cases (synthetic): `packs/trials/library-{rules,reconcile,text,table}.json` (+1 / +1 / +1 / +2 cases),
**new** `packs/trials/library-report.json` (2). MCP entries trial on the mock (`tools/mcp_mock/fixtures/{payroll,inside}.json`,
unchanged).

## Contracts / shapes
- **`params_extract.review`** (optional, `operation_kinds.schema.json`): `{min_confidence: number 0..1, required: [field name, ≥1, unique]}`.
  Extraction result gains (only when `review` is set — otherwise byte-identical): `confidence: {<field>: 1.0 | 0.0}`
  (1.0 = `evidence.status == "verified"`, never the model's own score) and
  `review: {min_confidence, required, below: [required fields < threshold], route: "human" | "auto"}`. A `required` name that
  is not an extracted field ⇒ `OperationError` (fail loud). The 0.95 lives in the DEFINITION (a usage cannot lower it).
- **Contract case** (`contract_trial_cases`): new optional key `templates: {<run input>: {sheet, header[]}}` → a synthetic
  workbook in the run's `template_files` seam; a report output is compared through `ReportArtifact.public_dict()` +
  `rows` (its frame) — `{format, filename, columns, row_count, text, deliverables[{channel, format, filename, media_type, text}], rows}`.
- `row_duplicate_flag.duplicates`: every row of a repeated key + `_rows`, `check_id = finding`, `reason`, `severity: warn`.
- `row_rule_check.exceptions`: violating rows + `check_id`/`reason`/`severity` (`; `-joined when several fire).

## Generator rule (generic tier, config data)
**Comparison after a read** — `_pack_from_template_flow.compares_after_read` + `note_own_data`, config
`compare.after_read_rows: ["reconcile"]`. Gap: a `reconcile` row AFTER the leading read phase (an earlier non-read row:
upload, extraction, check) checks the workflow's OWN data against one system, but was mapped to the system READ only —
the comparison it names silently never happened. Rule: when every part of that row is a mapped MCP READ
(`dwf_catalog.TOOL_EFFECT == read`), the `compare.definition` (`keyed_reconcile`) part follows the read in the same row
(`s<TT>a_<tool>` + `s<TT>b_compare`, `#TT.1/.2`). Inside the leading read phase the S1d read-phase rule stays the only one;
an unmapped read gets no comparison. Effect outside the pilot: **AMS W2 draft** (not finished, no overlay) gains a comparison
after its "Đối chiếu …" RSA reads (INC-03.1/03.2/20.1 …, +6 steps) — same semantics; finished packs unchanged (`--check` rc 0).

## Files
| File | Change |
|---|---|
| `services/runtime/workforce_seed/packs/library-{payroll,inside,report}.json` | **new** packs |
| `services/runtime/workforce_seed/packs/library-{rules,reconcile,text,table}.json` | +1/+1/+1/+2 definitions, pack version bump, `_comment` line |
| `services/runtime/workforce_seed/packs/trials/library-{rules,reconcile,text,table}.json`, `trials/library-report.json` (**new**) | contract cases |
| `scripts/_pack_from_template_flow.py` (298), `_parts.py` (138), `_config.json` | rule above |
| `services/runtime/workforce_seed/packs/drafts/*.json` + `docs/_handoff/digital-worker-factory-stage-0b-gen-mapping.md` | regenerated only |
| `services/tests/test_s2a_{library_defs,ocr_routing,cb_recall,gen}.py` (**new**), `services/tests/fixtures/s2/cb_adjustment_file.json` (**new**, synthetic) | tests |

**Outside my list (minimal, please review):**
- `services/runtime/specs/schemas/operation_kinds.schema.json` (+10): optional `params_extract.review`.
- `services/runtime/ai/eval/extraction_validation.py` (+38): `review_fields`, optional `review` arg, `VERIFIED_CONFIDENCE`, `ROUTE_*`.
- `services/runtime/operations/extract.py` (+3): passes `params.get("review")` (trial + real path).
- `services/runtime/skills/contract_trial_cases.py` (199, +27): `templates` case key; report artifact projection.
- `services/tests/test_dwf_s1_library_defs.py` (+3): directory test knows `S2A_PACKS`.

## Tests (PG :5434, mutex, `-n 0`)
- `test_s2a_*` → **`38 passed in 12.43s`** (library_defs 20 incl. PG publish · ocr_routing 8 · cb_recall 4 · gen 6).
- PG: 7 packs seeded `--owner-sub` → **maintainer CLI `trial` per pack rc 0** → `tested` → seeded `--maintainer-sub` →
  **10 × 2 tenants published**, `ho`, owner = maintainer, current 1.0.0, same `definition_hash` per id in both tenants;
  `resolve_step` of `document_ocr_fields` (long_chau, review bound) and `mcp_payroll_list_payroll_rows` (fptshop); malformed
  `required_fields` refused at bind (`review/required`).
- Factory regression (`test_s1*`, `test_dwf_*`, `test_workflow_golden*`, `test_workforce_seed*`, `test_seed_worker*`,
  `test_s2a_*`, 76 files) → **`1021 passed, 1 skipped`**. Generator + extraction neighbours (22 files) → **`612 passed`**.
  Ops/report/extract/contract/library/pack suites (35 files) → **`937 passed`**. No red.
- `ruff` clean on every changed `.py`; `secret-scan.sh` on all changed + new files **`BLOCK=0 WARN=0 INFO=0 CLEAN`**.

## Red-on-revert (probe applied, run, restored)
| Revert | Result |
|---|---|
| `compares_after_read` → always `False` | gen `2 failed` |
| `note_own_data` no-op | gen `2 failed` |
| phase guard removed (fires inside the leading read phase) | `test_s1d_gen::test_a_one_system_read_phase_gets_no_comparison` `1 failed` |
| `validate_extraction_result` ignores `review` | `7 failed` (ocr routing + OCR contract case) |
| extract op does not pass `review` | `1 failed` |
| report projection off in case runner | `2 failed` |
| drafts → HEAD | pilot mapping test `1 failed` |
| (in-test) duplicate flag on key view · template header missing a column · report row_count · no system comparison | each fails loud / recall misses D-48, D-49 |

## Autonomous decisions
- **Confidence is deterministic** (verified quote = 1.0, else 0.0): the platform has no OCR engine score in the workflow
  path and the model's self-score is not trusted (§0). With binary confidence "≥ 0.95" = "verified"; a future OCR text
  layer with per-token scores can multiply in at the same seam.
- Routing is a **result field** (`review.route`), not a branch: every pilot workflow already has the HR approval after the
  check; the author guards / degrades on `review.route` (authored, like S1d guards).
- `row_duplicate_flag` is row-level (both lines of a repeated key), separate from S1e's key-level `key_duplicate_count`.
- "Trùng với hệ thống" = `keyed_reconcile` with `compare_fields: []` (presence of the same key on the system).
- Report definitions produce **download artifacts** (run artifact in MinIO, link with access check) — no attachment, no mail.
- New MCP packs per server (`library-payroll`, `library-inside`), generic defs in the existing generic packs; no HR word in ids.

## Open questions (B)
- **OQ-S2a-1** C&B rule list ("danh mục thông tin cơ bản + rule", HRB-12) not supplied: the recall set uses a synthetic stand-in;
  re-measure on the anonymised real sample once DPIA (T-22 / OQ-7) is signed.
- **OQ-S2a-2** "Nghỉ xuyên suốt hay đứt quãng" (HR-08 TT3) is not expressible by `keyed_reconcile` on (type, date) — needs a
  date-range continuity capability; today it is the HR reviewer's call.
- **OQ-7** (unchanged, blocks real data): DPIA signer + chứng từ retention ≤ 30 days.

## New debt (orchestrator to ledger)
- **P1** MCP reads that return a MinIO ref (`payroll.list_payroll_rows.rows_ref`; same for `bapp`/`sharepoint`/`eho`…) cannot feed
  an interpreter TABLE input — no ref→table resolver at the step-input seam (`perf.table_transport` knows only its own Parquet refs).
  WF-HR-02's comparison cannot run end-to-end until it exists (mcp-enabler).
- **P1** An SSC attachment ref (PDF/image chứng từ) → DocumentEnvelope with an OCR text layer is not available to workflow steps
  (OCR exists only in KB ingest). `document_ocr_fields` is contract-tested on text; WF-HR-08 OCR ≥ 0.95 cannot be measured on images.
- **P2** `inside.list_employee_changes.items[].bhxh` is a nested object; `template_columns_select` (transform `select`) cannot reach
  `bhxh.insurance_no` — needs a flatten/derive path for nested MCP output.
- **P3** Detect ordering comparators refuse a blank-text cell (`""`) in a numeric column (fail loud); an Excel blank arrives as null so
  it is fine via `csv_io`, but a JSON source with `""` stops the check.
- **P3** `drafts/ams-w2-*` gained comparison parts (generator rule) — its author binds them.

## Integration requests
1. CI seeding (T-14 / T-22): `library-payroll`, `library-inside`, `library-report` (new) and `library-rules` 1.4.0,
   `library-reconcile` 1.2.0, `library-text` 1.1.0, `library-table` 1.2.0 — seed `--owner-sub` → `maintainer_cli trial` →
   seed `--maintainer-sub`, before any HR pack. Real data only after DPIA (OQ-7).
2. Spec §Tasks T-20/T-21: library + generator part ✅ (this slice); packs (finish overlays, intent, golden, triggers
   `ticket_poll` SSC / monthly schedule) and T-22 DPIA/RAI remain ⬜.

## Versions
No new dependency (pandas, jsonschema, psycopg, openpyxl as pinned); Context7 not used (no new library API) — `unverified`.
