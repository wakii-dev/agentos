# digital-worker-factory — Stage S2c (platform gaps of the HR pilots H4 / H6) — 2026-10-25

> Worktree `tmp/wt-factory-s2`, branch `feat/digital-worker-factory-s2` @ `494bc2fa` (+ uncommitted S2-H4/H6). Nothing
> committed. No kind. Harness: **Security/Governance** (R-14 tenant scope of a shared tool, fail-loud at load + lint) ·
> **Context** (period dates, nested fields, column → list, reviewed code table) · **Validation** (rule tables vetted offline,
> findings-only result file, unmapped code ⇒ person) · **Tool** (one new L2 definition, CBNV message).

## Result (exit gate)
- `pack_from_template.py --template ams=… --template hr=… --finish --check` → **rc 0** (15 drafts + 6 finished packs fresh).
- `pack_lint.py packs/hr-h4-payroll-data-control.json` → **0 findings**; `packs/hr-h6-social-insurance.json` → **`['rai']` only**.
- Goldens (shared fake engine): `wf_hr_02` (3), `wf_hr_08` (8, +1 new), `wf_hr_12` (3) **exit 0 in fptshop AND long_chau**
  (decision_strict 1.0, evidence 1.0, unapproved writes 0, pii 0); every `_broken` set **exits 1**.
- New tests `test_s2c_tenant_scope.py` (15) · `test_s2c_data.py` (18) · `test_s2c_generator.py` (8) → see §Tests.

## The 8 items (generic tier → applied to H4/H6)
| # | Gap (source) | Fix | Applied |
|---|---|---|---|
| 1 | SSC `search_tickets` had no tenant filter ⇒ an `ho_shared` ticket trigger polls ONE queue from both instances (H6 OQ-H6-2) | **Contract**: `ssc.search_tickets.company_code` (optional input, `"x-agentos-tenant-scope": true`; output `tickets[].company_code`; mock `fixture_by_argument: company_code`); `dwf_catalog` text; `mcp_ssc_search_tickets@1.1.0` (optional param, minor). **Query**: `ticket_query.named_arguments` — a tool without `jql`/`query` takes `name=value; name=value` (every name an input, no repeat/empty, required covered; plain value = legacy). **Refusal**: `pack_checks.check_tenant_scoped_triggers` (loader `_validate_document`, so lint) — in an `ho_shared` pack every tenant-scope input of a ticket trigger is a `${tenant.<name>}`; `check_ticket_triggers` builds the poll arguments at install (an untakeable query fails at install, not at the first poll); lint `check_tools` → finding `tenants` for an MCP STEP with an unscoped/literal scope input. | H6 `deployment.tenant_params` `ssc_company` FPTSHOP / LONGCHAU (synthetic stand-ins); WF-HR-08 **ticket trigger enabled** `category=bhxh; company_code=${tenant.ssc_company}` (180 s); input `ticket` (object) replaces `ticket_id`; `s01a` scoped too. |
| 2 | `relative_date` had no month format (`yyyy-MM` fell back to an ISO day silently) | `relative_date.PERIOD_FORMATS = {yyyy-MM, MM/yyyy}` + `is_known_format` (month arithmetic = existing `M±N`); kept OUT of `_ALLOWED_FORMATS` (recording day formats / FE `paramRules.DATE_FORMATS` unchanged). `pack_v2._check_schedule_inputs`: a schedule input descriptor must parse and name a renderable format (refused at load). | WF-HR-12 schedule `0 8 1 * *` Asia/Ho_Chi_Minh, `period = {relative: M-1, format: yyyy-MM}`. |
| 3 | Leave type read but not compared (OQ-H6-1) | Generator rule **`code_map`** (config): a comparison row whose condition says "sai loại" gets `table_lookup` right before its comparison. | Pack table `hr_leave_type_codes` 1.0.0 (SYNTHETIC: Om dau/Ốm đau→sick, Thai san/Thai sản→maternity); `s03c_code_map` (left_on `loai_nghi` / right_on `document_label`); `s03d_compare` compares `type`; guard `_join_status != 'left_only'` + degrade reason. Golden `h08_unmapped_leave_type_to_person` (SSC-MOCK-0106 "Duong suc"). |
| 4 | `select` could not reach nested MCP fields (S2a P2) | `transform._select`: a dotted source not a column → longest column prefix + `refs.walk_path` per row (empty cell / absent field = empty; non-object cell fails loud; values kept `object` dtype). | WF-HR-12 `s02_transform` + Số sổ BHXH (`bhxh.insurance_no`), Mức lương đóng BHXH (`bhxh.salary_basis`), Lý do biến động (`bhxh.reason`). |
| 5 | "nhắn CBNV" went to the run owner only (H6 P2) | Generator rule **`notify_audiences`** (config `{"CBNV": "mcp:long-chill.send_employee_message"}`): a notify row naming the audience also gets that part; the platform notify (HR) stays. New library pack **`library-long-chill`** `mcp_long_chill_send_employee_message@1.0.0` (L2 write, `run_step`). | WF-HR-08 `s06a_notify` (HR CC) + `s06b_send_employee_message` (employee = `fields.employee_id`, text names the ticket, no health data). Also lands in drafts WF-HR-07 / WF-HR-10 (H5/H7, regen only). |
| 6 | `employee_ids` typed by the user (H4 P2) | `refs.walk_path` **`*` segment**: `${step.rows.*.col}` = the column's DISTINCT NON-EMPTY values, first-seen order (a key set; nothing ⇒ `None` ⇒ required ref fails loud); list / frame / frame envelope; same `LIST_INDEX_PATCH` gate (pre-patch Temporal runs keep the legacy walk); `data_flow` types it `array`. All 3 resolvers (Temporal `workflow_resolve`, dev `executor`, `guard`). | H4 `s04a.employee_ids = ${s01_form_upload.rows.*.employee_id}`; run input `employee_ids` removed. |
| 7 | Result file carried every comparison bucket (H4 P2) | Generator rule `report_fold.finding_filter` (config): a fold source that is a whole comparison (`reconciled`) first goes through `row_rule_check` (author's checks name the finding bucket), the fold reads its `exceptions`. | H4 `s05a_findings` (`_match == match` ⇒ `trung_he_thong`), `s05b/c_fold`, `s05d_report`. Clean file ⇒ empty result file. |
| 8 | Rule-table rows not vetted before install (H4 P3) | Lint `check_rule_tables` (finding `rule_table`): a pack table bound to an input an op reads as `checks_table` folds through the run's own `fold_rule_rows`; check-id clash with the usage's const `checks` reported. | H4 clean. |

## Contracts / shapes
- `ssc.search_tickets.input_schema.properties.company_code`: `{type: string, minLength 1, maxLength 32, x-agentos-tenant-scope: true}` (optional); output ticket `company_code?: string`.
- Ticket trigger `query` (unchanged column/shape): either a plain value / JQL, or `name=value; name=value` for a tool without `jql`/`query`.
- `x-agentos-tenant-scope: true` on a tool input = "must be `${tenant.<name>}` in an `ho_shared` pack" (trigger: loader + lint; step: lint).
- `relative_date` descriptor `{relative: "M-1", format: "yyyy-MM" | "MM/yyyy"}` → `"2026-09"` / `"09/2026"`.
- `select` column `{field: "a.b.c", as}` — path into an object column `a`.
- `${s.rows.*.col}` → `list` (distinct non-empty) | `None`.
- WF-HR-08 input `ticket` (object, required; chat: `{"id": "…"}`), `bhxh_template` now **optional** (a ticket-started run has no file: s07/s08 skipped with the reason; HR re-runs with the template).
- Config keys added: `code_map`, `notify_audiences`, `report_fold.finding_filter`.

## Files
| File | Change |
|---|---|
| `services/runtime/triggers/ticket_query.py` | `named_arguments` + use in `build_poll_arguments` (**outside list, minimal**) |
| `services/runtime/workforce_seed/pack_checks.py` | `TENANT_SCOPE_KEY`, `scope_arguments`, `poll_arguments`, `tenant_scope_problem`, `check_tenant_scoped_triggers` (**outside list**) |
| `services/runtime/workforce_seed/loader.py` (499) | 4 lines in `_validate_document` (**outside list**) |
| `services/runtime/workforce_seed/pack_v2.py` | `_check_schedule_inputs` (**outside list**) |
| `services/runtime/relative_date.py` · `refs.py` · `operations/transform.py` · `workforce_seed/data_flow.py` | items 2 / 6 / 4 / 6 |
| `scripts/_pack_from_template_{flow,parts,build}.py`, `_config.json` | items 3, 5, 7 (re-read before edit; H4's `report_fold` intact) |
| `scripts/_pack_lint_workflow.py`, `scripts/pack_lint.py` | items 1 (step scope), 8 |
| `docs/specs/_tools/dwf_catalog.py` | SSC `search_tickets` text |
| `tools/mcp_mock/fixtures/ssc.json` | `company_code`, overrides FPTSHOP/LONGCHAU, `get_ticket` SSC-MOCK-0106 (text edits; H6's lines kept) |
| `tools/mcp_mock/fixtures/inside.json` | `NV-MOCK-0106` leave |
| `packs/library-ssc.json` (1.1.0), **new** `packs/library-long-chill.json` | definitions (**outside list, needed by items 1/5**) |
| `packs/authoring/hr-h4-*.json`, `hr-h6-*.json`; `packs/hr-h4/h6-*.json`, `packs/drafts/**`, gen-mapping report | overlays + regen |
| `fixtures/workflow_golden/wf_hr_{02,08,12}{,_broken}.jsonl` | inputs to the new contracts, renamed step ids, re-pinned to observed outputs (both tenants equal), +1 case, `long-chill` mock |
| `services/tests/test_s2c_{tenant_scope,data,generator}.py` | **new** (41 tests) |
| `test_s2_h4_pack.py`, `test_s2_h6_pack.py`, `test_s2_h6_golden.py`, `test_s2a_library_defs.py`, `test_s2b_gen.py`, `test_dwf_s1_library_defs.py` | pinned ids / the one L2 write / deployment / SSC-MOCK-0106 doc / optional optional-param rule |

## Tests (PG :5434, mutex, `-n 0`)
- `test_s2c_tenant_scope.py` 15 · `test_s2c_data.py` 18 · `test_s2c_generator.py` 8 = **41 new**, all green (PG test: real seed +
  publish + `poll_once` per instance with the real SSC mock contract ⇒ fptshop spawns only SSC-MOCK-0101, long_chau only
  0104/0106; every run in its own tenant; poll args `company_code` FPTSHOP / LONGCHAU).
- S2 set (`test_s2c_*`, `test_s2_h4_*`, `test_s2_h6_*`, `test_s2a_library_defs`, `test_s2b_gen`, `test_dwf_s1_library_defs`) →
  **`144 passed in 35.32s`**.
- Regression (121 files: every `test_s1*`, `test_s2*`, `test_dwf_*`, `test_workflow_golden*`, `test_mcp_mock*`,
  `test_workforce_seed*`, `test_seed_worker*`, `test_op_family` + every test touching relative_date / select / walk_path /
  ticket_query / recording params) → **`7 failed, 1975 passed, 1 skipped`**; 6 = deliberate pins (library dir += long-chill,
  WF-HR-02/08 kinds, H6 servers L0-only, S2b continuity shapes — "sai loại" now also adds the code lookup) **updated → green**;
  1 **pre-existing**: `test_v2_setup_recording_contracts::test_v2_columns_and_params_exact_envelopes` red identically on a
  clean detached worktree at `494bc2fa` (removed).
- ruff clean; `secret-scan.sh` on every touched/new file **BLOCK=0 WARN=0 INFO=0 CLEAN**; sizes within budget (loader 499,
  transform 424, pack_v2 466, flow 428).

## Red-on-revert (probe applied, `test_s2c_*` run, restored)
| Revert | Result |
|---|---|
| `ticket_query.named_arguments` → always plain | 13 failed |
| `check_tenant_scoped_triggers` → no-op | 1 failed (`test_a_tenant_ref_elsewhere_does_not_scope_the_company`) |
| lint step tenant scope off | 1 failed |
| `PERIOD_FORMATS` not renderable | 13 failed (WF-HR-12 schedule refused at load) |
| `_check_schedule_inputs` off | 2 failed |
| dotted `select` off | 2 failed |
| `*` projection off | 5 failed |
| generator `code_map` / `notify_audiences` / `finding_filter` off (code) | 1 failed each + `--finish --check` **rc 2** each |
| lint `check_rule_tables` off | 1 failed |
All restored → `--finish --check` rc 0, 41 passed.

## Autonomous decisions
- Tenant filter OPTIONAL in the tool contract (+ minor definition 1.1.0): a required input would be a breaking change ⇒ new skill id (R-20); the shared-pack rule enforces it where it matters. Single-tenant packs may pass a literal.
- `*` projection = distinct non-empty values (a filter key set); faithful row-wise projection is not offered (no use yet).
- Codes FPTSHOP / LONGCHAU, leave-code rows and the monthly day (`0 8 1 * *`) are synthetic/assumed — OQs below.
- `bhxh_template` optional: a ticket trigger passes only `ticket`; the file step is skipped with a reason instead of the trigger refusing every run.
- The finding filter applies only inside a report fold (a findings file); WF-HR-08's comparison report keeps every bucket.

## Open questions (B)
- **OQ-S2c-1** Real SSC company codes per tenant (replace `tenant_params.ssc_company`), and whether SSC filters by company at all (else the server must honour `X-AgentOS-Tenant`).
- **OQ-S2c-2** Long Chill is the Long Châu employee app (catalog tenant hint `long_chau`): what channel messages a **FPT Shop** CBNV? Today the fptshop instance also calls long-chill.
- **OQ-S2c-3** Which day of the month WF-HR-12 runs (template: "Lịch hằng tháng"); per-region runs (OQ-H6-4) still open.
- **OQ-H6-1** (narrowed) HR confirms the real label → code list of `hr_leave_type_codes`.

## New debt (orchestrator to ledger)
- **P2** A ticket-started workflow cannot get a static per-tenant FILE (the BHXH template) — needs tenant masterdata files (not a run input).
- **P2** CBNV message text is one generic sentence; per-outcome templates (sai / bổ sung / đã xử lý) need a message table lookup.
- **P3** Tenant-scope check for MCP STEPS is lint-only (the loader sees steps after `instance_view` binding).
- **P3** WF-HR-12 has no file step for its template (H6 P2, still open).

## Versions
No new dependency (pandas, jsonschema, dateutil as pinned); Context7 not used (no new library API) — `unverified`.
