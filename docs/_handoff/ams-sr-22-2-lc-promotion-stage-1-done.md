# ams-sr-22-2-lc-promotion — Stage 1 done (design + aegis MR), build NOT started

> Issue **#2090** (milestone `backlog` until the build stage writes its spec, claimed `status::doing`) · branch
> `feat/2090-ams-sr-22-2-lc-promotion` (from `origin/ci` 2026-11-14) · worktree `tmp/wt-2090`. Use case **SR-22.2
> «Check thông tin khuyến mãi»**, chain Long Châu (Jira project TADS). Shape precedent: SR-22.3 `wf_ams_sr_22_3`
> (#2077, `docs/_handoff/ams-sr-22-3-aegis*.md`). ICT twin: SR-23.2 (#2084, `wf_ams_sr_23_2`, goes FIRST in the W2
> pack). aegis MR: **aegis !219** `feat/lc-promotion-read` (reviewer luannhq, NOT merged).
> This branch holds docs only. No pack edit until #2084 / #2085 are merged into `ci` (ROOT T: same file in flow order).

## Next step (resume here on any machine)

1. Check prerequisites: `glab issue view 2084` + `glab issue view 2085` closed / merged into `ci`; aegis
   `glab -R frt-public-projects/ecc-public/aegis mr view 219` merged and delivered to CI; Console grant
   `lc-promotion-read` for the AgentOS AMS use case(s) (UC-AO-001 / UC-LC-001, as `lc-rsa-order-invoice-read`).
2. Rebase: `git -C tmp/wt-2090 fetch origin && git -C tmp/wt-2090 rebase origin/ci`.
3. Read what #2084 shipped: `wf_ams_sr_23_2` steps, its conclusion rows, the shared OMS step table, and whether the
   condition-comparison rules are a reusable table (they must be: SR-22.2 reuses them with LC rows, no second path).
4. Write spec `docs/specs/ams-sr-22-2-lc-promotion.html` (from `_template.html`, owner approves with
   `approve spec ams-sr-22-2-lc-promotion`), then `bash scripts/gitlab/claim.sh 2090 --spec ams-sr-22-2-lc-promotion`
   (moves the milestone), then build per §Build plan.

## ROOT design review (≤10 lines)

- **Gap:** no LC promotion check exists; AMS reads the order (RSA Thuốc) then each promotion on the Promotion Thuốc web.
  aegis had no tool for LC promotions (`ict-promotion-read` is FPT Shop, another upstream).
- **Evidence:** order side `lc-rsa-order-read getOrderHistory.promotions[].{promotionCode,promotionName,discountCode,
  discount,itemCodeRoot,quantity}` (already live); promotion side `longchau/promotion-service`
  `PromotionController.cs:25-52,119-126` (list filter + conditions by id, Promotion.View), `QueryBuilder.cs:37,49-170`
  (`code_eq`, skipCount default 1), DTOs `PromotionDto.cs`, `PromotionConditionDetailDto.cs`; CI Kong route
  `/lc-promotion-service` answers 401 without token (checked 14/11).
- **Invariants:** one source per fact (order facts = getOrderHistory; promotion config = lc-promotion-read; time on
  order = order `createdDate`); canonical path = SR-22.3/SR-23.2 W2 shape (ticket facts → order read → per-code read →
  check table → `rule_table_decision` → `ams_w2_conclusions` → `table_evidence_image` → `workflow_handoff` W1-02);
  condition comparison rules = data shared with SR-23.2 (LC rows), no LC-only code; files not touched = ICT rows,
  aegis lc-rsa-ecom-api (no widened select, incident !88).
- **Done =** golden `wf_ams_sr_22_2` ≥ 10 strict cases + broken rc 1, W2 tests failing list ⊆ `origin/ci` baseline,
  E2E on ci-agentos with a real TADS ticket + real LC order with a promotion (needs SSO + Promotion.View).

## Business flow (sheet rows 179-182) → workflow `wf_ams_sr_22_2` (tenant `long_chau`, read-only)

| Sheet step | AMS does | Workflow step (SR-22.3 template) | Tool / fields |
|---|---|---|---|
| 4.1 Jira | ticket must have: số đơn, mã user thao tác, list mã/tên cơ cấu KM + thời gian áp dụng, mong muốn | `s00a` jira read · `s00b` ticket facts: `code` `^\d{23}$`, `asked_codes[]` (KM codes in text, `^[A-Za-z0-9_-]{1,40}$` per token — also the aegis-side guard for the Dynamic LINQ filter, see aegis !219 note 3), `asked_user`, `asked_time`, `missing[]` | Jira `jira_get_issue` (owner connection, #2057). No / bad order code ⇒ `missing_info` Bước 8 (list missing items) |
| 4.2 RSA Thuốc › Lịch sử đơn hàng | giờ tạo, user thao tác, list mã/tên cơ cấu KM trên đơn, giờ hoàn tất | `s01a` getOrderHistory (for_each 1, Monitor SSO `item_actor_sso`, `on_item_error: continue`) · `s01b` order facts: `created` (`createdDate`), `completed` (timeline status 4 `originTime` only, AD-8 of SR-22.3), `created_by` (`employees[step=1]` else `createdBy`), `promos[]` = distinct `promotionCode` + name + discount sum + lines (`itemCodeRoot`, quantity), `voucherSerials` (count only) | `lc-rsa-order-read.getOrderHistory` |
| 4.3 Promotion Thuốc › Danh sách CTKM | per code: hiệu lực, user + giờ cập nhật, CTKM loại trừ, điều kiện đầu vào (SP áp dụng, kênh, SP loại trừ), điều kiện đầu ra | `s02a` findPromotionByCode for_each code in (order codes ∪ asked codes), max = table limit · `s02b` getPromotionConditionById for_each found id · `s02c` promo facts | aegis **!219** `lc-promotion-read`: `findPromotionByCode(promotionCode)` → `totalCount`, `items[].{id,code,name,status,fromDate,toDate,fromHour,toHour,promotionExclude,channelIds,channelName,activeShops[].shopCode…,updateBy,lastModificationTime,…}`; `getPromotionConditionById(id)` → `input/output.{include[].value[].{qualifierCode,qualifierName,operatorCode,operatorName,value,quantity,unit},exclude[],drugAttrExclusions}` |
| 4.4 Jira ghi | ảnh toàn bộ thông tin, đính kèm | `s03c` evidence image · `s03d` ticket text · `s03e` hand-off W1-02 (attach + comment after AMS approval) | — |
| Bước 5 / 8 | PL1.1, Assignee RSA TrungTM7 / phản hồi | `ams_w2_conclusions` SR-22.2 rows (PL1.1; assignee empty ⇒ W1-02 `ams_assignee_by_pl` TADS·PL1.1 = DungDV18 — sheet says TrungTM7 ⇒ OQ-1) | — |

### Comparison rules (deterministic, per promotion code; data table, reused from SR-23.2 where the fact exists)

| Check | Fact row | Result |
|---|---|---|
| on_order | asked code ∈ order `promos[]` | `khớp` / `không có trên đơn` (asked but absent: the core SR-22.2 complaint "KM không lên đơn") |
| found | `totalCount ≥ 1` | 0 ⇒ "không tìm thấy CTKM" (no further checks); > 1 ⇒ "trùng mã", show all, no conclusion on it |
| status | `status` 1/2/3 (`PromotionStatusEnum.cs`: Khởi tạo / Còn hiệu lực / Hết hiệu lực) | status at call time only (config may have changed — say so) |
| in_window | order `createdDate` ∈ [`fromDate`,`toDate`] and hour ∈ [`fromHour`,`toHour`] when set | `trong hiệu lực` / `ngoài hiệu lực` / `không đối chiếu` (time zone unknown — see Gaps 3) |
| changed_after | `lastModificationTime` > order `createdDate` | "CTKM đã sửa sau khi tạo đơn lúc … bởi NV `updateBy`" ⇒ config read now may differ from config at order time |
| excluded_together | another code on the same order ∈ this code's `promotionExclude` | `loại trừ nhau` (names both) |
| shop | order `shopCode` ∈ `activeShops[].shopCode` (list non-empty) | `shop không áp dụng` / `không giới hạn shop` |
| products | order line `itemCodeRoot` vs `input.include` rows whose `qualifierCode` means SKU, and `input.exclude` | **only when the qualifier→meaning table has the code** (Gaps 2); otherwise `không đối chiếu`, rows shown raw |
| channel | order `orderChanel` vs `channelIds` | `không đối chiếu` until a channel-id mapping table exists (Gaps 2) |
| output | `output.include` shown (gift / discount), compared with order `discount` only as text | never computed |

Conclusions (exclusive, `rule_table_decision`): `missing_info` (Bước 8) · `order_not_found` (403 / item error, Bước 8,
quote error) · `promotion_read_failed` (aegis error, e.g. 403 no Promotion.View — quote, never conclude on config) ·
`promotion_not_found` · `promotion_not_on_order` · `promotion_conflict` (any check failed: out of window, excluded
together, shop not applicable, inactive) · `promotion_changed_after_order` (only changed_after, others pass) ·
`promotion_ok` (all comparable checks pass; uncomparable ones listed). All except missing_info / order_not_found /
promotion_read_failed ⇒ PL1.1 + image.

### Evidence image

Header: Mã đơn · Nhà thuốc · Giờ tạo · Giờ hoàn tất · Mã NV tạo · Kênh đơn. Grid one row per code: Mã CTKM · Tên · Trên
đơn (có/không) · Trạng thái · Hiệu lực (từ–đến, giờ) · Cập nhật cuối (mã NV, giờ) · CTKM loại trừ trên cùng đơn ·
Shop áp dụng · SP áp dụng / loại trừ (rút gọn, "không đối chiếu" khi chưa có bảng nghĩa) · Kết quả. Note: "Đọc từ RSA
(lc-rsa-ecom-api) và Promotion (lc-promotion-service) qua aegis lúc chạy lượt …; cấu hình CTKM là lúc chạy, không phải
lúc tạo đơn." No customer data, no employee names.

### Chat phrasings

"check khuyến mãi đơn 8000…", "đơn LC 8000… không lên CTKM ABC123", "kiểm tra CTKM PMH trên đơn nhà thuốc 8000…",
"voucher/PMH không áp được đơn 8000…", "bỏ tick CTKM / gỡ CTKM trên đơn 8000… do ai" (→ the 'who' part is SR-22.1 log
trace: answer gives the order facts and points to SR-22.1, never guesses). Negative: "log cấp phát HĐĐT" (SR-22.3),
"ai huỷ đơn" (SR-22.1). W1 keywords (sheet col J): Chọn Khuyến Mãi, Khuyến Mãi, CTKM, PMH, Voucher, Check thông tin
CTKM, Check thao tác, Thao tác gỡ CTKM, Bỏ tick CTKM — TADS-scoped rows (`project` column, as SR-22.3); "Voucher" alone
collides with INC-15.1 (voucher of a cancelled order) ⇒ weight < 1 and `all_of` with CTKM/khuyến mãi.

## Gaps (sheet needs it, no API returns it)

1. **"Thời gian áp dụng trên đơn"** per promotion line: OMS stores `OrderPromotion.CreatedDate`
   (RAI `gitlab:10940` (FRTTMO.OMSAPI) `src/FRTTMO.OMSAPI.Domain/Model/OrderPromotion.cs:8-47`) but `getOrderHistory` does not select it,
   and it is not verified in a real answer. Design uses order `createdDate` (one source). If the owner needs the line
   time: a SIBLING aegis tool on `lc-rsa-order-read` (never widen the existing select — consumers pin
   `additionalProperties:false`, incident !88), after a real answer shows the field.
2. **Meaning of `qualifierCode` / `operatorCode`** (SKU? category? channel?) and of `channelIds` — not in the DTOs read;
   need the Promotion qualifier catalogue (`QualifierController`, `api/qualifier`) — next aegis tool only if AMS needs
   automatic product/channel checks. Until then: shown raw with qualifierName, "không đối chiếu".
3. **Time zone** of `fromDate/toDate/lastModificationTime` (DateTime without offset) and `createdDate` — unchecked;
   compare only when both sides are known to be the same zone, else `không đối chiếu` (ICT lesson: API times are UTC).
4. **Config at order time** — the service returns current config only; `changed_after` makes it visible.
5. Employee names — cut by aegis; codes only.
6. Search by SĐT / mã đơn thuốc — order code only (as SR-22.1).

## Test cases (golden, synthetic `99001…`, add-only rows in `tools/mcp_mock/fixtures/lc-rsa-order-read.json` + new mock `lc-promotion-read.json`)

a missing order code → missing_info · b 403 order → order_not_found · c order with 1 code, active, in window, shop ok →
promotion_ok · d asked code not on order → promotion_not_on_order · e code unknown (totalCount 0) → promotion_not_found
· f order date after toDate → promotion_conflict (ngoài hiệu lực) · g two codes on order excluding each other →
promotion_conflict (loại trừ) · h lastModificationTime after order → promotion_changed_after_order with updateBy · i
aegis 403 on findPromotionByCode → promotion_read_failed quoting the error · j totalCount 2 → "trùng mã" · k shop not in
activeShops → promotion_conflict · l asked code with a `"` or `.` → rejected at ticket facts (never sent) · broken: c
expected promotion_conflict.

## Build plan — agentos files the build stage edits (after #2084/#2085 merge + aegis !219 delivered)

- `services/runtime/workforce_seed/packs/library-lc.json` (bump; skills `mcp_lc_promotion_read_find_promotion_by_code@1.0.0`,
  `mcp_lc_promotion_read_get_promotion_condition_by_id@1.0.0`, output schemas = aegis !219 selects).
- `tools/mcp_mock/fixtures/lc-promotion-read.json` (new), `tools/mcp_mock/fixtures/lc-rsa-order-read.json` (ADD-only),
  `infra/eks/mcp-mocks.yaml` (mock Deployment), `docs/specs/_tools/dwf_catalog.py` + `dwf_server_notes.py` (catalog
  rows), `docs/specs/_tools/dwf-tool-bindings.json` (`SR-22.2#0…#n`).
- `services/runtime/workforce_seed/packs/{authoring,drafts,}/ams-w2-order-payment-investigation.json` (workflow +
  server + `ams_w2_conclusions` bump + shared comparison table LC rows) — generated via the INC-21.1 / SR-22.3 path.
- `services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json` (+ `drafts/`): keywords (TADS), route
  SR-22.2 → `wf_ams_sr_22_2`, fields monitor_only, dispatch allowed_targets.
- `services/tests/fixtures/workflow_golden/wf_ams_sr_22_2{,_broken}.jsonl`, new `services/tests/test_ams_2090_*.py`,
  `services/tests/test_lc_promotion_library_defs.py`; pins in `test_s3_w2_golden.py`, `test_s3_w2_pack.py`,
  `test_s3_w2_inc032_pack.py`, `test_dwf_debt_generator.py`, `test_mcp_mock_catalog.py`, `test_mcp_conformance_checker.py`
  (same lines as SR-22.3 did).
- `scripts/e2e/fixtures/pack_goldens.json` (row), `docs/integrations/mcp-requirements.{html,xlsx}`,
  `docs/integrations/mcp-tool-contracts.html` (regenerate), `docs/specs/ams-sr-22-2-lc-promotion.html` (new spec).

## Blockers / prerequisites

- aegis !219 review + merge + deliver CI (anh Luân); then Console grant of `lc-promotion-read` to the AMS use case(s).
- AMS staff need **Promotion.View** on the LC Promotion web for their own SSO token (service checks it) — unchecked.
- Real SSO session for E2E (`lc-sso-user`). · #2084 / #2085 merge (same W2 pack file). · OQ-1.

## Open questions (owner)

OQ-1 Bước 5 assignee TrungTM7 (sheet) vs DungDV18 (table, SR-22.3 OQ-3). · OQ-2 need per-line apply time (Gap 1 → a
sibling aegis tool)? · OQ-3 automatic product / channel checks (Gap 2 → qualifier catalogue tool) or show raw?

## Not verified (G12)

No call with an employee token to promotion-service (shape, casing, envelope, time zone from source only). Order
`promotions[]` shape is from the aegis select (real CI answers per its openapi note), not re-read here. Nothing built or
run in agentos in this stage — tạm miễn G13 (local-overrides), sẽ chạy ở chốt chặn trước commit/MR của bước build.
aegis side: `build.py lint` ok, `build ci` ok, `tests/lc_promotion_read_test.py` 7/7, other non-docker kong-routes
tests OK (3 docker-based tests need a local Kong image — not run).

## Research 2026-11-14 (RAI + workbook — docs only)

Full evidence + draft MR note for aegis !219: `frt-agent-os/handoff/sr-9-business-research.md` (P1, P2, P4). Changes:

- **No shared promotion service across chains.** LC has its own: config `gitlab:10768 longchau/promotion-service` (upstream of
  !219), core `gitlab:11030 longchau/promotion-core-service`. ICT and VAC share one code line (`FRTTMO.*.PromotionAPI`); LC's design
  differs (filter + `{id}/promotion-condition`), so a separate `lc-promotion-read` server is right. The comparison rules stay ONE
  data table shared with SR-23.2 / SR-02.2 (LC adds a field-mapping only).
- **Tier (ADR-020):** `lc-promotion-service` runs in namespace **service-application** (`gitlab:5873 oneclickv3-execute-job/lc_k8s/
  platform/key-vault/lc-ci/lc-promotion-service.yaml:5`); `lc-promotion-core` is service-core. Catalyst not checked (no session).
- **Order data is not enough** (`promotions[]` has codes/name/discount only) ⇒ step s02a/s02b stay.
- **Gap 1 / OQ-2 (apply time per promotion):** OMS LC has it (`gitlab:10940 src/FRTTMO.OMSAPI.Application.Contracts/Dto/
  OrderPromotionDto.cs:7-15`, `CreatedDate:11`), no aegis tool returns it (`lc-rsa-ecom-api/tools.yaml:63`), and the Catalyst
  snapshot types `promotions` as `items: {}` — unknown whether RSA ECOM forwards it. Design keeps order `createdDate`. Next check
  if the owner wants it: one real `getOrderHistory` answer, then a sibling tool (incident !88).
- **Gap 2 / OQ-3 (meaning tables) — answered from source:** qualifier codes = enum `gitlab:10768 src/FRTTMO.PromotionAPI.Domain.
  Shared/Enum/QualifierCode.cs:8-63` (ProductCode = SKU, CategoryCode, ProductType, ProductGroup, AmountOff, PercentOff,
  GiftCode, Coupon, …; FE strings `gitlab:10899 src/views/common/store/types.ts:60-81`, operators `:84-96`). ⇒ the "products"
  check can run as data: `ProductCode` rows vs order `itemCodeRoot`; category/group/type rows stay "không đối chiếu" (the order
  has no such codes). No extra aegis tool needed for the meaning table. Channels = table `Channel {Code, Name}`
  (`…/Entities/Channels/Channel.cs:11-16`); the promotion document also has `ChannelCodes` (`…/Documents/PromotionDocument.cs:
  40-44`) which !219 does not select — proposed in the draft MR note; `Channel.Code` ↔ order `orderChanel` still unverified, so
  channel stays "không đối chiếu".
- **"Mã cơ cấu KM" = PromotionID** (OMS comments `OrderPromotionDto.cs:38-41,88-89`), `discountCode` = promotion code string ⇒
  look up by `promotionCode` (as designed).
- **OQ-1 (assignee):** same as SR-22.1 (B's DungDV18 decision for SR-22.3 vs sheet/masterdata TrungTM7), plus one more: the
  masterdata row TADS·PL2.2 says "Promotion ⇒ LanTTP" (row 5) while the step row says PL1.1. Owner: PL1.1 or PL2.2 for SR-22.2?
