# digital-worker-factory — Stage 3 H1 "Dữ liệu tuyển dụng (TA)" (WF-HR-01, WF-HR-03, WF-HR-15) — 2026-10-25

> Owner KhoiPD@fpt.com · worktree `tmp/wt-factory-lib`, branch `feat/digital-worker-factory-lib` · **not committed** · no kind.
> Harness: **Tool** (library definitions only, every tool a READ L0) · **Security** (no candidate data shipped, tenant-scoped SSC reads, no model call) · **Governance** (held workflows `deploy:false`, the deployed one requested `tested`, signed RAI record) · **Validation** (golden + broken set on the shared fake engine).

## Result
| Workflow | Steps | Deployed | Status | What is missing |
|---|---|---|---|---|
| WF-HR-01 Tuyển dụng (gom nguồn ứng viên) | 7 (SharePoint, Bapp, OCR CV, chuẩn hoá, trùng, HR duyệt, ghi kho) | **no** (`deploy:false`) | — | (a) HR has not chosen the candidate pool ("nơi lưu trữ chung — HR/IT chọn") ⇒ `dataset_store` config (dataset, natural key, business date) would be invented; (b) **generator structure** (IR-1): no reader between the SharePoint/Bapp `rows_ref` and the table steps, no union of the 2 sources, no `document_text_extract` before `document_ocr_fields` on `cv_file_refs`; (c) Google Sheet / Job website have no tool (reviewed binding note); (d) no DPIA for CV/contact data |
| WF-HR-03 Báo cáo nguồn + blacklist | 4 (pool read, blacklist match, báo cáo, TA duyệt) | **no** (`deploy:false`) | — | pool dataset does not exist (written by WF-HR-01); Iviec has no MCP; blacklist source / criteria / legal basis not stated (template "Nên họp", risk #23 discrimination) ⇒ the `reference` table would be invented |
| WF-HR-15 Headcount + SLA tuyển dụng | 4 (SSC resignation search, get_ticket per ticket, SSC recruitment search, Inside headcount) | yes, both tenants | **`tested`** (not published) | **generator structure** (IR-2): rows TT2 (phân loại thay thế/tuyển mới + cảnh báo trùng), TT3 (SLA) and TT4 (báo cáo) became only their MCP reads — no classification, SLA check, report or TA confirmation step; SLA undefined in the template; headcount source / "BO" undefined |

## Gates (real output)
- `pack_from_template.py --template ams=… --template hr=… --check` → **rc=0** (run after the `config` key landed; read-only).
- `pack_lint.py packs/hr-h1-recruitment-data.json --json` → **`ok: true`, `findings: []`** (RAI record signed, see below).
- Goldens on the shared fake engine: `wf_hr_15.jsonl` **exit 0 in fptshop AND long_chau** (decision_strict 1.0, evidence 1.0, unapproved_writes 0, pii 0); `wf_hr_15_broken.jsonl` **exit 1**.
- PG :5434 (mutex, `-n 0`): `seed_worker_pack --pack hr-h1-recruitment-data` installs `wf_hr_15` as `tested` in both tenants, held workflows NOT installed; publish refused `mcp_credential` → owner `hr.lead` binds 4 usages → published (gate mechanics; CI seeding leaves it `tested`).
- `services/tests/test_s3_h1_pack.py` → **`10 passed in 9.30s`**.
- ruff clean · `legacy_name_gate` rc 0 · `secret-scan.sh` on all 6 files `BLOCK=0 WARN=0 INFO=0 CLEAN`.

## Red-on-revert (overlay mutated → stem rebuilt in scratch → tests → restored; finished pack byte-identical after restore)
| Revert | Result |
|---|---|
| `company_code = ${tenant.ssc_company}` removed | 2 failed (`lints_with_zero_findings` — tenant-scope lint, `each_tenant_reads_only_its_own_ssc_tickets`) |
| status `tested` → `published` | 1 failed (`read_only_held_tested…`) |
| `for_each` on s02 removed (first ticket only) | 2 failed (golden fptshop + long_chau) |
| WF-HR-03 deployed (overlay entry removed) | `FinishError: author marker(s) left` (fail loud) |

## Files
| File | Change |
|---|---|
| `services/runtime/workforce_seed/packs/authoring/hr-h1-recruitment-data.json` | **new** overlay |
| `services/runtime/workforce_seed/packs/hr-h1-recruitment-data.json` | **new**, finish of MY stem only (in-process `build_all` + `finish` + `widen_contracts` + `check_markers` for this stem; draft untouched — `--finish` was NOT run) |
| `services/tests/fixtures/workflow_golden/wf_hr_15{,_broken}.jsonl` | **new** synthetic goldens |
| `services/tests/test_s3_h1_pack.py` | **new**, 10 tests (reproducibility is stem-scoped so other stems' in-progress overlays cannot redden it) |
| `docs/governance/rai/hr-h1-recruitment-data.json` | **new** RAI record, khoipd, 2026-10-25, scoped to `wf_hr_15` only; deploying WF-HR-01/03 needs a new revision |

## Contracts / shapes (wf_hr_15)
- Inputs: `since` (string, ISO 8601 date-time pattern, required) → both `updated_since`; `org_unit` (string ≤128, required); `as_of` (string `YYYY-MM-DD`, required).
- `s01_search_tickets` `{category: "resignation", company_code: ${tenant.ssc_company}, updated_since}` → `tickets[]` · `s02_get_ticket` `for_each over s01.tickets as ticket (max 50)`, `ticket_id = ${ticket.id}` → `{count, succeeded, failed, skipped, items[{fields, attachments}], report}` · `s03_search_tickets` `{category: "recruitment", …}` · `s04_get_headcount` `{org_unit, as_of}` → `{org_unit, headcount, by_position[{position, count}]}`.
- `deployment.tenant_params`: `fptshop.ssc_company = FPTSHOP`, `long_chau.ssc_company = LONGCHAU` (synthetic stand-ins, same as H6 / OQ-H6-2).
- Owner `hr.lead`; approver `hr.approver` reserved (no approval step exists yet); `data_classes` `[ticket, ticket_content, employee_identifier]`; trigger `chat` only.
- Intent (8 vi / 4 negatives) is about headcount / resignation + recruitment tickets / SLA; the negatives name H1-01 (gom ứng viên), H2 (chấm CV), H6 (BHXH), H4 (lương).

## Integration requests (shared files — not edited by me)
1. **IR-1 generator materialise** (`scripts/_pack_from_template_flow.py::ref_output`, `_parts.py::_materialise`): (a) `ref_output` returns only the FIRST kind (`table` for `rows_ref`) though export_candidates / list_rows also return `cv_file_refs` (document); queue every ref kind the read outputs; (b) the pending ref is dropped when the next part does not consume it (s02 OCR consumes a document, s03 normalize a table) — keep it until a consumer of that kind; (c) two consecutive MCP row sources in one row (WF-HR-01#1.1/1.2) need one reader each + a `table_union` before the first table consumer; (d) a document consumer needs `document_text_extract` (+ `for_each` per CV). Test: WF-HR-01 draft must contain `*_read_rows` ×2, a union, `*_read_text` before `s02_extractor`.
2. **IR-2 generator: a logic row bound to a READ** (WF-HR-15#2 detect, #3 sentinel, #4 report): today the row becomes the read only, so the step titles promise classification/SLA/report that no step does. Rule: such a row gets the read AND its logic part (SLA: `row_rule_check` on `status`/`sla_due` vs run time; report: `grouped_summary_report`), or the logic part as "cần skill mới"; classification "thay thế/tuyển mới" + match to resignation tickets needs a definition (no ticket field carries it on the mock). Also: template HITL "TA xác nhận ticket bị đánh dấu trùng/quá SLA" has no Bước row ⇒ no approval step.
3. **IR-3 mock `tools/mcp_mock/fixtures/ssc.json`**: `search_tickets` keys overrides by `company_code` only, so the resignation and recruitment searches both return the BHXH tickets. Add per-(company_code, category) fixtures so WF-HR-15's golden can pin ticket content per tenant.
4. **IR-4 `services/runtime/data_classes.py`**: no class for aggregate headcount (business); I declared none for it.
5. **IR-5 effective level**: `worker.delegation_level` 3 comes from the template (WF-HR-01 writes the pool) although the deployed workflow is L0 only ⇒ the RAI item is required; derive the effective level from the deployed steps (P3).
6. **DPIA (`docs/governance/dpia/hr-pilot-2026-10.md`, please add)**: H1 deploys only WF-HR-15 — SSC ticket metadata, resignation ticket fields (incl. reason) and aggregate headcount, read-only, no model call, no candidate data. WF-HR-01/03 (CV, họ tên, email, SĐT, blacklist) are NOT covered and must not deploy before a DPIA extension.
7. Spec §Tasks Stage 3: H1 ✅ offline gates for `wf_hr_15` (tested); WF-HR-01/03 ❌ held (reasons above).

## Open questions (B / HR)
- **OQ-H1-1** Candidate pool: which store (AgentOS dataset vs an HR system), natural key (email_normalized?), retention.
- **OQ-H1-2** Blacklist: source, criteria, legal basis, who maintains it — or drop it (discrimination risk).
- **OQ-H1-3** SLA tuyển dụng definition (per position/level?); headcount source of truth; meaning of "BO".
- **OQ-H1-4** Real SSC fields linking a "tuyển thay thế" ticket to the resignation ticket it replaces.

## New debt (orchestrator to ledger)
- **P2** `s02_get_ticket` reads every field of each resignation ticket (incl. reason) — narrow to the fields the classification needs once it exists (minimisation).
- **P3** WF-HR-15 "realtime" trigger: only chat today; a ticket trigger needs the IR-2 steps first (nothing to act on).
- **P3** WF-HR-15 golden has one live case: the mock gives no second mode for these tools (IR-3).

## Versions
No new dependency; Context7 not used (no library API) — `unverified`.
