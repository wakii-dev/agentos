# ams-inc-21-2-aegis — Stage 1 done (2026-12-14)

> Đọc trước Stage 2. Spec `docs/specs/ams-inc-21-2-aegis.html` thắng file này khi lệch (AD-9 … AD-13 ghi quyết định Stage 1).

## File đổi

| File | Đổi gì |
|---|---|
| `services/runtime/workforce_seed/packs/authoring/fragments/wf_ams_inc_21_2.json` (mới) | workflow 1.0.0, `tested`, tenant `fptshop`, 22 bước, `mcp_server_strategies` ict-boom-read + ict-promotion-read = `item_actor_sso` |
| `packs/authoring/ams-w2-order-payment-investigation.json` | `include_workflows` + `wf_ams_inc_21_2`, `pack_version` 0.7.76, `ams_w2_conclusions` 1.63.0 (+10 dòng INC-21.2 · FADS), bảng mới `ams_boom_promo_outputs` 1.0.0 |
| `packs/ams-w2-order-payment-investigation.json` (sinh) | bytes của `origin/ci` + đúng phần thêm: +2872 / −3 dòng. Không dùng `pft.dump` (nó đổi thứ tự khoá cả file) |
| `packs/ams-w1-ticket-coordination.json` + overlay authoring | W1-01 1.141.0; `ams_use_case_routes` 1.24.0 (+INC-21.2), `ams_use_case_keywords` 1.47.0 (+INC-21.2, `none_of` KM cho 2 dòng INC-21.1), `ams_use_case_fields` 1.58.0 (+FADS · INC-21.2), `ams_required_fields` 1.49.0 (+4 dòng: shop, sku, media, promotion_code) |
| `services/tests/fixtures/workflow_golden/wf_ams_w1_01.jsonl` | +3 ca `route_inc212_*` |
| `services/tests/test_ams_3068_inc212_w1_routing.py` (mới) | 63 ca, đỏ khi gỡ từng phần sửa (B đo bằng plugin giả pack) |
| `tools/mcp_mock/fixtures/ict-boom-read.json`, `ict-promotion-read.json` | +35 / +124 khoá override tổng hợp (ADD-only), 88 ca ở `…-stage-1-c-cases.md` |
| test cũ | chỉ đổi số ghim: `ams_w2_conclusions` 1.62.0 → 1.63.0 (2025, 2086, 2087, 2088, 2205, 2377, 2848); ghim W1 (B, ~25 file); `test_ams_2084_sr232_routing.py` đổi 2 ghim INC-21.1 → INC-21.2 (AD-12) |
| `docs/_handoff/ams-inc-21-2-aegis-stage-1-b-scoring.md`, `…-stage-1-c-cases.md` | bảng chấm hồi quy W1, bảng ca mock |

## Hợp đồng workflow (cho Stage 2)

- Bước: `s00a_jira_get_issue` → `s00r_required_agent_comments` / `s00r_required` → `s00b_media_check` → `s00c_ticket_fields` (cột `ready`, `has_monitor`, …) → `s01_get_boom_status`, `s02_get_product_by_sku` (mỗi SKU) → `s03_get_promotion_by_code`, `s04_get_promotion_rules_by_code` (mỗi mã CTKM) → `s05a_dates`, `s05b_dates_vn`, `s05c_gather`, `s05d_pair_rows` (`table_unnest`), `s05e_pair_facts` → `s06a_detect` (`rule_table_decision`) → `s06b_conclusion` (`table_lookup`) → `s06c_conclusion_order` (`table_sort`) → `s07a_pair_lines`, `s07b_evidence` (ảnh), `s07c_ticket_text`, `s07d_result`, `s07e_handoff` (`workflow_handoff` sang W1-02).
- Khoá golden quan trọng: `outputs.s05e_pair_facts.rows_derived.<i>.<cột>` với cột `lookup_ok, in_boom, boom_group_ok, boom_ok, promo_found, in_effect, shop_ok, sku_scope, boom_kind, excluded_by_hotsale, excl_type, boom_stale, need_info, effect_text, kind_text, …`; `outputs.s06c_conclusion_order.rows_sorted.0.check_id`; `outputs.s07c_ticket_text.rows_derived.0.{ticket_note,reply_text,reply_only,handoff_pl,pl_classify_only}`.
- 10 luật (đúng bảng spec) + `lookup_failed`; `unknown` chỉ khớp luật 10 (AD-6).
- Bảng `ams_boom_promo_outputs`: 4 dòng giả thuyết (giá gạch, tặng PMH qua coupon, tặng PMH qua gift, trả góp 0%), `on_boom = true`, `verified_against` null. KHÔNG có dòng `on_boom = false`: golden luật 7 (`promo_kind_not_on_boom`) phải là test Python thêm dòng bảng thử vào pack trước khi biên dịch (golden JSONL không ghi đè bảng theo ca).
- 88 ca mock của C: tên ca → khoá fixture → cờ → kết luận mong đợi ở `…-stage-1-c-cases.md`; ngày tạo ticket giả định 2026-12-07T10:00+07:00; 4 ca k5–k8 «degraded» ở mức workflow là bước cho `lookup_failed` (không chuyển giao).

## Đo kết quả (lệnh thật, 2026-12-14)

| Kiểm | Kết quả |
|---|---|
| `check_pack_versions --base origin/ci` (W1 + W2) | rc 0 (cảnh báo thông tin: reader khác của bảng dùng chung không đổi version) |
| So JSON ngữ nghĩa W2 với `origin/ci` | chỉ khác: workflow mới, bảng mới, +10 dòng + version `ams_w2_conclusions`, `pack_version`, `intent_labels`, `deployment.workflow_tenants`, `_comment`; mọi workflow khác bằng nhau |
| So JSON ngữ nghĩa W1 với `origin/ci` | chỉ khác: 4 bảng đã nêu (+1 route, +1 keyword, +1 fields, +4 required; 2 dòng INC-21.1 thêm `none_of`), W1-01 `version` |
| `pack_lint` W2 | 16 finding = 15 có sẵn trên ci + 1 thiếu `wf_ams_inc_21_2.jsonl` (Stage 2); 0 finding `user_text` / `ticket_note` của workflow mới |
| `test_ams_3068_inc212_w1_routing.py` | 63 passed |
| Test đỏ so với `origin/ci` (cùng test, bản sạch) | xem mục «Đỏ có sẵn» |

## Đỏ có sẵn trên origin/ci (đã chạy cùng test ở bản ci sạch, cùng danh sách đỏ)

- `test_ams_2086_sr021_vac_pack`: 1 (fragment = generator long_chau only).
- `test_ams_2087_sr022_vac_pack`: 2.
- `test_ams_2088_sr023_vac_pack`: 1 (`test_w1_routes_the_use_case_and_only_the_vads_exam_lane_takes_it`).
- `test_ams_2205_sr2401_pack`: 1. `test_ams_2848_inc11_no_ticket`: 1 (`test_versions_and_the_tool_is_allowed_on_the_server`). `test_ams_2681_inc261_split`: 1.
- `test_ams_2084_sr232_routing`: 1 (`test_no_passing_promotion_phrase_steals_any_fads_use_case`).
- Phần W1 (`test_ams_2333`, `2394`, `2681_w1_routing`, `2389`): xem kết quả so sánh ở báo cáo Stage 1 (cùng danh sách đỏ với ci).

## Việc còn mở

1. Stage 2: golden `wf_ams_inc_21_2.jsonl` + `_broken`, test (pack, brute force 3 giá trị `boom_kind`, token, PII, chữ người dùng), bindings / catalog / `pack_goldens.json`.
2. Bốn test W1 gần đây đỏ sẵn do ghim số W1-01 cũ (1.138.0) lệch ci (1.140.0): không phải do Stage 1; ghi nhận, không sửa ngoài phạm vi.
3. OQ-2, 4, 6, 7, 9, 10, 12 và câu phản hồi requester: AMS chưa xác nhận, liệt kê ở mô tả MR (AD-8).
4. Hệ quả hành vi cần nêu cho chủ W1 / AMS: ticket có «boom» + «KM / CTKM / khuyến mãi» chuyển từ INC-21.1 sang INC-21.2 (19 lượt trong corpus có sẵn; gồm cả ca «không in được» có nhắc KM thoáng qua, AD-12).
5. Ca VADS: hàng INC-21.2 không có `project`, nên chuỗi «boom + CTKM» ở VADS hoà 2–2 với `SR-02.2-VAC` ⇒ «mơ hồ» (4 lượt trong test, không phải vé thật).
