# digital-worker-factory — Stage 2 H6 "QHLĐ – BHXH" (WF-HR-08, WF-HR-12) — 2026-10-25

> Worktree `tmp/wt-factory-s2`, branch `feat/digital-worker-factory-s2` @ `494bc2fa`. Nothing committed. No kind.
> Harness: **Tool** (only library definitions, every MCP tool a READ) · **Validation** (OCR fields grounded, deterministic
> confidence, 0.95 threshold in the definition, interval continuity, keyed comparison) · **Security** (minimal fields,
> extract op redaction fail-closed, tenant-scoped refs) · **Governance** (below threshold ⇒ person; BHXH file only after a
> verified continuous match, then HR approval; HR submits outside AgentOS, R-11).

## Result (gates)
- `pack_from_template.py --template ams=… --template hr=… --check` → **rc 0** (finished pack = draft + overlay).
- `pack_lint.py packs/hr-h6-social-insurance.json --json` → findings **`['rai']` only** (L3, health data: A signs).
- Goldens on the shared fake engine: `wf_hr_08` (7 cases) and `wf_hr_12` (3 cases) **pass in fptshop AND long_chau**
  (decision_strict 1.0, evidence 1.0, unapproved writes 0, pii 0); each `_broken` set **exits 1**.
- PG :5434: seed installs both workflows in both tenants as `tested`; publish refused `mcp_credential` → bind → `published`
  (`wf_hr_08` 3 MCP usages, `wf_hr_12` 1).
- Tests: `test_s2_h6_golden.py` + `test_s2_h6_pack.py` → **`22 passed in 14.77s`**.

## Files
| File | Change |
|---|---|
| `services/runtime/workforce_seed/packs/authoring/hr-h6-social-insurance.json` | **new** overlay (authored values only) |
| `services/runtime/workforce_seed/packs/hr-h6-social-insurance.json` | **new**, written by `--finish` |
| `services/tests/fixtures/workflow_golden/wf_hr_{08,12}{,_broken}.jsonl` | **new** synthetic goldens |
| `services/tests/test_s2_h6_golden.py`, `test_s2_h6_pack.py` | **new** tests |
| `tools/mcp_mock/fixtures/ssc.json` (+7) | `get_ticket` `fixture_by_argument: ticket_id`, overrides SSC-MOCK-0101..0105 (synthetic BHXH tickets) + `_comment_bhxh` |
| `tools/mcp_mock/fixtures/inside.json` (+10) | `list_leave_records` by `employee_id` (NV-MOCK-0101..0104: continuous / broken / none / maternity); `list_employee_changes` by `period` (`2026-09`: 4 lines, 2 incomplete) |
| `services/tests/_golden_fake_engine.py` (486→494, **shared**, please review) | generic: `GoldenMocks.run(..., tenant=)` renders tenant-scoped refs like the hub's `X-AgentOS-Tenant`; `GoldenEngine(extra=)` + run tenant passed to the interpreter `extra` (`tenant_id`, e.g. `template_files`). Default behaviour unchanged for every AMS golden (regression green) |

Generator: **not edited** by H6 (structure is generator's). H4 edited the generator + `library-rules` concurrently; my draft
only changed `row_rule_check` 1.0.0 → 1.1.0 from that (goldens green on it).

## WF-HR-08 (chứng từ chế độ BHXH) — data flow
`ticket_id` (chat/run input) → `s01a search_tickets` (guard `queue_since`, optional advanced input) → `s01b get_ticket` →
`s02a document_text_extract` (text layer; scan ⇒ OCR on the self-hosted vision tier) → `s02b document_ocr_fields`
fields `ho_ten, loai_nghi, tu_ngay(date), den_ngay(date)`, all required → guard `review.route == 'auto'` (degrade reason when
skipped) on `s03a list_leave_records(employee_id = ticket.fields.employee_id, from/to = extracted dates)` → `s03b
interval_continuity(keys [], from/to)` (also skipped when Inside returns no leave) → `s03c keyed_reconcile(left = [chứng từ
period], right = leaves, keys [from,to], compare [])` → `s04 table_report_file` → `s05` HR approval (`hr.approver`) → `s06`
notify → `s07 template_report_fill` (template = run input `bhxh_template` (file), sheet `Danh sach`) guarded on
`route auto ∧ continuity.0.continuous ∧ reconciled.0._match == 'match'` (degrade when skipped) → `s08` HR approval, same guard.

Golden cases (synthetic chứng từ generated in-test: 4 PDFs with text layer + 1 PNG scan; vision + extraction gateway doubled
deterministically, the REAL read_ref / extract / continuity / reconcile / report ops run):
match + file · broken leave on Inside (gap 1 day ⇒ degraded, no file) · absent on Inside (missing_right) · maternity scan via
OCR (1 vision call, page image under `tenants/<t>/workflow-ocr/`) · end date missing on the document ⇒ `below [den_ngay]`,
`route human`, no Inside read · queue scan + match · HR rejects ⇒ no file.

## WF-HR-12 (tăng/giảm BHXH)
`period` → `s01 list_employee_changes` → `s02 template_columns_select` (Mã NV, Họ và tên, Chức danh, Đơn vị, Loại biến động,
Ngày hiệu lực, Ngày hết hạn HĐ) → `s03 row_rule_check` (`thieu_ho_ten`, `thieu_ngay_hieu_luc`, `tang_moi_thieu_han_hd`) →
`s04` HR approval. Golden: 2026-09 flags NV-MOCK-0202 (no contract end) + NV-MOCK-0204 (no name); 2026-10 clean; rejected.

## Red-on-revert (probe applied, golden file run, restored → 12 passed)
| Revert | Result |
|---|---|
| fake engine: mock call without tenant (refs keep `{tenant}`) | `6 failed, 6 passed` |
| fake engine: no `tenant_id` in interpreter extra | `6 failed, 6 passed` |
| pack: `s07`/`s08` guard only `route == 'auto'` (no continuity/match) | `5 failed, 7 passed` |
| (in-test) `required_fields` without `den_ngay` | golden exit 1, person-route case red |

## Regression
Factory suites (`test_s1*`, `test_s2a*`, `test_s2b*`, `test_s2_h6*`, `test_dwf_*`, `test_workflow_golden*`, `test_mcp_mock*`,
`test_workforce_seed*`, `test_seed_worker*`, 90 files) → **`1438 passed, 1 skipped, 4 failed`**. The 4 are NOT net-new defects
of H6 logic:
- `test_s1d_finish::{test_every_pilot_has_an_overlay…, test_the_shipped_finished_packs_are_a_fresh_finish}` — the pinned
  `PILOTS` tuple lists only the 4 AMS overlays; any new overlay (H4's and mine) makes it red. **Integration request below.**
- `test_s2a_library_defs::{…need_no_new_definition, …published_in_both_tenants}` — from H4's concurrent change (`table_union`
  part in WF-HR-02, `row_rule_check` 1.1.0 ⇒ 22 rows ≠ 20). Not touched by H6.
`ruff` clean; `secret-scan.sh` on all touched/new files `BLOCK=0 WARN=0 INFO=0 CLEAN`; sizes within budget.

## Integration requests
1. `services/tests/test_s1d_finish.py:29` `PILOTS` += `"hr-h4-payroll-data-control", "hr-h6-social-insurance"` (once H4 lands).
2. CI seeding order: libraries (S2a/S2b) → `hr-h6-social-insurance` (owner binds ssc + inside credentials, then publish).
3. Spec §Tasks T-20/T-21: H6 pack ✅ (offline gates); real E2E on kind + T-22 DPIA/RAI ⬜.

## Autonomous decisions
- **Chat/run trigger only.** A ticket trigger on an `ho_shared` pack must bind a per-tenant query (`tenant_params`), but
  `ssc.search_tickets` only takes the `category` enum ⇒ both tenants would poll the same SSC queue (double runs). One run per
  ticket (`ticket_id`); the generated `s01a` queue read runs only when `queue_since` is given.
- **WF-HR-12 has no schedule** although the template says "Lịch hằng tháng": `relative_date` has no month format (`yyyy-MM`
  falls back to an ISO day silently, the mock pattern then refuses). Not patched (format list is mirrored by FE
  `paramRules.ts` and recording checks — a platform change).
- **Loại chế độ is read and shown, not compared**: the chứng từ says "ốm đau / thai sản", Inside has codes `sick/maternity`;
  grounding forbids the model emitting a code the document does not print, and no structure step maps label → code.
- File names static (`doi-chieu-chung-tu-bhxh.xlsx`, `ho-so-che-do-bhxh.xlsx`): a `${…}` inside a definition param is not
  resolved per run (observed literal `${ticket_id}` in the report filename).
- Approver `hr.approver` (realm role exists; stand-in for "HR QHLĐ"). Owner `khoipd` (as W7).

## Open questions (B)
- **OQ-H6-1** Map chứng từ chế độ text → Inside leave codes (table + lookup step = generator rule) so "đúng loại nghỉ" is checked.
- **OQ-H6-2** SSC ticket → tenant: does SSC filter by company (`X-AgentOS-Tenant` / a param)? Needed for the ticket trigger.
- **OQ-H6-3** Real SSC field holding the employee id (`fields.employee_id` is the mock's); real BHXH template sheet + header.
- **OQ-H6-4** "Mỗi vùng (6 vùng)" — `list_employee_changes` has no region parameter; per-region runs need one.
- **OQ-7** (unchanged) DPIA before any real chứng từ.

## New debt (orchestrator to ledger)
- **P2** `select` cannot reach nested MCP fields (`bhxh.insurance_no`, `salary_basis`, `reason`) — the BHXH template lacks
  số sổ BHXH / mức lương until a flatten path exists (S2a P2, still open; WF-HR-12 uses top-level columns only).
- **P2** `select` / checks on an OPTIONAL MCP output field (`contract_end_date`) fail loud when no row of the month carries it
  (frame has no such column) — needs output-schema-shaped frames.
- **P2** `relative_date` has no `yyyy-MM` ⇒ no monthly "previous period" schedule input (silently falls back to ISO date).
- **P2** `notify_send` recipients are static rows: the template's "nhắn CBNV" (per-ticket requester) is not expressible; the
  message goes to the run owner (HR).
- **P2** No per-run file step for WF-HR-12 TT2 ("File template tăng/giảm"): a transform row whose evidence is a file gets no
  report part (generator rule candidate).
- **P3** Generated `s01a search_tickets` duplicates a per-ticket run (row "Lấy ticket + chứng từ" ⇒ search + get).
- **P3** A `${…}` in a definition param value (report `filename`) is not resolved per run (literal in the artifact name).
- **P3** Guards see only the FIRST reconcile row (`reconciled.0._match`); an extra Inside leave after a match is not seen by
  the file guard (no count/aggregate in guard language).
- **P3** No-attachment ticket ("không có chứng từ → bổ sung") is not a golden case: `read_ref` on an empty list path untested here.

## Versions
No new dependency (pymupdf 1.28.2, openpyxl, pandas as pinned); Context7 not used (no new library API) — `unverified`.
The golden jsonl were produced by a scratch generator (pinned observed outputs), kept outside the repo.
