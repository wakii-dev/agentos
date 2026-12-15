# ams-inc-21-2-aegis — Stage 0 done (2026-12-11)

> Đọc trước Stage 1. Spec `docs/specs/ams-inc-21-2-aegis.html` thắng file này khi lệch.

## Kết quả

| T | Trạng thái | Bằng chứng |
|---|---|---|
| T-0 | ✅ (phạm vi đổi, spec AD-5) | Hợp đồng đọc từ repo, ghi ở spec §Design «Bảng mới `ams_boom_promo_outputs`». Gọi thật dời sang T-9 |
| T-2 | ✅ | Issue #3068 · `kind::feature`, P2, `area::connectors` · milestone `ams-inc-21-2-aegis` · `claim.sh` → nhánh `feat/3068-ams-inc-21-2-aegis`, worktree `tmp/wt-3068`, `git log -1` = `origin/ci` `9180e3e85` lúc claim |
| T-1 | ⬜ (sau merge, AD-8) | AMS đã trả lời OQ-3, OQ-5; owner chốt OQ-1. Thẻ nghiệp vụ + điểm còn lại nghiệm thu sau merge |

## Vì sao T-0 không gọi thật

- aegis `lc-sso-user` chỉ nhận phiên SSO của chính người gọi, rồi tự đổi sang token công ty (ADR-0061: probe 24/10 bằng token realm CI của một nhân viên).
- Nền tảng lấy phiên đó qua `item_actor_sso` (ADR-0103, `services/runtime/tools/mcp_item_actor_sso.py`): token tạo từ refresh token của lần Monitor đăng nhập SSO gần nhất. Không ai chép token tay.
- SR-23.2 đọc Promotion đúng như vậy: `wf_ams_sr_23_2.json` bước `s02a_get_promotion_by_code`, `s02b_get_promotion_rules_by_code` (`for_each.actor_from = ${promo.monitor_email}`, `max_items 5`, `on_item_error continue`), `definition.mcp_server_strategies` `ict-promotion-read: item_actor_sso`. Đây là khuôn cho s03 / s04 của INC-21.2.
- Workflow có sẵn nhận mã đơn, không nhận mã CTKM tuỳ ý ⇒ không lấy được response của 3 mã KM trước khi có `wf_ams_inc_21_2`. Owner chốt kiểm ở T-9.

## Hợp đồng (repo, chưa gọi thật)

Nguồn: `tools/mcp_mock/fixtures/ict-promotion-read.json` (aegis MR !218), `docs/integrations/mcp-tool-contracts.html`.

| Tool | Tham số | Trường trả |
|---|---|---|
| `ict-promotion-read.getPromotionByCode` | `promotionCode` | `code, name, status, fromDate, toDate, fromHour, toHour, channels, orderTypes, amountCondition, shopConditions, itemInputs, itemInputExcludes, paymentConditions, installmentConditions, regionConditions, quota` |
| `ict-promotion-read.getPromotionRulesByCode` | `promotionCode` | `code, updateBy, creationTime, promotionExcludes[{code, name, promotionExcludeType}], outputs[{qualifierCode, operatorCode, quantity, minQuantity, maxQuantity, minValue, maxValue, discount, itemCode, categoryCode, brandCode, giftCode, couponCode, paymentMethodCode}]` |
| `ict-boom-read.getBoomStatus` | `itemCode`, `shopCode` | xem fixture `ict-boom-read.json` (spec INC-21.1 §Hợp đồng tool) |
| `ict-boom-read.getProductBySku` | `sku` | như trên |

- Mã CTKM không tồn tại ⇒ 200, `code` null (⇒ `promo_not_found`, không phải lỗi).
- Ngày giờ ICT không có offset = UTC (owner 14/11); so sánh theo giờ VN như SR-23.2.
- `status`, `amountCondition.type`, `channels`, `orderTypes`: chưa có bảng nghĩa (OQ-19 của SR-23.2), không rẽ nhánh (AD-2).
- `updateBy` là mã NV: không đưa ra ghi chú / ảnh / thẻ (AD-4).
- `promotionExcludeType`: SR-23.2 chỉ coi loại trừ theo đơn là kết luận được (fixture: «only a ByOrder exclusion concludes»). INC-21.2 chưa chốt (spec OQ-12) — đọc cách SR-23.2 dùng trường này trước khi viết `excluded_by_hotsale`; chưa rõ thì hỏi owner.

## Quyết định ghi vào spec

- AD-5: ánh xạ loại KM kiểm ở T-9; bảng `ams_boom_promo_outputs` có cột `verified_against` = null tới lúc đó.
- AD-6: `boom_kind` ∈ {`on_boom`, `not_on_boom`, `unknown`} thay `boom_kind_ok`; `unknown` chỉ khớp luật 10 (`unexplained`); luật 8, 9 đòi `on_boom`. Test brute force phải phủ cả ba giá trị.
- AD-7: mặc định OQ-2, 4, 6, 7, 9, 10.
- T-10 sửa: agent chỉ tạo MR; reviewer merge + bấm Play `deploy-eks`.
- OQ-11 (ánh xạ trường → loại KM), OQ-12 (`promotionExcludeType`).

## Phiên bản

Số trong handoff (pack W2 0.7.62, `ams_w2_conclusions` 1.60.0, W1-01 1.123.0 …) đọc trên `bfbc1aad` và nay đã cũ. Nhánh fast-forward lên `origin/ci` `bb8585342` (11/12, 131 commit). Từ `9180e3e85` tới đó, ci đổi: pack W1 + bản authoring, pack W2 + bản authoring, golden `wf_ams_w1_01.jsonl`, nhiều fragment W2 (không đổi `wf_ams_inc_21_1`, `wf_ams_sr_23_2`, mock `ict-promotion-read` / `ict-boom-read`). Stage 1 đọc lại mọi số phiên bản trên ci lúc code.

## Môi trường máy này (đã gặp ở Stage 0)

- `python3` trong `bash` trỏ vào lối tắt Microsoft Store ⇒ script bash gọi `python3` (vd `claim.sh`) lỗi «Python was not found». Python thật: `py -0p` liệt kê; đặt shim `python3` vào đầu `PATH` cho lần chạy đó.
- Python đọc output `glab` bằng cp1252 ⇒ `UnicodeDecodeError`. Đặt `PYTHONUTF8=1` và `PYTHONIOENCODING=utf-8`.
- `glab api -X POST … --input` trả 401 trong khi `GET` và token đều hợp lệ (scope `api`, kiểm qua `personal_access_tokens/self` bằng REST). Gọi REST trực tiếp với header `PRIVATE-TOKEN` từ `GITLAB_TOKEN` thì ghi được. Gốc lỗi chưa tìm.
- Không có `rg`; dùng `Select-String` trong script `.ps1`.

## Còn mở

1. T-1 sau merge (AD-8). Mô tả MR phải liệt kê điểm AMS chưa xác nhận: câu phản hồi requester từng kết luận, OQ-2, 4, 6, 7, 9, 10, 12, vé dry-run (OQ-8).
2. OQ-12 trước khi viết `excluded_by_hotsale`.
3. Commit spec + handoff + file này ở ranh giới Stage 0 → 1 (chưa commit).
