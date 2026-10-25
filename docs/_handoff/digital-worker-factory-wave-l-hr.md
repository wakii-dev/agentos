# digital-worker-factory — Wave L, slice WL-hr (HR H1/H2/H5/H7/H8 library) — 2026-10-25

> Worktree `tmp/wt-factory-lib`, branch `feat/digital-worker-factory-lib` @ `5e5d95cb`. Nothing committed. No kind.
> Harness: **Tool** (24 generic definitions, one capability each) · **Validation** (every definition trialled before
> `mark_tested`: MCP on the mock contract, generic on a shipped deterministic case; every number is a fixed formula —
> template "không để LLM tính") · **Governance** (writes L3, catalog-gated ⇒ an approval of the same workflow first;
> CV scoring = decision SUPPORT, never a reject) · **Security** (no generic definition calls a model; scorer keeps only
> declared evidence columns; bias evaluator returns aggregates only).

## Result
- HR drafts (H1/H2/H5/H7/H8, regenerated **in memory** with `pack_from_template.generate`, not written):
  **cần skill mới 40 → 14**, mapped steps **14 → 42**. The 14 left are all declared (table below).
- 24 definitions, all `1.0.0`, `ho_shared [fptshop, long_chau]`, no owner; `pack_lint` **0 findings** on all 8 packs.
- PG (:5434): 8 packs seeded `--owner-sub` → `maintainer_cli trial` per pack rc 0 → `tested` → seeded
  `--maintainer-sub` → **24 × 2 tenants published**, `ho`, same `definition_hash` per id in both tenants.

## Definitions
| Pack (version) | id | kind / level | key(s) |
|---|---|---|---|
| `library-sharepoint` (**new** 1.0.0) | `mcp_sharepoint_list_rows` (site, list, since) | fetch L0 | `mcp:sharepoint.list_rows` |
| `library-bapp` (**new**) | `mcp_bapp_export_candidates` (since) | fetch L0 | `mcp:bapp.export_candidates` |
| `library-inside` 1.0.0 → **1.1.0** | `mcp_inside_get_headcount`, `_get_employee_relations`, `_get_dependents`, `_fetch_report` | fetch L0 | `mcp:inside.<tool>` |
| | `mcp_inside_attach_contract`, `mcp_inside_import_dependents` | tool_call **L3** | |
| `library-econtract` (**new**) | `mcp_econtract_create_contract`, `_submit_contract_signing` | tool_call **L3** | `mcp:econtract.<tool>` |
| | `mcp_econtract_list_signing_status` (period), `_get_signed_file` | fetch L0 | |
| `library-eho` (**new**) | `mcp_eho_upload_content` | tool_call **L3** | `mcp:eho.upload_content` |
| `library-long-chill` 1.0.0 → **1.1.0** | `mcp_long_chill_list_uploads` | fetch L0 | `mcp:long-chill.list_uploads` |
| `library-survey-tool` (**new**, PLANNED) | `mcp_survey_tool_list_responses` (campaign_id) | fetch L0 | `mcp:survey-tool.list_responses` |
| `library-hr` (**new**, generic) | `contact_fields_normalize` | transform | `transform:chuẩn hoá email, sđt` |
| | `reference_list_match` | detect | `detect:cảnh báo trùng +` |
| | `grouped_summary_report` | report | `report:báo cáo tình trạng` / `…luân chuyển` / `…nghỉ việc` |
| | `rule_partition` | detect | `transform:lọc theo rule`, `detect:phân loại lý do` |
| | `grouped_rate` | transform | `transform:tính tần suất, tỷ` |
| | `group_size_check` | detect | `mapping:lập ds người đánh` |
| | `grouped_weighted_score` | transform | `transform:tổng hợp điểm theo` |
| | `criteria_evidence_score` (**H2, high risk**) | evaluator | `evaluator:chấm điểm cv theo` |
| | `group_pass_rate` (bias) | evaluator | `evaluator:đo tỷ lệ đạt theo nhóm` (not in the template — reserved for authors) |

MCP entries follow the T-0c shape (generated from `tools/mcp_mock/fixtures` by a scratch script, not tracked).
Alternative branches of an `anyOf` tool are bound once: SharePoint = `list` (not `file_path`), eContract status =
`period` (not `contract_id`).

## Contracts / shapes (generic, `library-hr`; cases in `packs/trials/library-hr.json`)
- `contact_fields_normalize(rows; email_column, phone_column)` → `rows_normalized` = input + `email_normalized`,
  `email_valid`, `phone_normalized`, `phone_valid` (normalised = trim+lower / digits with `84…`→`0…`; **null when
  invalid — never guessed**; source columns untouched; working columns nulled) · `contact_errors` = rows with
  `check_id` `email_khong_hop_le` / `sdt_khong_hop_le` + reason.
- `reference_list_match(rows, reference; keys, finding, reason?)` → `matches` = rows whose key is in the list,
  `_in_reference` (= repeats), `check_id = finding`, severity warn. **Exact** key match (normalise upstream).
- `grouped_summary_report(rows; group_by, aggregations[{field, func, as}], filename)` → `summary` (one row/group) +
  `report` (download xlsx, no attachment).
- `rule_partition(rows, rules?; checks)` → `matched` (rows any rule fires, `check_id`/`reason` joined `; `) +
  `unmatched` (rows no blocking rule fires). Rule table rows = `_rule_rows` shape (pack table, Portal-editable).
- `grouped_rate(events, base; group_by, denominator_field)` → `rates` = base ⟗ event counts (**outer**: no group
  lost), `events` (0 if none), `rate` = events/denominator (null if denominator missing or ≤ 0).
- `group_size_check(rows; keys, min_count, max_count)` → `group_counts` (`members`) + `out_of_range`
  (`it_hon_toi_thieu` / `nhieu_hon_toi_da`).
- `grouped_weighted_score(rows, weights; keys, weight_key, value_field)` → `scores` (`weighted_sum`, `weight_total`,
  `answers`, `score` = Σ(v·w)/Σw) + `missing_weight` (type without weight, `thieu_trong_so` — never silently 0).
- `criteria_evidence_score(candidates; candidate_key, evidence_columns, criteria)` → `scores` = **every** record, only
  `evidence_columns` + `criteria_met` (ids), `criteria_reasons`, `criteria_met_count`; **no decision / reject /
  cut-off column, left join only** · `duplicate_candidates` (`ho_so_trung_khoa`).
- `group_pass_rate(results; group_column, outcome_column)` → `pass_rates` (`<group>, candidates, passed, pass_rate,
  impact_ratio, four_fifths_ok` — aggregates only) + `adverse_impact` (`duoi_nguong_4_5`); **0.8 is in the definition**
  (a usage cannot pass a threshold: unknown param refused).
- Survey contract (catalog `PLANNED_SERVERS`, fixture `survey-tool.json`): `list_responses(campaign_id, since?)` →
  `{rows_ref: minio://…/tenants/{tenant}/mcp/survey-tool/…, count, pending[{respondent_id, ratee_id}]}`; modes
  `default`, `__all_done__`.

## Still "cần skill mới" (14) — declared
| Key (rows) | Why / what closes it |
|---|---|
| `extractor:ocr cv dạng ảnh` (HR-01#2, HR-04#2) | = `document_ocr_fields` (review 0.95) → **IR-1** alias |
| `detect:phát hiện ứng viên` (HR-01#4) | = `row_duplicate_flag` (on `email_normalized`) → **IR-1** |
| `report:đề xuất shortlist` (HR-04#4), `report:xuất báo cáo kết` (HR-06#11), `report:xuất ds hợp lệ/không` (HR-10#3) | = `table_report_file` (all rows; shortlist = every candidate + scores, HR picks) → **IR-1** |
| `transform:lập ds theo template` (HR-07#2) | = `template_columns_select` → **IR-1** |
| `transform:trộn nội dung cá` (HR-11#2) | = `column_derive` (usage writes the merge expression; missing fields caught by `row_rule_check` first) → **IR-1** |
| `dataset_sink:ghi ứng viên vào` (HR-01#6), `dataset_source:lấy dữ liệu nguồn` (HR-03#1), `fetch:lấy cv + jd` (HR-04#1), `dataset_sink:xuất ds luân chuyển` (HR-13#5) | platform activities (`dataset_store` / `dataset_read`, candidate pool = AgentOS) — no library definition can carry them → **IR-2** |
| `fetch:thu kết quả survey` (HR-06#8) | survey system not named: contract ready (`mcp_survey_tool_list_responses`) → **OQ-WLhr-1** |
| `narrative:hướng dẫn cbnv dùng` (HR-05#1) | KB chat / FPT Chat answer = a guarded conversational surface (§4.5), not a workflow LLM step; a `text_draft` usage would send unverified text to employees with no approval → **OQ-WLhr-2** |

## Files
| File | Change |
|---|---|
| `services/runtime/workforce_seed/packs/library-{sharepoint,bapp,econtract,eho,survey-tool,hr}.json` | **new** packs |
| `services/runtime/workforce_seed/packs/library-inside.json` (1.1.0, +6), `library-long-chill.json` (1.1.0, +1) | extended, earlier entries byte-identical |
| `services/runtime/workforce_seed/packs/trials/library-hr.json` | **new** — 9 contract cases (synthetic) |
| `tools/mcp_mock/fixtures/survey-tool.json` | **new** planned contract |
| `docs/specs/_tools/dwf_catalog.py` | + `survey-tool` server (my family) + `PLANNED_SERVERS` |
| `services/tests/test_wl_hr_library_defs.py` | **new**, 39 tests (442 LOC) |

**Outside my list (minimal, please review):** `infra/helm/agentos-mcp-gateway/values-local.yaml` (+6: `survey-tool`
target — `test_mcp_mock_catalog::test_the_gateway_registers_every_mock_server` requires one per fixture).

## Tests (PG :5434, mutex, `-n 0`)
- `test_wl_hr_library_defs.py` → **`39 passed in 14.76s`** (shape/keys · 15 MCP contracts · 9 generic cases ·
  writes gated · planned survey · 4 fail-loud gates · 6 high-risk scorer/bias · pilot mapping · PG publish).
- Neighbours `test_mcp_mock_*`, `test_dwf_*`, `test_s2*`, `test_op_family`, `test_skill_types_registry`, `test_gov2_*`
  (68 files) → **`1127 passed, 3 failed`**; `test_s1*`, `test_workflow_golden*`, `test_workforce_seed*`,
  `test_seed_worker*`, `test_contract_trial*`, `test_pack_*` (39 files) → **`517 passed, 1 skipped, 1 failed`**.
  - `test_dwf_pack_from_template::test_checked_in_drafts_match_a_fresh_run`, `test_s2_h6_pack::test_the_finished_pack_is_reproducible_from_the_generator`
    (`--check`): drafts not regenerated — **by design** (I may not run the generator writer) → **IR-3**. Finished packs
    are unchanged by my packs (in-memory `generate(finish_packs=True)`: only drafts + mapping report drift).
  - `test_dwf_s1_library_defs::test_the_library_directory_is_t0c_plus_stage1`: exact pack-set pin; red for every Wave L
    pack (mine + other slices') → **IR-4**.
  - `test_s1d_gen::test_g_a_a_new_upstream_part_keeps_the_attachment`: **not mine** — still red with my 6 new packs
    removed and inside/long-chill at HEAD (scratch library copy); caused by a concurrent slice (DSMS `get_region` now
    has a definition).
- `ruff` clean · `secret-scan.sh` (all my files) `BLOCK=0 WARN=0 INFO=3` (`0900000001`-style placeholders in the
  synthetic case/test) — CLEAN.

## Red-on-revert (real files mutated, run, restored → `229 passed`)
| Revert | Result |
|---|---|
| `reference_list_match` join `key_normalize` back (my first draft: duplicated a matched row — caught by its case) | 2 failed |
| `grouped_rate` outer → left join (drops an event group without denominator) | 2 failed |
| scorer minimisation `select` removed | 4 failed |
| scorer left → inner join (silent auto-reject of a record meeting no criterion) | 4 failed |
| `survey-tool.json` fixture removed | 5 failed |
| gateway `survey-tool` target removed | 1 failed |

## Autonomous decisions
- **Aliases are requests, not new copies.** 8 template keys mean an EXISTING generic definition (OCR fields, row
  duplicates, result file, template columns, column derive). Adding a key = new version of a pack outside my family;
  duplicating the op-chain under a new id = DRY violation. Both left to the owner (**IR-1**).
- **Deterministic everywhere.** No generic definition uses a model; reliability = fixed formulas + flags for a person.
- **H2 scoring = evidence + rules, not a model score.** The LLM part stays the quote-grounded extraction
  (`document_ocr_fields`: redaction fail-closed, self-hosted tier via GOV2); scoring is criteria conditions on the
  extracted evidence. Equal weight (count of criteria met) — transparent; weights would be a new version.
- **Reference match is exact** (no join normalisation): normalising only the join made a list with two spellings of
  one key duplicate the row. Authors normalise first (`contact_fields_normalize`).
- `rule_partition` serves both "loại theo rule" and "phân loại theo bảng nhóm" (same partition; `unmatched` = kept rows /
  "Chưa phân loại"). Severity left empty = error (rule-row default) so the two outputs are a partition.
- Survey: catalog + fixture + gateway target only; SYSTEM_MAP stays `tbd` and no binding row (reviewed data) is added.
- New packs per server; generic pack `library-hr` (family pack id, generic skill ids).

## Integration requests
- **IR-1 (generic pack owners / WL-gen):** add `provenance.library_keys` (new patch version of each):
  `document_ocr_fields` += `extractor:ocr cv dạng ảnh`; `row_duplicate_flag` += `detect:phát hiện ứng viên`;
  `table_report_file` += `report:đề xuất shortlist`, `report:xuất báo cáo kết`, `report:xuất ds hợp lệ/không`;
  `template_columns_select` += `transform:lập ds theo template`; `column_derive` += `transform:trộn nội dung cá`.
  Then the HR drafts drop to 6 declared new (and `DECLARED_NEW` in my test shrinks accordingly).
- **IR-2 (WL-gen, generator):** a `dataset_source` / `dataset_sink` row (and `fetch` on channel `candidate-pool`) →
  native `activity: dataset_read` / `dataset_store` step (same pattern as the `notify` → `notify_send` rule).
- **IR-3 (orchestrator):** regenerate drafts + mapping report (`pack_from_template.py --template ams=… --template hr=… --finish`)
  after all Wave L packs land; `--check` rc 0 again.
- **IR-4 (orchestrator):** `test_dwf_s1_library_defs.py` directory pin += Wave L packs (mine:
  `library-{sharepoint,bapp,econtract,eho,survey-tool,hr}`).
- **IR-5 (lint owner):** pack-lint rule for usages of `criteria_evidence_score`: refuse `evidence_columns` / criteria
  columns naming a sensitive attribute (tuổi/năm sinh, giới tính, quê quán, dân tộc, tôn giáo, tình trạng hôn nhân,
  sức khoẻ…) — template HR-04 TT3; today minimisation is structural (select) but the column list is the author's.
- **IR-6:** spec inventory tables (`gen-dwf-inventory.py`) regenerate: +1 server (`survey-tool`, planned).
- **CI seeding (T-14):** the 8 packs: seed `--owner-sub` → `maintainer_cli trial` → seed `--maintainer-sub`.
- **HR pack authors:** declare `data_classes` (`candidate_cv`, `children_data`, `employee_personal_data`) on the
  H1/H2/H7 workflows so the GOV2 guard keeps every LLM step (CV/birth-certificate OCR) on self-hosted tiers.

## Open questions (B)
> **Closed 2026-10-25 (WL-gen, see `digital-worker-factory-wave-l-gen.md` + spec §Design):**
> OQ-WLhr-1 — **B (khoipd)**: FRT has no survey system; the survey is a future AgentOS
> sub-system. Contract + `library-survey-tool` kept; catalog provider "AgentOS (planned
> sub-system)", not in the external MCP requirements; HR-06#8 stays "cần skill mới" (reason
> "chờ sub-system khảo sát của AgentOS"). OQ-WLhr-2 — KB chat (`kb_chat`), no new skill
> (generator emits no step). OQ-WLhr-3 — `short_return_flag` with definition parameter
> `max_days` default 5. IR-1/IR-2/IR-4/IR-5 closed by WL-gen.
- **OQ-WLhr-1** Which survey system does HR use (HR-06#7/#8)? Once named: SYSTEM_MAP → `mcp`, binding rows
  WF-HR-06#8 (and #7 "DS chưa đánh giá") → `survey-tool.list_responses`; the real adapter must honour the planned contract.
- **OQ-WLhr-2** HR-05 (reset pass / authen): confirm it is a KB-chat answer (guarded surface) and not a workflow.
- **OQ-WLhr-3** HR-13 "hỗ trợ ≤ 5 ngày rồi về lại A": `rule_partition` needs the source report (ID 4205) to carry
  the stay length + return flag; computing the A→B→A round trip from raw transfer rows needs a sequence capability.
- **OQ-7** (unchanged) DPIA blocks real HR data (CV, children).

## New debt (orchestrator to ledger)
- **P2** `inside.get_employee_relations` returns ONE employee's nested `{manager, peers[], reports[]}`; HR-06#4 needs a
  rater × ratee table — no flatten/fan-out step (same gap as S2a P2 nested `bhxh`). `group_size_check` is contract-tested
  on the flat table.
- **P2** `long-chill.list_uploads.uploads[].file_ref` is nested in records: the generator's materialise rule
  (`attachments/cv_file_refs/file_ref` top-level) does not yet reach it for HR-10 OCR.
- **P2** `_check_param_types` checks only OPTIONAL params: a required integer (`group_size_check.min_count = "năm"`)
  binds and fails only at run (detect comparator).
- **P3** `econtract.list_signing_status` / `sharepoint.list_rows` second `anyOf` branch (`contract_id`, `file_path`) has
  no definition.
- **P3** `criteria_evidence_score` is equal-weight; weighted criteria = a later version.

## Versions
No new dependency (pandas, jsonschema, psycopg as pinned); Context7 not used (no new library API) — `unverified`.
