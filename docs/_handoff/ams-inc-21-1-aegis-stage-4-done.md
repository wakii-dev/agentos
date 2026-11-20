# ams-inc-21-1-aegis — Stage 4 done (T-3: bindings, draft, overlay, finished pack, W1 tables)

> Spec R-2 / R-8 / R-15 · reads `ams-inc-21-1-aegis-stage-3-done.md` · issue #2051. Templates: INC-08.1 #0…#3
> (generator rows), `ams-inc-08-1-require-media-done.md` / `ams-inc-15-1-aegis-stage-2-done.md` (finish + splice),
> #2000 `a97c43ba` (W1 tables in the finished W1 pack). Nothing committed.

## How the pack was generated (no workbook — OQ-12)

1. `docs/specs/_tools/dwf-tool-bindings.json` + `INC-21.1#0…#5` (after `INC-20.1#6`): #0 `jira-requester-read.jira_get_issue`
   + after `column_derive media_check`, `column_derive ticket_fields`; #1 `ict-boom-read.getBoomStatus`; #2
   `ict-pim-category-read.getProductCategories`; #3 `ict-boom-read.getShopStock` + after `column_derive sku_list`,
   `table_unnest sku_rows`, `column_derive sku_facts`; #4 `no_step` (D-2); #5 `definition:rule_table_decision` + after
   `table_lookup conclusion`, `table_sort conclusion_order`, `column_derive sku_lines`, `table_evidence_image evidence`,
   `column_derive ticket_text`, `template_columns_select result` (+ the generator's `→ WF-W1-02` hand-off). Each note
   says the workbook needs the row with the same `skill` text (OQ-12).
2. The REAL generator (`_pack_from_template_build.build_pack` + `_flow`) on synthesised rows (W2, `INC-21.1`, TT 0…5,
   types fetch ×5 / detect, `skill` = binding text, inputs cell "Mã shop; mã sản phẩm; ảnh lỗi"). Method check: the same
   call on INC-08.1's rows rebuilds its 27 draft steps identically except library-latest versions (2 steps).
   Spliced into `drafts/ams-w2-…json` (workflow after `wf_ams_inc_20_1`, servers union, `workflow_tenants`
   fptshop, `intent_labels`); every other draft workflow identical.
3. Overlay `authoring/ams-w2-…json`: `wf_ams_inc_21_1` authored values (inputs, 17 steps' params / inputs / guards /
   for_each / degrade, result_steps, intent 8 + 3, data_classes, data_purpose, status published, version 1.0.0); pack
   `mcp_servers` + both aegis servers (`transport aegis`, `token_strategy user`, mock base_url);
   `ams_w2_conclusions` extension 1.4.0 → **1.5.0** + 8 INC-21.1 rows; one `_comment` line.
4. Finished `ams-w2-…json` = the ONE finish path (`_dwf_finish_support._finished()`: finish every overlay,
   `derive_dispatch`, `widen_contracts`, `check_markers`) spliced for `wf_ams_inc_21_1` + `mcp_servers`, `tables`,
   `deployment.workflow_tenants`, `intent_labels`, `_comment`. Splice run twice ⇒ same bytes.
5. W1 (R-15): `drafts/ams-w1-…json` route row INC-21.1 (what the generator emits for a ticket-started use case);
   finished `ams-w1-…json` (hand-maintained beside its draft, precedent #2000): `ams_use_case_routes` 1.0.0 → 1.1.0,
   `ams_use_case_keywords` 1.1.0 → 1.2.0 (2 rules), `ams_use_case_fields` 1.1.0 → 1.2.0 (FADS · INC-21.1, Epic
   FADS-2740, PL blank), `wf_ams_w1_01` 1.28.0 → 1.29.0 (dispatcher `allowed_targets` + `wf_ams_inc_21_1`, exactly what
   `derive_dispatch` computes). Table versions moved forward because `pack_tables._install` refuses changed rows under
   an installed version.
6. `docs/integrations/mcp-requirements.{html,xlsx}`, `mcp-tool-contracts.html` regenerated (`build_mcp_requirements.py`,
   `build_mcp_tool_contracts.py`): 58 → 60 systems, 171 → 174 tools, 73 → 74 workflows; two runs identical md5
   (`8e2e05e4…`, `df99bcc3…`, `9b871abd…`); on `origin/ci` both were current before this change.

## Workflow shape (`wf_ams_inc_21_1` 1.0.0, fptshop, published, 0 approvals, 0 writes)

`s00a_jira_get_issue` (runner PAT) → `s00b_media_check` → `s00c_ticket_fields` (shop / SKUs / groups / print symptom;
typed inputs win; missing list; `ready`; `run_skus` = [] unless ready) → `s01_get_boom_status`,
`s02_get_product_categories`, `s03a_get_shop_stock` (for_each `run_skus`, `as: code`, max 10, continue; guard ready)
→ `s03b_sku_list` (one entry per SKU with the 3 answers + typed error text; need-info ⇒ one entry) →
`s03c_sku_rows` (unnest + carry) → `s03d_sku_facts` (spec "Bảng dữ kiện") → `s05a_detect` (10 exclusive rules) →
`s05b_conclusion` (ams_w2_conclusions by use_case / project / check_id) → `s05c_conclusion_order` (priority asc, null
last) → `s05d_sku_lines` (note line + reply per branch) → `s05e_evidence` (one PNG, guard: a table row + ready) →
`s05f_ticket_text` (ticket note, `handoff_pl` / `handoff_team` only on PL rows, `evidence_files`) → `s05g_result`
(R-6 table, `result_steps`) → `s05h_handoff` (→ `wf_ams_w1_02`; guard a table row; degrade cases: every SKU failed /
no table row for the project).

Inputs: envelope (`issue_key`, `project_key`, `issue_type`) + `shop_code` (5 digits), `sku`, `skus[]`, `boom_groups[]`,
`print_issue` (bool), `pl` (advanced) — all optional — + 40 hand-off-only inputs widened by the finish (W1-01 targets).

Servers: `ict-boom-read` allow_tools `[getBoomStatus, getShopStock]`, `ict-pim-category-read` `[getProductCategories]`,
both L0 / aegis / user token, base_url `http://mcp-mock-<key>.agentos.svc.cluster.local:8000/mcp/<key>`.

## W1 keyword rules (owner set, OQ-14 / R-15)

1. weight 2: `boom|bom` (word) AND (`không|chưa in` | `không hiển thị` | `không hiện` | `không tìm thấy` | `không có
   thông tin` | `trắng thông tin`) AND NOT (`noti`, `thông báo`, `sai giá`, `lệch`, `tràn`, `xoay`).
2. weight 1: `in boom` | `boom (giá) hotsale` | `boom cấu hình` (R-15 acceptance words) AND the same exclusion.
The W1-01 keyword text is title + description + attachment text, so the exclusion applies to all of it (the owner's
JQL excluded on the title only) — data, adjustable.

## Gate outputs

- `scripts/pack_lint.py packs/ams-w2-order-payment-investigation.json` → `OK (0 finding(s))`; library → 0.
  All packs: 2 findings (`ams-log-trace` rai, `ams-w1` handoff `shop_value` to `wf_ams_sr_05_1`) — the W1 one is
  identical on `origin/ci` (linted from `git show origin/ci:…`).
- `scripts/check_pack_versions.py --base origin/ci <W1> <W2> <library-ict-sales>` → rc 0.
- Canonical JSON vs `origin/ci`: W2 13/13 other workflows identical, only `wf_ams_inc_21_1` added; pack keys differing
  `_comment, deployment, intent_labels, mcp_servers, tables, workflows`; W1 only `wf_ams_w1_01` (targets + version) and
  3 table versions/rows; library skills prefix identical (5 → 8).
- R-8 allow_tools test: `test_s3_w2_inc211.py::test_reads_only_the_ticket_and_three_aegis_tools_with_the_runner_token`
  (also catches an added `printBoomData` / `importBoomTemplate`).
- Tests touched: `test_s3_w2_pack.py` (INC-21.1 in `USER_TOKEN_ONLY`; PL test skips INC-21.1 — own file; table 1.5.0;
  800 LOC), `test_s3_w2_golden.py` (14 workflows / 15 runs), `test_s1_w1_pack.py` (fields row; 2 routing tests;
  MODEL `FADS-9141`), `fixtures/workflow_golden/wf_ams_w1_01.jsonl` (+ case `route_inc21_boom_title`),
  `test_dwf_debt_generator.py` (generated workflow count 67 → 68 — outside the spec list, required).
- Offline (`--noconftest`) branch vs clean `origin/ci` tree, 107 related test files: identical failing lists (group 1
  5 failed + 17 errors; group 2 30 failed + 6 errors; group 3 per file: the only extra red was the 67 → 68 count,
  fixed). EKS: stage-5 handoff.
