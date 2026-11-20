# ams-inc-21-1-aegis — Stage 5 done (T-4: facts, decision table, conclusions, replies, evidence, golden)

> Spec R-3…R-7, R-10, R-11 · reads `ams-inc-21-1-aegis-stage-4-done.md` · issue #2051. Templates: INC-08.1 golden
> (probe on the shared fake engine, assert the INTENDED conclusion, pin observed values), INC-15.1 (`handoff_pl` only on
> PL rows, `evidence_files`, `dt_in_zone(…, run_zone)`). Nothing committed, pushed or deployed.

## Files changed

| File | Change |
|---|---|
| `packs/authoring/ams-w2-order-payment-investigation.json` (+ finished, stage 4) | step data below |
| `services/tests/fixtures/workflow_golden/wf_ams_inc_21_1.jsonl` | **new**, 17 cases |
| `services/tests/fixtures/workflow_golden/wf_ams_inc_21_1_broken.jsonl` | **new**, 1 case (used phone read with the "always 010" rule ⇒ expects `no_stock`) |
| `services/tests/test_s3_w2_inc211.py` | **new**, 15 tests (304 LOC) |

## Step data (all in the overlay — patterns, thresholds, templates are DATA, P1.2)

- `s00c_ticket_fields`: shop pattern `(?i)(?:m[ãa]\s*shop|shop|c[ửu]a\s*h[àa]ng)\s*[:#.\-]?\s*([0-9]{5})(?![0-9])`, SKU pattern
  8 digits, group words (BoomGia / BoomGia_Hotsale / BoomCauHinh; none named ⇒ all three), print-symptom pattern,
  `max_skus` 10, `max_text_chars` 10 000; typed `shop_code` / `sku` / `skus` / `boom_groups` / `print_issue` win.
  `missing` names each absent field (mã shop, mã sản phẩm (SKU), ảnh/clip màn hình In Bom, quá 10 mã…); `ready` ⇒
  `run_skus`.
- `s03d_sku_facts` (spec "Bảng dữ kiện"): constants `used_industry '04'`, `whs_used '060'`, `whs_new '010'`, `qty_field
  'onHand'` (AD-4); `pim_found`, industry / product type BY LEVEL, `required_whs`, `stock_qty`, `stock_ok`, `stock_whs`
  (`whs: onHand / qtyAvailable`), `in_boom` (totalCount > 0), `groups_present` / `groups_missing`, `price_pos`,
  `has_hotsale_promo`, `price_issue`, `unexplained` (missing minus BoomGia when price ≤ 0 minus Hotsale when no promo),
  counts, `need_info`, `missing_info`, display texts (absent ⇒ "chưa có", never 0), `last_modified_text` in VN time.
- `s05a_detect` 10 rules (ids: `lookup_failed`, `need_info`, `not_in_boom_data`, `price_not_positive`,
  `print_config_suspect`, `no_masterdata`, `no_stock` ×2 shapes, `no_hotsale_promotion`, `boom_shown`), exclusive and
  exhaustive on every consistent flag combination (176 checked).
- `ams_w2_conclusions` 1.5.0, INC-21.1 / FADS: need_info 1 · not_in_boom_data 2 (ICT1, data) · price_not_positive 3
  (ICT1, data) · print_config_suspect 4 (ICT1, be_rsa) · no_masterdata 5 · no_stock 6 · no_hotsale_promotion 7 ·
  boom_shown 8 (no PL / team on the reply branches; `in_masterdata` = PL present; `assignee` "").
- `s05d_sku_lines`: per SKU `branch` (8a / 8b / 8c / 8d / 8 / 5/6 Data / 5/6 be-rsa), the spec reply template of the
  branch (8a, 8b, 8c, 8d verbatim; 8 hotsale and the 5/6 notes per spec gist), `detail` with the numbers (in boom,
  groups, price, promo, warehouse + stock, boom data time) — `lookup_failed` keeps its typed error text.
- `s05e_evidence`: one PNG `boom-evidence-${run_id}.png`, 13 columns, header Shop + ticket conclusion, source "Đọc từ RSA
  ICT … qua aegis lúc chạy lượt … — không phải ảnh chụp màn hình"; skipped when the ticket lacked a field.
- `s05f_ticket_text`: header + one fact line per SKU + ticket conclusion (+ "chuyển PL ICT1, đội …" on PL rows) +
  "Phản hồi / ghi chú đề xuất:" lines; `handoff_pl` = manual `pl` or the row's PL only when the row has one;
  `evidence_files` = [{ref, filename}] or [].

## Golden — `wf_ams_inc_21_1.jsonl` (tenant fptshop, shop 99901 / 99909, SKU 990001xx, tickets FADS-21xx)

| Case | Conclusion (ticket) | ICT calls (boom / PIM / stock) | Hand-over |
|---|---|---|---|
| `boom_shown_guides_the_user` | boom_shown (8b) | 1/1/1 | W1-02, no PL |
| `not_in_boom_data_goes_to_data` | not_in_boom_data | 1/1/1 | ICT1, data |
| `price_zero_goes_to_data` | price_not_positive | 1/1/1 | ICT1, data |
| `config_missing_is_no_masterdata` | no_masterdata (8d) | 1/1/1 | no PL |
| `no_stock_is_by_design` | no_stock (8c) | 1/1/1 | no PL |
| `no_hotsale_promotion_replies` | no_hotsale_promotion (8) | 1/1/1 | no PL |
| `printed_blank_goes_to_be_rsa` | print_config_suspect | 1/1/1 | ICT1, be_rsa |
| `missing_shop_asks_requester` | need_info (8a) | 0/0/0 | no PL, no image |
| `used_phone_checks_warehouse_060` | boom_shown, warehouse 99901060 | 1/1/1 | no PL |
| `two_skus_worst_conclusion_wins` | not_in_boom_data over boom_shown | 2/2/2 | ICT1, data |
| `one_sku_fails_the_other_concludes` | boom_shown + a `lookup_failed` line (404 shop) | 2/2/2 | no PL |
| `every_sku_fails_degrades` | run **degraded**, typed reasons, no hand-over | 2/2/2 | — |
| `no_image_asks_requester` | need_info (image) | 0/0/0 | no PL |
| `eleven_skus_asks_requester` | need_info (> 10 SKU) | 0/0/0 | no PL |
| `sku_not_on_pim_asks_requester` | need_info (SKU not on PIM) | 1/1/1 | no PL |
| `typed_inputs_win_over_the_ticket` | no_stock (typed shop / SKU / group) | 1/1/1 | no PL |
| `print_issue_input_overrides_the_text` | print_config_suspect | 1/1/1 | ICT1, be_rsa |

Pinned per case: run status (+ error), writes 0 / before approval 0 / approvals 0, every call count, every facts column
of every SKU row (flags, warehouse, stock, groups, price, promo, missing info, boom data time), the sorted top row
(check / PL / team / priority), the whole result table (R-6), the full ticket note, `handoff_pl` / `handoff_team`,
step statuses (reads, image, hand-over), the image columns / row count / ref, `evidence_files`.

## Gate outputs (verbatim)

```
golden wf_ams_inc_21_1.jsonl        rc 0 {"case_errors": 0, "cases_not_run": 0, "decision_lenient": 1.0, "decision_strict": 1.0, "evidence_rate": 1.0, "http_5xx": 0, "pii_hits": 0, "unapproved_writes": 0}
golden wf_ams_inc_21_1_broken.jsonl rc 1 {"case_errors": 0, "cases_not_run": 0, "decision_lenient": 0.9608, "decision_strict": 0.0, "evidence_rate": 1.0, "http_5xx": 0, "pii_hits": 0, "unapproved_writes": 0}
```
(runner = `services.tests._golden_fake_engine.run_golden(golden, out, compile_workflows(load_pack_file(W2), "fptshop"), tenant="fptshop")`,
the call of `test_s3_w2_golden._run`.)

Red-on-change (`test_s3_w2_inc211.py`): removing ANY rule id changes the conclusion of ≥ 1 golden facts row; `whs_used`
'060' → '010' turns the used phone into `stock_ok 0`; 176 consistent flag combinations ⇒ exactly one id each (one
`no_stock` shape removed ⇒ 14 rows with no conclusion, checked by hand once); a print / import tool in `allow_tools`
is caught.

## EKS (`scripts/test-eks.sh`, context eks-agentos-dev, `DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker`)

Set: test_mcp_mock_catalog, test_mcp_catalog_aegis, test_mcp_conformance_checker, test_ict_sales_library_defs,
test_ict_sr021_library_defs, test_s3_w2_pack, test_s3_w2_golden, test_s3_w2_inc211, test_s1_w1_pack,
test_mcp_mock_contract, test_mcp_requirements_doc, test_mcp_tool_contracts_doc, test_kind_aegis_egress,
test_pack_catalog_reseed, test_handoff_only_inputs, test_dwf_pack_from_template, test_s1d_finish, test_s3i_gen_platform,
test_wl_orders_library_defs, test_dwf_library_defs, test_dwf_debt_generator (`-n 8 -ra`).

| Tree | Result | Run |
|---|---|---|
| branch (final) | **29 failed, 1175 passed, 4 skipped** | `tmp/test-eks/20261113-110036-1552139/` |
| `origin/ci` 785bb086 (detached worktree, same set minus the 2 new/changed-only files) | 29 failed, 1125 passed, 4 skipped | run 20261113-105343-1543514 (temporary worktree `tmp/wt-2051-base`, removed after the run) |

Failing lists IDENTICAL (`comm` empty both ways) — all 29 pre-existing on `origin/ci` (W1/W6 finished-pack drift,
`shop_value`, missing `library-atlassian-aegis` in the W2 install test's library tuple, generator workbook tests…).
Per file on the branch: test_s3_w2_inc211 15, test_s3_w2_golden 64 (INC-21.1 golden + broken included),
test_ict_sales_library_defs 34, test_ict_sr021_library_defs 18, test_mcp_mock_catalog 304, test_mcp_catalog_aegis 35,
test_mcp_conformance_checker 194, test_dwf_debt_generator 4 — all passed.

The W2 PG install test is red on `origin/ci` before it reaches INC-21.1 (library-atlassian-aegis not installed ⇒ INC-08.1
refused). A scratch EKS probe (deleted afterwards) installed ALL libraries and ran it: seed OK and
`published workflow version wf=wf_ams_inc_21_1.fptshop version=1.0.0 gate=none` (it then stopped on the pre-existing
INC-03.1 tested/published expectation). Its `published == 14` pin is moved to 15 for when that red is fixed.

## Deviations needing B's sign-off

1. `data_age_hours` not computed — no clock in `column_derive` (T-0 #6); `lastModificationTime` shown in VN time instead.
2. "không token" is a pack test (hub refusal + run-door SSO), not a golden case — the fake engine has no token model
   (T-0 #7, INC-08.1 R-4 precedent). Golden has 17 cases without it.
3. W1 keyword exclusion applies to title + description + attachment text (W1-01's text), not the title only.
4. W1 `ams_use_case_fields` row ⇒ an FADS INC-21.1 ticket WITHOUT a Monitor goes to WF-W1-02 first (existing
   "Monitor-first" rule of that table, #2000); with a Monitor it is dispatched to `wf_ams_inc_21_1`. Runs started by
   W1-01 carry no SSO token (H-3 / OQ-13) anyway.
5. `ams_team_pic` unchanged: no names for teams `data` / `be_rsa` (OQ-9 says team / person are AMS data) ⇒ W1-02 does
   not assign and says why.

## Not verified (honest list)

- Real aegis / real data (T-7): date format of `lastModificationTime` / `priceChangeDate` (ISO8601 declared — a non-ISO
  value fails the facts step loud), `hotSalePromotionCode` type, PIM `level` type, the 404 text shape.
- Real image rendering (fake engine stand-in ref), Temporal, W1-02 attaching / commenting (T-5 lane, T-7).
- `pack_from_template.py --check` with the real workbook (needs the INC-21.1 rows, OQ-12; the reply-handback rule
  could add a W1-04 step if the workbook's "Kết quả" cell says "Bước 8" — the overlay would then `omit` it).
- `docs/_handoff/digital-worker-factory-stage-0b-gen-mapping.md` not regenerated (needs the workbook; stale on ci).
- Senior review (G8), lane `pack_goldens` (R-12), deploy: T-5+.
