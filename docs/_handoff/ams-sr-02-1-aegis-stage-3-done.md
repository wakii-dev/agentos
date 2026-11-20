# ams-sr-02-1-aegis — stage 3 done (T-11: R-15 HĐĐT via ict-einvoice-read, R-16 promotion conditions)

> Spec `docs/specs/ams-sr-02-1-aegis.html` (§Design "Mở rộng 13/11") · issue #2061 · branch
> `feat/2061-ams-sr-02-1-aegis` (worktree `tmp/wt-2061`, from `origin/ci` `cd3672ab`). No commit, no push.
> The spec HTML was NOT edited by this stage (orchestrator owns it; its pre-existing working-tree change is not
> mine). Decisions to copy into §Design are under "Autonomous decisions" below.
> Tool contracts = aegis commit 3597206 (branch feat/sr021-einvoice-promotion), incl. the coordinator update:
> `itemInputExcludes` flat string list, unknown code ⇒ code null / status 0 / empty lists, invoiceType 4 = Điều chỉnh,
> missing fields omitted, errors arrive as tool errors `call failed, status: 403, …`.

## Production path (same as stage 2 / INC-21.1 stage 4)

1. Fixtures + catalog + mock pods: `tools/mcp_mock/fixtures/ict-einvoice-read.json` (2 tools) and
   `ict-promotion-read.json` (1 tool), aegis wire (`/mcp/<key>`, no annotations / outputSchema); `dwf_catalog.py`
   (both servers on the SAME line as the other ICT servers — file stays 500 lines), `dwf_server_notes.py`,
   `infra/eks/mcp-mocks.yaml` (+2 Deployment/Service, copy of the ict-boom-read block, `mcp-transport: aegis`).
2. Library: `library-ict-sales.json` 1.3.0 → **1.4.0**, three definitions @1.0.0 APPENDED (indices 8–10); every
   published entry byte-identical (only `pack_version`, one `_comment` line and the appended entries differ).
3. Binding `docs/specs/_tools/dwf-tool-bindings.json` `SR-02.1#1`: tools ict-payment-read · ict-order-read
   (snapshot, getOrderByOrderCode — `getEInvoiceByOrderCode` REMOVED) · ict-einvoice-read (official, temporary) ·
   ict-promotion-read; `after`: + `column_derive lookup_keys` after getOrderByOrderCode; after getPromotionByCode:
   `column_derive promo_conditions`, `template_columns_select promo_table`, then the former check_table / check_facts /
   log_trace_handoff.
4. Draft: the REAL generator `_pack_from_template_build._steps` on a synthesised row #1 (no workbook, OQ-12 precedent).
   Method check before the change: it rebuilt the 11 shipped row-#1 steps identically except the known library-latest
   delta (`workflow_handoff` 1.1.0 vs pinned 1.0.0); the regenerated row keeps the version the published workflow
   already pins for non-MCP skills. Row #2 (s02a…s02d) untouched except `s02a.depends_on` → the new last row-#1 step.
   Draft `mcp_servers`: ict-order-read allow_tools recomputed from the draft's steps (getEInvoiceByOrderCode dropped —
   only SR-02.1 used it), + the 2 new servers.
5. Overlay `authoring/ams-w2-…json`: SR-02.1 authored values 1.3.0 (below), pack `tenant_params.fptshop` −
   `sr021_einvoice_check`, + 2 aegis server rows (user token, mock base_url), pack 0.3.0 → **0.4.0**, one `_comment`.
6. Finished `ams-w2-…json` = `_dwf_finish_support.finished_text()` spliced for `wf_ams_sr_02_1`, `mcp_servers`,
   `deployment.tenant_params`, `_comment`, `pack_version` (the full-file finish test is red on `origin/ci` for OTHER
   workflows — W1 widened contracts, pre-existing). After the splice the finished SR-02.1 workflow and every top-level
   key equal the finish output; the only differing workflows are the 11 pre-existing ones (same list as on ci).
7. Goldens rebuilt, docs regenerated (`build_mcp_tool_contracts.py`, `build_mcp_requirements.py`: 62 systems, 177
   tools, 74 workflows; second run identical md5). The contracts page was stale on `origin/ci` (its test red before);
   regeneration also brings in that unrelated pre-existing drift (e.g. a W1 comment_body example).

## Workflow shape (wf_ams_sr_02_1 1.2.4 → 1.3.0) — current after pass 6 (owner decision 2026-11-14)

`s01a_get_payment_by_trans_code` → `s01b_get_order_check_snapshot` → `s01c_step_people` / `s01d_expected_events` →
`s01e_get_order_by_order_code` → `s01f_payment_rows` / `s01g_payment_totals` →
**`s01h_lookup_keys`** (guard order found; `invoice_codes` = [orderCode]; `promo_codes` = requester code (trimmed) +
`promotions[].promotionCode` of the snapshot (order + line level share one list), distinct, first `max_promo_codes`=5,
`promo_more` = the rest, counted) →
**`s01i_get_einvoice_by_trans_code`** (for_each over invoice_codes, as `inv_code`, max 1, `on_item_error: continue`) →
**`s01j_get_temp_einvoice_by_trans_code`** (same for_each; guard `orderCode and (s01i.failed or not s01i.items.0.numBill)`) →
**`s01k_get_promotion_by_code`** (for_each over promo_codes, as `promo_code`, max 5, continue; guard promo_count) →
**`s01l_date_rows`** (every date text — the order's `createdDate` FIRST, invoice dates, CTKM from/to, shop windows —
with `bare` = a `yyyy-MM-dd` calendar day) →
**`s01m_dates_vn`** (declared `column_formats {"iso": "ISO8601"}`; `vn_a` = the instant (offset honoured, none = UTC —
AD-S3-15) in `run_zone`) →
**`s01n_promo_conditions`** (column_derive, one row → `cond_rows` + `promo_summary`; ONE reading of every API time) → **`s01o_promo_table`** (template_columns_select: code · condition · required · actual · status) →
`s01p_check_table` (was s01i in 1.2.4, unchanged) → `s01q_check_facts` (was s01j: + HĐĐT outcome, promotion block,
source line) → `s01r_log_trace_handoff` (was s01k) → `s02a_select` (+ `einvoice_text`) → `s02b_detect` (rules
UNCHANGED) → `s02c_handoff` / `s02d_handoff`.

Reply (R-9, `s01q_check_facts.rows_derived.0.reply`): source line names ict-einvoice-read / ict-promotion-read when
read; `Khuyến mãi — điều kiện: theo cấu hình CTKM hiện tại, không phải lúc tạo đơn — <code (name)>: đạt các điều kiện
đối chiếu được | không đạt <conditions> | không tìm thấy CTKM | chưa đọc được cấu hình CTKM (<server reason>)
[; chưa đối chiếu: …]` (codes separated by " | "); `HĐĐT: đã phát hành: … | chỉ có bản tạm, chưa phát hành chính
thức: … | chưa đọc được HĐĐT — có thể chưa có HĐ hoặc lỗi hệ thống HĐĐT (<which reads, with the error excerpt>); không
kết luận HĐ chưa cấp`; the invoice date is shown in VN time (no offset = UTC, AD-S3-15), a bare date "(chỉ có ngày)".
`result_steps`: s02b + column `einvoice_text` ("HĐĐT", 16 columns), `s01o_promo_table` (5 columns); all ≤ 40.

Condition rows per code (R-16, deterministic, no LLM): `Trạng thái CTKM` (raw code, "không đối chiếu", OQ-19) ·
`Ngày giờ hiệu lực` (full VN date-time vs the order's VN creation time; a 00:00 end = the whole day, per reading) ·
`Giờ hiệu lực trong ngày` (only when fromHour/toHour given; normalised HH:mm; a UTC window compared with the order's UTC
time of day, overnight supported; shown converted to VN "(giờ VN)") · `Shop áp dụng` (no shopConditions ⇒ đạt "mọi shop"; else the payment transaction's shopCode when that
transaction belongs to the order, else the invoice's; none ⇒ "đơn chưa có mã shop (OQ-20)" không đối chiếu; the matched
shop's own window honoured) · `Sản phẩm áp dụng / loại trừ` (SKUs the code was applied to, else every line SKU; a
category / brand item ⇒ không đối chiếu unless an item code matches) · `Số lượng tối thiểu` (EVERY matched line must
meet its quantity; an unreadable quantity ⇒ không đối chiếu) · `Giá trị hoá đơn` (min / max > 0 vs a numeric totalBill;
0 / absent / `{}` = no bound; non-numeric total ⇒ không đối chiếu) · `Vùng áp dụng`, `Quota (số suất)` (when set;
không đối chiếu) · `Kênh, loại đơn, thanh toán, trả góp` (when declared; không đối chiếu). Every API time without an offset is UTC (AD-S3-15). Unknown code ⇒ one row `Cấu hình CTKM … không tìm thấy`; failed read ⇒ one row "không đối chiếu" with the
server's reason.

## Contracts (fixtures = aegis response.select)

| Skill (library-ict-sales @1.0.0) | Tool | Input → arg | Outputs (all optional + nullable, additionalProperties false) |
|---|---|---|---|
| `mcp_ict_einvoice_read_get_e_invoice_by_trans_code` | `ict-einvoice-read.getEInvoiceByTransCode` | `order_code` → `orderCode` | transactionCode, form (string\|int), symBill, numBill, typeBill, invoiceType (int 1–4), delaySign (int 0/2), invoiceDate, status (int), statusCQT (int), sellerTaxNumber, shopCode, total, buyerTaxNumber, buyerCompany |
| `mcp_ict_einvoice_read_get_temp_e_invoice_by_trans_code` | `ict-einvoice-read.getTempEInvoiceByTransCode` | same | same |
| `mcp_ict_promotion_read_get_promotion_by_code` | `ict-promotion-read.getPromotionByCode` | `promotion_code` → `promotionCode` | code, name, status, fromDate, toDate, fromHour, toHour, channels[], orderTypes[], amountCondition{type,minAmount,maxAmount}, shopConditions[{shopCode,fromDate,toDate}], itemInputs[{itemCode,quantity}], itemInputExcludes[string], paymentConditions[{paymentType,paymentForms}], installmentConditions[{tenures}] |

Mock records: e-invoice ICT-MOCK-0201 issued personal · 0205 issued to a company (MST-MOCK-0205, "Công ty Mock 0205",
cấp sau, SHOP-MOCK-02) · 0202 official 403 → temporary · 0204 both 403. Promotions: KM-MOCK-01 met · 02 ended
03/11/2026 · 03 SHOP-MOCK-09 only · 04 MOCK-SKU-777 only, MOCK-SKU-001 excluded · 05 minimum 10000000 · 99 unknown.

## Golden (services/tests/fixtures/workflow_golden/wf_ams_sr_02_1.jsonl — 20 cases; _broken 1 case)

Every case pins `calls.ict-order-read.getEInvoiceByOrderCode = 0` and the calls to the 3 new tools.
New (6): `einvoice_company_tax_number` (all_match) · `einvoice_temporary_only_no_promotion` (all_match, 0 promotion
calls) · `promotion_ended_before_order` · `promotion_other_shop` · `promotion_sku_not_in_program` ·
`promotion_below_minimum_bill` (each mismatch_found because the requester's code is not on the order; the condition
table fails exactly that condition). Existing 14 re-pinned (renamed paths, HĐĐT text, promo tables): HĐ cá nhân đã cấp
= `all_match_sku_promotion_amount` (+ KM hợp lệ đủ điều kiện); mã KM không tồn tại = `mismatch_promotion_not_on_order`
(KM-MOCK-99); không đọc được HĐ = `cancelled_order_nothing_to_compare` (both reads 403); ô KM trống + đơn không KM ⇒ 0
calls = `mismatch_sku_not_on_order` + `einvoice_temporary_only_no_promotion`. `_broken` = the all-match case with
check_id flipped to mismatch_found (every other expectation current) ⇒ exit 1.

## Tests

- NEW `services/tests/test_s3_w2_sr021_einvoice_promotion.py` (16 tests incl. parametrised): old tool + flag gone; temp guard on the
  official read's own `failed` / number, no step mentions `status:` / `403`; 4 HĐĐT outcomes (calls + wording, unread
  never states "chưa cấp"); no customer key in any run output; codes distinct / ≤ 5 / rest counted; no code ⇒ 0 calls;
  each R-16 case fails exactly its condition; valid + unknown codes; disclaimer in every reply that read a promotion;
  chat cap.
- NEW `services/tests/test_ict_sr021_einvoice_promotion_defs.py` (8 tests): 1.4.0 appends, one aegis read each +
  contract trial, select field-for-field (flat `itemInputExcludes`), no PII field, golden records.
- `test_s3_w2_sr021.py`: READS +3 / −getEInvoiceByOrderCode, version 1.3.0, renamed steps; flag test and "API tạm tắt"
  test removed (behaviour gone). `test_s3_w2_pack.py` (SR021_READS, tenant_params; 799 lines),
  `test_ict_sales_library_defs.py` / `test_ict_sr021_library_defs.py` (pack 1.4.0, slice), `test_mcp_mock_catalog.py`,
  `test_mcp_conformance_checker.py` (aegis-shaped set), `test_ams_2054_inc031_followups.py` (pack 0.4.0 pin, overlay ==
  finished intent kept). `scripts/e2e/fixtures/pack_goldens.json`: ref text only.
- Red-when-reverted (mutating the finished pack, then restoring): temp read always → 4 red; date rule always "đạt" →
  2 red; disclaimer removed → 2 red; ≤ 5 cap removed → 1 red; unmutated → 20 passed.

## Exit gate (run 2026-11-13, local, no infra)

- `ruff check` on every touched .py + the 2 new tests: All checks passed.
- Golden on the fake engine: `wf_ams_sr_02_1` exit 0, 20 cases, `test_the_golden_passes_every_r8_gate[wf_ams_sr_02_1-fptshop]`
  (decision_strict == 1.0) PASSED; `_broken` exit 1, `test_the_deliberately_broken_case_exits_non_zero[wf_ams_sr_02_1]`
  (decision_strict == 0.0) PASSED.
- `pytest --noconftest` test_s3_w2_sr021 (19) + test_s3_w2_sr021_einvoice_promotion (16) + test_ict_sr021_einvoice_promotion_defs (8): 43 passed. 39-file related set (dwf / pack / mcp mock / catalog / contracts /
  requirements / W2 / ICT library / golden lane / readiness …) branch vs a clean `origin/ci` worktree: branch 30 failed +
  29 errors (1644 passed), ci 31 + 29 — identical failing LIST except `test_mcp_tool_contracts_doc::…current` now
  passes; no net-new red. The remaining reds are PG/conftest-dependent or pre-existing
  (`test_s3_w2_pack::test_the_finished_pack_is_the_draft_plus_the_overlay`, red on ci for other workflows).
- `pack_lint.py` W2 + library-ict-sales: 0 findings. `check_pack_versions.py --base origin/ci` (W2, library): rc 0.
- Other W2 workflows: canonical JSON identical to HEAD in finished, draft and overlay (only `wf_ams_sr_02_1` differs);
  other library entries byte-identical.
- `scripts/secret-scan.sh` on every changed / new file (xlsx excluded): BLOCK 0 WARN 0, CLEAN.

Chưa kiểm: EKS pytest (`scripts/test-eks.sh`, PG tests incl. install/publish) — tạm miễn G13 (local-overrides), orchestrator chạy ở chốt chặn trước MR.
Chưa kiểm: pod mock `mcp-mock-ict-einvoice-read` / `-ict-promotion-read` trên EKS (chưa deploy); lane pack_goldens qua ingress.
Chưa kiểm: `pack_from_template.py --check` with the real workbooks (not on this machine; draft regenerated per row, method-checked).

## Autonomous decisions (for §Design)

- **AD-S3-1 HĐĐT error handling without text matching (R-15, #1916):** both e-invoice reads are `for_each` over the
  one order code with `on_item_error: continue` — the generic "tool error → resolvable result" construct (AD-12 asked
  for one), no new mechanism. Official ok with a number ⇒ issued; else the temporary read (guard on `failed` / missing
  `numBill`); temporary with data ⇒ temp only; otherwise "chưa đọc được HĐĐT — có thể chưa có HĐ hoặc lỗi hệ thống
  HĐĐT (…); không kết luận HĐ chưa cấp". The error text is never read (the item `report[].error` stays on the run page
  only). A session/login wait still propagates (for_each `propagate`), so R-12 fail-loud is unchanged. The spec line
  "403 = chưa có HĐ chỉ khi câu lỗi khớp" is therefore NOT implemented — the coordinator's design wins; flag for the
  spec owner.
- **AD-S3-2 conclusions unchanged:** a promotion condition not met under TODAY's configuration is reported (table +
  reply) but is not a ticket ↔ system mismatch, so `s02b_detect` rules are untouched (the R-16 golden cases are
  mismatch_found only because the requester's code is not on the order).
- **AD-S3-3 order shop for R-16:** the snapshot has no shopCode (checked: getOrderCheckSnapshot and
  getOrderByOrderCode output schemas) — OQ-20 stays. The shop row uses the payment transaction's shopCode when that
  transaction belongs to the order, else the e-invoice's shopCode (labelled "(theo giao dịch thanh toán)" / "(theo
  HĐĐT)"), else "không đối chiếu (OQ-20)".
- **AD-S3-4 codes to read:** requester code + `snapshot.promotions[].promotionCode` (line- and order-level share that
  list); `discountCode` is a voucher, not a CTKM code, so it is not read. Max 5 is data (`max_promo_codes`), the rest
  is counted in the reply ("còn N mã khác chưa tra"), never dropped silently.
- **AD-S3-5 amount condition vs totalBill** (after vouchers, as R-3); `amountCondition.type` shown nowhere (meaning
  unknown, OQ-19). Status raw, "không đối chiếu".
- **AD-S3-6 date/time formats UNVERIFIED:** promotion fromDate/toDate are compared on their date part (a `Z`-suffixed
  value is shifted +7 h first), hours on `HH:mm`; the FIS invoiceDate is shown as the HĐĐT system's local time (no
  shift) unless `Z`-suffixed. Check on the real order (31438213311794563511195, HĐ 19:57, CTKM changed 16:55) at E2E.
- **AD-S3-7 pack 0.3.0 → 0.4.0** (coordinator); `test_ams_2054_inc031_followups` pin moved with it.
- **AD-S3-8 data_classes unchanged** (order, payment, sales_data, employee_identifier); data_purpose rewritten for the
  two new reads (buyer MST + company name only for company invoices).

## Open / follow-ups

- aegis: deliver `ict-einvoice-read` / `ict-promotion-read` on CI, Console grant for UC-AO-001 (order AgentOS → aegis).
- OQ-18 (status / statusCQT meaning, FIS log masking), OQ-19 (promotion status / amountCondition.type, read-only
  account, audit log per call), OQ-20 (shopCode on the order snapshot) — unchanged.
- Spec R-15 wording vs AD-S3-1 (no text match) — owner to align the spec line.
- `docs/_handoff/digital-worker-factory-stage-0b-gen-mapping.md` not regenerated (needs the workbook; stale on ci).

## Files changed

`docs/specs/_tools/dwf-tool-bindings.json`, `docs/specs/_tools/dwf_catalog.py`, `docs/specs/_tools/dwf_server_notes.py`,
`infra/eks/mcp-mocks.yaml`, `tools/mcp_mock/fixtures/ict-einvoice-read.json` (new), `tools/mcp_mock/fixtures/ict-promotion-read.json` (new),
`services/runtime/workforce_seed/packs/library-ict-sales.json`, `…/packs/drafts/ams-w2-order-payment-investigation.json`,
`…/packs/authoring/ams-w2-order-payment-investigation.json`, `…/packs/ams-w2-order-payment-investigation.json`,
`services/tests/fixtures/workflow_golden/wf_ams_sr_02_1.jsonl`, `…/wf_ams_sr_02_1_broken.jsonl`,
`services/tests/test_s3_w2_sr021.py`, `services/tests/test_s3_w2_sr021_einvoice_promotion.py` (new),
`services/tests/test_ict_sr021_einvoice_promotion_defs.py` (new), `services/tests/test_s3_w2_pack.py`,
`services/tests/test_ict_sales_library_defs.py`, `services/tests/test_ict_sr021_library_defs.py`,
`services/tests/test_mcp_mock_catalog.py`, `services/tests/test_mcp_conformance_checker.py`,
`services/tests/test_ams_2054_inc031_followups.py`, `scripts/e2e/fixtures/pack_goldens.json`,
`docs/integrations/mcp-tool-contracts.html`, `docs/integrations/mcp-requirements.{html,xlsx}`, this handoff.

## Review pass 1 fixes (2026-11-13, coordinator senior review P1-1…P3 + aegis db8ab44 / 2c0af52)

Same production path: binding (`SR-02.1#1` after getPromotionByCode + `column_derive date_rows`,
`column_derive dates_vn`) → draft row #1 regenerated by `_steps` → overlay → finished splice (inputs kept
byte-identical to HEAD, see stage-2 note on the pre-existing widen_contracts drift). Workflow stays **1.3.0**
(not published anywhere yet), pack 0.4.0, library-ict-sales 1.4.0 (the three appended definitions regenerated
from the fixtures; published entries byte-identical).

New step ids: … `s01k_get_promotion_by_code` → **`s01l_date_rows`** → **`s01m_dates_vn`** →
`s01n_promo_conditions` (was s01l) → `s01o_promo_table` (was s01m) → `s01p_check_table` → `s01q_check_facts` →
`s01r_log_trace_handoff` → s02…

| Finding | Fix |
|---|---|
| P1-1 date-only compare | `Ngày giờ hiệu lực` compares full VN `yyyy-MM-dd HH:mm` (order creation vs fromDate / toDate); a toDate at exactly 00:00 VN means that whole day (AD-S3-9). Goldens `promotion_local_end_same_day` (ends 09:59, order 10:00), `promotion_utc_dates_end_same_day` (Z, ends 09:30 VN). |
| P1-2 Z dates / unparsable | Expressions may not parse a non-literal text (`expr_language`: "dt_of chỉ nhận text literal…"), so every vendor date (invoice official / temporary, CTKM from / to, shop windows) goes through the DECLARED `ISO8601` column format (#1874): `s01l_date_rows` lists the texts (the order's own `createdDate` FIRST, so the column is never all-unreadable and one bad vendor date can't fail the step), `s01m_dates_vn` parses them (`column_formats {"iso": "ISO8601"}`) and renders VN time. An offset / Z is honoured; no offset = UTC (platform convention, `dt_in_zone` doc) — AD-S3-6 revised; fixtures moved to UTC values. Unreadable ⇒ empty ⇒ the row is "không đối chiếu", the invoice date shows "<raw> (không đọc được ngày)". Goldens: KM-MOCK-01 now Z dates (đạt), `promotion_unreadable_date` (KM-MOCK-10). |
| P1-3 output types | Fixture schema follows the aegis openapi DTO, permissive where unverified: `amountCondition` nullable object, `type` string\|integer, min/max number\|string; `itemInputs.quantity` number\|string; `itemInputExcludes` items string\|null; channels / orderTypes / paymentForms / tenures items string\|integer\|null; quota number\|string. Einvoice keys unchanged (DTO integers kept, form string\|integer). |
| aegis db8ab44 / 2c0af52 | + `regionConditions[{regionCode, provinceCode}]`, `quota{quantity, limitQuantityShop}`, `itemInputs[{itemCode, categoryCode, brandCode, quantity}]`; unknown code ⇒ amountCondition null. |
| P2-1 0 bounds | min / max ≤ 0 (or unreadable) = no bound (`test_a_zero_amount_bound_is_no_bound`). |
| P2-2 unchecked rows | `Vùng áp dụng` and `Quota (số suất)` rows whenever the CTKM sets them ("không đối chiếu", no order-side data); a category / brand item makes `Sản phẩm áp dụng / loại trừ` "không đối chiếu" unless an order SKU matches an item code; shop windows (`shopConditions[].fromDate/toDate`) honoured for the matched shop. Reply wording: "đạt các điều kiện đối chiếu được; chưa đối chiếu: …"; promotions separated by " \| ". Golden `promotion_region_quota_category` (KM-MOCK-11). |
| P2-3 hours | `H:mm` / `HH:mm[:ss]` normalised to `HH:mm`; unreadable ⇒ "không đối chiếu". Golden `promotion_hour_not_met` ("8:00"–"9:00"). |
| P2-4 goldens | + `promotion_read_error` (403 ⇒ "chưa đọc được cấu hình CTKM: <server reason>"), `promotion_quantity_not_met`, `promotion_shop_unknown` (no transaction, both invoice reads fail ⇒ shop "không đối chiếu (OQ-20)"), `promotion_shop_from_payment_transaction`, the date cases above, `einvoice_official_without_number_temp_error` (mock modes `__no_number__` / `__error__`). |
| P3 wording | Unread reasons: both reads errored (+ official error excerpt) · official answered without a number + temporary unreadable (+ its error excerpt) · official error + temporary empty · official without number + temporary empty. Error excerpts (≤ 200 chars) are shown, never matched. |

Golden: **30 cases** (+10), `_broken` 1. Tests: `test_s3_w2_sr021_einvoice_promotion.py` 28, `test_ict_sr021_einvoice_promotion_defs.py` 8, `test_s3_w2_sr021.py` 19 (step renames only).

- **AD-S3-6 (revised):** vendor dates use the platform's declared ISO-8601 reading (no offset = UTC). UNVERIFIED for FIS and the promotion service — check on order 31438213311794563511195 (HĐ 19:57, CTKM changed 16:55) at E2E; if they send VN local time without offset, the fix is the declared format, not the expressions.
- **AD-S3-9:** a CTKM / shop `toDate` at exactly 00:00 VN is read as the end of that day (23:59).
- **AD-S3-10:** a CTKM read error shows the server's reason text (≤ 200 chars) in the table and reply; the same for invoice read errors. Display only.

### Review pass 1 — gate (2026-11-13, local, no infra)

- Golden on the fake engine: `wf_ams_sr_02_1` 30 cases exit 0 (`test_the_golden_passes_every_r8_gate[wf_ams_sr_02_1-fptshop]`,
  decision_strict 1.0 — PASSED); `_broken` exit 1 (decision_strict 0.0 — PASSED).
- pytest `--noconftest`: test_s3_w2_sr021_einvoice_promotion 28 · test_ict_sr021_einvoice_promotion_defs 8 · test_s3_w2_sr021 19 — all passed.
- Red-when-reverted (finished pack mutated, restored, md5 unchanged): unmutated 41 passed; date-only compare → 3 red;
  unreadable date = đạt → 2 red; max 0 as a bound → 12 red; hours not normalised → 1 red; category item = đạt → 3 red;
  P3 wording reverted → 2 red; region row dropped → 2 red.
- 39-file related set + the 2 new files, branch vs clean `origin/ci`: 30 failed / 29 errors / 1656 passed; failing LIST
  identical to ci minus `test_mcp_tool_contracts_doc::…current` (fixed) — no net-new red.
- pack_lint W2 + library 0 findings; `check_pack_versions --base origin/ci` rc 0; ruff clean; docs/integrations
  regenerated (62 systems, 177 tools), second run same md5; secret scan CLEAN; other W2 workflows identical to HEAD
  (finished, draft, overlay — only `wf_ams_sr_02_1` differs).

Chưa kiểm: EKS pytest — tạm miễn G13 (local-overrides). Chưa kiểm: real date / time formats of FIS and the promotion service (AD-S3-6).

## Review pass 2 fixes (2026-11-13, coordinator review N1–N6)

| Finding | Fix |
|---|---|
| N1 [P1, generic] pandas 2.3.3 `to_datetime(format="ISO8601", utc=True)` lets an offset-less value inherit the nearest offset above it | `services/runtime/datetime_util.py`: new `parse_iso8601_utc` (+ `ISO_OFFSET_RE`) parses offset-bearing and offset-less values APART (offset converted exactly, none = UTC — the declared convention), index / order kept; `parse_series(…, "ISO8601")` uses it. Same bug class fixed in the other direct caller `services/runtime/operations/_time_window_match.py::_parse_times` (reconcile time windows). Tests `test_derive_date_format.py::test_parse_series_iso8601_reads_each_value_by_its_own_offset` (4 column orders) + `::test_the_reconcile_time_column_reads_each_value_by_its_own_offset`: 4 red with the HEAD module, green now. |
| N2 [P1] offset-less vendor dates assumed UTC | `s01l_date_rows` declares `has_offset` per text (regex `(Z\|[+-]\d\d:?\d\d)$`); `s01m_dates_vn` gives `vn_a` (ISO convention, no offset = UTC, via `dt_in_zone(iso, run_zone)`) and `vn_b` (an offset-less value read as the run zone's wall clock; = `vn_a` when an offset exists). `s01n` decides date rows, shop windows and hour rows under BOTH readings: a verdict only when they agree, else "không đối chiếu (múi giờ nguồn chưa xác minh)"; the required text shows the raw value "(chưa rõ múi giờ)" when the readings differ. Invoice date: with an offset → exact VN time; without → raw text "(chưa rõ múi giờ)", never converted. Generic: expressions over the declared flag, no per-case code. |
| N3 [P2] midnight end | AD-S3-9 applied per reading (a 00:00 end is the whole day under the reading that produces it); readings disagree ⇒ "không đối chiếu". |
| N5 [P3] | New expressions use `dt_in_zone(…, run_zone)` (the workflow declares `tenant_timezone`), not `dt_add(hours=7)`; `Số lượng tối thiểu` đạt only when EVERY matched line meets its quantity, an unreadable required quantity ⇒ không đối chiếu; `Giá trị hoá đơn` with a non-numeric totalBill ⇒ không đối chiếu (`num()` turns text into 0, so numeric-ness is a regex). |
| N6 [P3] | KM-MOCK-12 `amountCondition {}` ⇒ "không yêu cầu", đạt. |

Fixture additions (data only): promotion KM-MOCK-12…17 (empty amount condition; offset-less end at local midnight;
+07:00 ends 09:59 / 10:30; offset-less end 09:30 read after a +07:00 value; hours 09:00–11:00); einvoice mode
`__plus7__`; ict-order-read `getOrderCheckSnapshot` mode `__offsetless_created__` (+ one `_comment` line; schema, select
and earlier cases unchanged).

Golden: **36 cases** (+6): `promotion_empty_amount_condition`, `promotion_offsetless_local_midnight_end` (readings
disagree ⇒ không đối chiếu), `promotion_plus7_end_before_order` (không đạt, exact), `promotion_plus7_end_after_order`
(đạt, exact), `promotion_hours_readings_disagree`, `mixed_offsets_in_one_date_column` (offset-less order time, +07:00
invoice, offset-less KM-MOCK-16 and Z KM-MOCK-01 in one parsed column: KM-MOCK-16 "không đối chiếu (múi giờ…)", which
the leaking parser turns into "không đạt" — the golden is red with the HEAD `datetime_util`).

- **AD-S3-11 (supersedes AD-S3-6):** a vendor date / hour WITHOUT an offset is not assumed to be in any zone: it is
  decided under both readings (UTC and the run's zone) and only an agreeing verdict is given; an offset / Z is converted
  exactly. To be replaced by a declared per-source zone once the E2E on order 31438213311794563511195 (#2044) shows the
  real FIS / promotion formats.
- **AD-S3-9 (revised):** the 00:00-end rule is applied per reading; disagreement ⇒ "không đối chiếu".

### Review pass 2 — gate (2026-11-13, local, no infra)

- Golden on the fake engine: `wf_ams_sr_02_1` 36 cases exit 0, decision_strict 1.0
  (`test_the_golden_passes_every_r8_gate[wf_ams_sr_02_1-fptshop]` PASSED); `_broken` exit 1, decision_strict 0.0 (PASSED).
- pytest `--noconftest`: test_s3_w2_sr021_einvoice_promotion 34 · test_ict_sr021_einvoice_promotion_defs 8 ·
  test_s3_w2_sr021 19 — all passed.
- Red-when-reverted: date verdict from the UTC reading only → 3 red; from the VN reading only → 3 red; offset-less invoice
  date converted → 2 red; hour verdict from one reading → 2 red; one matched line enough → 1 red; midnight rule off → 2
  red; HEAD `datetime_util` → golden red (mixed case) + 4 unit tests red.
- `datetime_util` callers (`_derive_dates`, `_intake_verify_blockers`, `_time_window_match`; tests derive_date_format,
  reconcile_time_window, ams_log_trace golden / pack / support view, expr_run_zone, intake_verify_fixes,
  kb_faq_quality_metrics, onboarding_eval_set_generator): branch 232 passed / 19 errors (PG) vs HEAD module 228 passed + the
  4 new tests red / 19 errors — no other difference.
- 39-file related set + new + caller files vs clean `origin/ci`: 30 failed / 29 errors / 1885 passed; failing list ⊂ ci's
  (only `test_mcp_tool_contracts_doc::…current` left, now green) — no net-new red.
- pack_lint 0 · check_pack_versions rc 0 · ruff clean · docs/integrations regenerated (62 / 177), second run same md5 ·
  secret scan CLEAN · other W2 workflows identical to HEAD (finished, draft, overlay).

Chưa kiểm: EKS pytest — tạm miễn G13 (local-overrides). Chưa kiểm: real FIS / promotion date formats (AD-S3-11, #2044).
Files changed in pass 2 (beyond pass 1's list): `services/runtime/datetime_util.py`,
`services/runtime/operations/_time_window_match.py`, `services/tests/test_derive_date_format.py`,
`tools/mcp_mock/fixtures/ict-order-read.json` (one mode + comment).

## Review pass 3 fixes (2026-11-13, coordinator review F1–F3)

| Finding | Fix |
|---|---|
| F1 [P1] the order's createdDate read one way only | `s01n_promo_conditions` reads the order time like a vendor date: input `created_raw` (the snapshot text) + `created_off` (same offset rule as the date rows); `created_reads` = [VN date-time, UTC time of day] per reading — one reading (`dt_in_zone(created, run_zone)`) when the text carries an offset / Z, else also its wall clock read as the run's zone (UTC time of day via the zone's hour offset `zone_h` = `dt_hours_between(created, created_vn)`). `rows_date`, `rows_shop` and `rows_hour` compute a verdict for EVERY combination of order reading × vendor reading and give it only when all agree, else "không đối chiếu (múi giờ nguồn chưa xác minh)"; `actual` shows both order readings ("tạo đơn 04/11/2026 17:00 (nếu giờ nguồn là UTC) hoặc 04/11/2026 10:00 (nếu là giờ VN)"). The rest of the workflow (check_facts, log age) keeps the OMS ISO convention, unchanged. |
| F2 [P2] hours-only offset `+07` | `datetime_util.ISO_OFFSET_RE` = `[T ]\d{2}:\d{2}(:\d{2})?(\.\d+)?(Z\|[+-]\d{2}(:?\d{2})?)$` (a time part is required so a bare date `2026-11-04` is never read as offset `-04`); the same rule in `s01l_date_rows.has_offset` and `s01n.created_off`. Test `test_an_hours_only_offset_is_an_offset_and_a_bare_date_is_not` (red with the pass-2 regex). |
| F3 [P2] non-numeric amount bounds | `rows_amount`: a min / max that is not a number (`"1.000.000"`, `"abc"`) ⇒ "không đối chiếu", required shows "<raw> (không đọc được)" (`num()` reads text as 0, so numeric-ness is the regex). |
| P3 non-numeric line quantity | `rows_qty`: a matched order line without a numeric quantity ⇒ "không đối chiếu", actual "chưa có số lượng" (never counted as 0). |

Fixture data: promotion KM-MOCK-18 (ends 04/11 12:00 +07:00), KM-MOCK-19 (minAmount "1.000.000"), KM-MOCK-20 (ends
2026-11-04T10:00:00, no offset); ict-order-read `getOrderCheckSnapshot` modes `__offsetless_created_1000__`
(createdDate 2026-11-04T10:00:00), `__plus7_created__` (2026-11-04T10:00:00+07:00), `__null_line_quantity__` (+ one
`_comment` line; schema, select and earlier cases unchanged).

Golden: **40 cases** (+4): `order_time_offsetless_vs_plus7_end` (the F1 repro ⇒ "không đối chiếu (múi giờ…)"),
`order_time_plus7_exact` (⇒ đạt, exact), `promotion_unreadable_min_amount`, `order_line_quantity_missing`.
`mixed_offsets_in_one_date_column` now uses KM-MOCK-20: with the order time read both ways, KM-MOCK-16 no longer
distinguished a leaking parser (the golden passed with the HEAD `datetime_util`); KM-MOCK-20 is "đạt" under every
reading and turns "không đối chiếu" if the +07:00 leaks — red again with the HEAD module.

- **AD-S3-12 (extends AD-S3-11):** the order's own createdDate is treated like a vendor date — without an offset it is
  read both ways and a date / shop-window / hour verdict needs all reading combinations to agree; with an offset / Z it is
  exact. Same switch-over to a declared per-source zone after #2044.

### Review pass 3 — gate (2026-11-13, local, no infra)

- Golden on the fake engine: `wf_ams_sr_02_1` 40 cases exit 0, decision_strict 1.0 (PASSED); `_broken` exit 1,
  decision_strict 0.0 (PASSED).
- pytest `--noconftest`: test_s3_w2_sr021_einvoice_promotion 36 · test_ict_sr021_einvoice_promotion_defs 8 ·
  test_s3_w2_sr021 19 · test_derive_date_format 76 — all passed.
- Red-when-reverted: order time read one way only (F1) → 2 red; non-numeric bound ignored (F3) → 2 red; missing line
  quantity counted as 0 (P3) → 2 red; pass-2 offset regex (F2) → the hours-only unit test red; HEAD `datetime_util` →
  golden red (mixed case) + 5 unit tests red.
- Related set + new + `datetime_util` caller test files vs clean `origin/ci`: 30 failed / 29 errors / 1896 passed; no
  failing test that is not also failing on ci.
- pack_lint 0 · check_pack_versions rc 0 · ruff clean · docs/integrations regenerated (62 / 177), second run same md5 ·
  secret scan CLEAN · other W2 workflows identical to HEAD (finished, draft, overlay).

Chưa kiểm: EKS pytest — tạm miễn G13 (local-overrides). Chưa kiểm: real FIS / promotion / OMS-snapshot date formats (#2044).

## Review pass 4 fixes (2026-11-13, coordinator review N1–N5)

| Finding | Fix |
|---|---|
| N1 [P2] offset spellings pandas reads but the rule did not (`… +07:00`, `…+07:00:00`) still leaked | `datetime_util.parse_iso8601_utc` parses in bulk only values whose kind is certain — `ISO_OFFSET_RE` (offset-bearing, now with one optional blank before the offset) or the new `ISO_NAIVE_RE` (date / date-time with certainly no offset); every other value (`…+07:00:00`, a non-string) is parsed ALONE (`_one_iso8601_utc`), by position, so nothing can borrow an offset. Values are stripped of surrounding blanks. Tests `test_no_spelling_of_an_offset_leaks_into_an_offset_less_neighbour` (3 spellings) — red on the pass-3 module. The pack patterns (`s01l_date_rows.has_offset`, `s01n.created_off`) are the same regex (`test_the_pack_offset_rule_is_the_platform_one` compares them). |
| N2 [P3] | `created_text` / `created_tod_text`: a createdDate that is present but unreadable reads "<raw> (không đọc được)", not "chưa có" (unit test; in a real run an unreadable createdDate already fails the ISO-8601 column of the step loudly — single row, all unreadable). A matched shop listed without its own window is "đạt" whatever the order time (unit test with no order reading + golden `promotion_matched_shop_without_window`). |
| N3 [P3] | Python and pack classify alike: both strip blanks (the pack via `regex_extract(…, '^\\s*(.*?)\\s*$', 1)`, the expression language has no `.strip()`); upper-case `Z` only, since pandas cannot parse a lower-case `z` (such a value is unreadable, not offset-bearing) — `test_the_offset_rule_matches_what_pandas_parses`. |
| N4 [P3] bare dates | `s01l` marks `bare` (`^\d{4}-\d{2}-\d{2}$`); a bare fromDate / toDate / shop bound is shown "dd/MM/yyyy (chỉ có ngày)" and compared by calendar day against each order reading; it stays inconclusive only when the order's own day differs between its readings (the all-combinations rule). Bare invoice dates read "(chỉ có ngày)" too. Goldens `promotion_bare_dates_same_order_day` (đạt) and `promotion_bare_dates_order_day_ambiguous` (order 2026-11-04T20:00:00 without offset = 05/11 or 04/11 ⇒ không đối chiếu). |
| N5 [P3] | dead `created_t` removed. |

Fixture data: promotion KM-MOCK-21 (shop SHOP-MOCK-01 without its own window), KM-MOCK-22 (bare dates 2026-11-01 –
2026-11-04); einvoice mode `__plus7_spaced__` (invoiceDate `2026-11-04T10:26:00 +07:00`); ict-order-read
`getOrderCheckSnapshot` mode `__offsetless_created_2000__` (+ one `_comment` line).

Golden: **44 cases** (+4): `spaced_offset_in_date_column` (N1: exact 10:26, KM-MOCK-20 đạt — red on the pass-3
`datetime_util`), `promotion_matched_shop_without_window`, `promotion_bare_dates_same_order_day`,
`promotion_bare_dates_order_day_ambiguous`.

Autonomous decisions (numbering as in the spec):
- **AD-S3-11** — offset-less vendor dates / hours decided under both readings (UTC and the run's zone); a verdict only when they agree (pass 2).
- **AD-S3-12** — the order's own createdDate likewise; every combination of order × vendor reading must agree (pass 3).
- **AD-S3-13** — `datetime_util.parse_iso8601_utc` (generic, every ISO-8601 caller: `parse_series`, `_derive_dates`, `_intake_verify_blockers`, `_time_window_match`): offset-bearing / certainly offset-free values in bulk, every other value alone — no offset can leak (passes 2–4).
- **AD-S3-14** — an unreadable number (amount bound, required or order-line quantity, totalBill) ⇒ "không đối chiếu", never read as 0 (passes 2–3).

### Review pass 4 — gate (2026-11-13, local, no infra)

- Golden on the fake engine: `wf_ams_sr_02_1` 44 cases exit 0, decision_strict 1.0 (PASSED); `_broken` exit 1,
  decision_strict 0.0 (PASSED).
- pytest `--noconftest`: test_s3_w2_sr021_einvoice_promotion 41 · test_ict_sr021_einvoice_promotion_defs 8 ·
  test_s3_w2_sr021 19 · test_derive_date_format 80 — all passed.
- Red-when-reverted: bare end bound compared by time (N4) → 2 red; window-less shop needs an order time (N2) → 1 red;
  unreadable order time shown "chưa có" (N2) → 1 red; pass-3 `datetime_util` → golden red (`spaced_offset_in_date_column`)
  + 3 unit tests red (N1 / N3).
- Related set + new + `datetime_util` caller test files vs clean `origin/ci`: 30 failed / 29 errors / 1905 passed; no
  failing test that is not also failing on ci.
- pack_lint 0 · check_pack_versions rc 0 · ruff clean · docs/integrations regenerated (62 / 177), second run same md5 ·
  secret scan CLEAN · other W2 workflows identical to HEAD (finished, draft, overlay).

Chưa kiểm: EKS pytest — tạm miễn G13 (local-overrides). Chưa kiểm: real FIS / promotion / OMS-snapshot date formats (#2044).

## Review pass 5 (final, 2026-11-13) — orchestrator fix

- Verdict: 0 P0–P1. [P2] fixed by the orchestrator: `parse_iso8601_utc` returned real datetime columns
  (`datetime64` dtype, or `datetime`/`Timestamp` objects such as Excel cells) through the per-value
  path (~15 s per 100k rows in `reconcile` `time_fields`). Now a datetime64 column is converted in one
  call and datetime/Timestamp objects are parsed in bulk (naive = UTC, as before). Test
  `test_datetime_values_are_parsed_in_bulk_not_one_by_one` (0 single-value parses) — red when the fix
  is reverted. Local: 154 passed (derive_date_format, reconcile_time_window, SR-02.1 files).

## Pass 6 — owner decision 2026-11-14: ICT API times are UTC (AD-S3-15, supersedes AD-S3-11 / AD-S3-12)

Owner: "giờ ở api là timezone +0 cần quy về +7". The dual timezone reading is replaced by ONE declared reading:
an offset-less API time is UTC, an offset / `Z` is honoured, everything is shown and compared in VN time
(`dt_in_zone(…, run_zone)`). `wf_ams_sr_02_1` stays 1.3.0, pack 0.4.0 (unreleased; `check_pack_versions` rc 0).

| Where | Change |
|---|---|
| `s01l_date_rows` | rows `{text, iso, bare}` — the offset flag is gone (nothing needs it). |
| `s01m_dates_vn` | only `vn_a` = `dt_in_zone(iso, run_zone)` (the declared ISO-8601 column: no offset = UTC). |
| `s01n_promo_conditions` | `created_reads` = ONE reading `[VN 'yyyy-MM-dd HH:mm', UTC 'HH:mm']`; `created_off`, `zone_h`, `date_b` deleted (`date_bare` renamed `day_only`); `created_text` / `created_tod_text` = the VN time only (unreadable ⇒ "<raw> (không đọc được)"). Date-window and shop-window rows use one reading (`fa` / `ta`); kept: "(chỉ có ngày)" with calendar-day compare, "(không đọc được)", unreadable ⇒ "không đối chiếu", the 00:00-end rule (AD-S3-9). |
| `rows_hour` | `fromHour` / `toHour` are a UTC window: compared with the order's UTC time of day (`created_reads[0][1]`), wrap-around kept; shown converted to VN with the label "(giờ VN)". |
| `s01q_check_facts` | `einv_date_vn`: an offset-less invoice date is converted to VN; a bare date "(chỉ có ngày)"; `date_off` deleted. |
| `datetime_util` | generic `parse_iso8601_utc` kept (no leak; no offset = UTC); only a docstring line about the pack sharing the regex removed (the pack no longer classifies offsets). |
| fixtures | comments only (mock data unchanged): ict-einvoice-read / ict-promotion-read / ict-order-read describe the UTC rule. |
| spec `docs/specs/ams-sr-02-1-aegis.html` | Changelog 2026-11-14; AD-S3-11 / AD-S3-12 marked "[Đã thay bằng AD-S3-15, 2026-11-14]"; new AD-S3-15 citing the owner decision, with the #2044 note (source zone declared UTC, still confirm on the real E2E order 31438213311794563511195). |

**Hour-window approach:** the window stays in UTC for the comparison (string compare of `HH:mm` against the order's
UTC time of day, `lo > hi` = overnight). For display each bound is converted with plain hour arithmetic
`('0' + str((int(x[:2]) + col['vn_offset_h']) % 24))[-2:] + x[2:]`. `vn_offset_h` = `int(dt_hours_between(created,
created_vn))` — the run zone's offset read from the order's own instant (7 for Asia/Ho_Chi_Minh), so the +7 is not
hard-coded; it falls back to 7 only when the order time is unreadable (then the hour row is "không đối chiếu" anyway).
Defaults 00:00 / 23:59 (UTC) display as "07:00–06:59 (giờ VN)". `dt_at_time` was not usable (it accepts only a clock
literal), so arithmetic it is — no other workaround.

Golden (44 cases, same count; 4 renamed, expectations single-reading):
`promotion_offsetless_utc_midnight_end` (KM-MOCK-13: UTC midnight = 07:00 VN ⇒ không đạt) ·
`promotion_hours_utc_window` (KM-MOCK-17 09:00–11:00 UTC = "16:00–18:00 (giờ VN)", order 03:00 UTC ⇒ không đạt) ·
`order_time_utc_vs_plus7_end` (order 2026-11-04T10:00:00 = 17:00 VN vs 12:00 +07:00 ⇒ không đạt) ·
`promotion_bare_date_order_next_vn_day` (order 2026-11-04T20:00:00 UTC = 05/11 03:00 VN — the conversion changes the VN
date — vs bare toDate 2026-11-04 ⇒ không đạt). `mixed_offsets_in_one_date_column` and `spaced_offset_in_date_column` now
use KM-MOCK-16 (ends 09:30 UTC = 16:30 VN ⇒ đạt; a leaked +07:00 would end it at 09:30 VN ⇒ không đạt) — both red with
the HEAD `datetime_util`. Explicit +07 / Z: `order_time_plus7_exact`, `promotion_plus7_end_*`, KM-MOCK-01 / 08 (Z).
Bare dates: `promotion_bare_dates_same_order_day`.

### Pass 6 — gate (2026-11-14, local, no infra)

- Golden on the fake engine: 44 cases exit 0, decision_strict 1.0 (`test_the_golden_passes_every_r8_gate[wf_ams_sr_02_1-fptshop]`
  PASSED); `_broken` exit 1, decision_strict 0.0 (PASSED).
- pytest `--noconftest`: test_s3_w2_sr021_einvoice_promotion 44 · test_ict_sr021_einvoice_promotion_defs 8 ·
  test_s3_w2_sr021 19 · test_derive_date_format 81 — all passed.
- Red-when-reverted: hours compared in VN instead of UTC → 3 red; hour window shown unconverted → 2 red; offset-less
  date read as VN wall clock → 9 red; HEAD `datetime_util` → golden red (mixed + spaced cases).
- Related set + new + `datetime_util` caller test files vs clean `origin/ci`: 30 failed / 29 errors / 1909 passed; no
  failing test that is not also failing on ci.
- pack_lint 0 · check_pack_versions rc 0 · ruff clean · docs/integrations regenerated (62 / 177), second run same md5
  (no change) · secret scan CLEAN (incl. the spec) · other W2 workflows identical to HEAD (finished, draft, overlay) ·
  `grep` for "múi giờ nguồn chưa xác minh", "chưa rõ múi giờ", "vn_b", "date_b", "created_off" in the W2 pack
  (finished / draft / overlay), the SR-02.1 tests and goldens, the ICT fixtures: 0 hits.

Chưa kiểm: EKS pytest — tạm miễn G13 (local-overrides). Chưa kiểm: the real FIS / promotion / OMS-snapshot formats (#2044).
