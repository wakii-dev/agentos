# INC-21.2 — T-5 phần W1: kiểm hồi quy định tuyến (TRƯỚC / SAU)

Agent B, 2026-12-14, nhánh `feat/3068-ams-inc-21-2-aegis`. Spec: `docs/specs/ams-inc-21-2-aegis.html` R-9. File này **thay** cho bộ 143 vé mẫu của spec `ams-w1-01-keyword-fix` (bộ đó và `engine_score.py` nằm ngoài repo, không có trên máy này; owner đồng ý kiểm bằng ca golden và test định tuyến có sẵn).

## 1. Cách đo

- **Engine**: chính bước `s07a_project_key` của W1-01 (`ams_use_case_route@1.5.0`, `derive_column.execute` + `ExprEngine`), cùng cách các test `_w1_01_route` / `test_ams_2681…` chạy; chữ vào = `tiêu đề + mô tả (+ chữ file đính kèm nếu ca có)`; `issue_type`, `variants`, `route_keys` truyền như thật.
- **TRƯỚC** = bảng trên `origin/ci` (`ams_use_case_keywords` 1.46.0, `ams_use_case_routes` 1.23.0); **SAU** = cùng bảng + dữ liệu INC-21.2 (`ams_use_case_keywords` 1.47.0, `ams_use_case_routes` 1.24.0). Ghi lại cả `kw_scores`; SAU được dựng bằng đúng hàm đã ghi vào pack (`apply_change`), và bản pack trong worktree khớp từng hàng (`cmp_w1`).
- **Dự án**: ca golden dùng tiền tố khoá ticket; chuỗi trong test / mock không biết dự án thì chạy cả FADS, TADS, VADS. **Mã use case**: chạy hai lần, mã rỗng và mã lấy bằng regex `(INC|SR)-nn.n` từ chữ ticket (nếu có).
- **Nguồn vé** (tổng 101856 mục):
  - (a)+(c) mọi ca của `services/tests/fixtures/workflow_golden/wf_ams_*.jsonl` (gồm `wf_ams_w1_01`, `wf_ams_inc_21_1`, `wf_ams_inc_26_1` và mọi workflow khác): summary + description của `mock.records.jira[0].outputs.jira_get_issue`
  - (b) mọi hằng chuỗi (6–600 ký tự) trong các file `services/tests/test_*.py` có liên quan AMS / W1 (gồm `test_ams_2681…`, `2389`, `2536`, `2578`, `2613`, `2618`, `2321`, `2394`, `2398`, `2400`, `2498`, `test_s1_w1_pack`), và mọi chuỗi trong `tools/mcp_mock/fixtures/jira*.json`
- **Lọc**: SAU khác TRƯỚC chỉ có thể xảy ra khi chữ có «boom/bom» (dòng INC-21.2 đòi «boom»; `none_of` mới chỉ làm hai dòng INC-21.1 ngừng điểm, mà hai dòng ấy đều đòi «boom»). Vì vậy chỉ ticket có `bo{1,2}m` (sau fold dấu) được chạy hai bảng: **327 / 101856**; 101529 mục còn lại bất biến theo cấu tạo, kiểm chứng lại bằng **370 mục lấy ngẫu nhiên: 0 chỗ lệch** (cả `use_case` lẫn `kw_scores`).

## 2. Kết quả

| nhóm nguồn | lượt chạy (ticket × dự án × mã) | đổi UC | đổi `kw_scores` |
|---|---:|---:|---:|
| golden | 33 | 0 | 0 |
| test | 882 | 23 | 24 |
| mock | 0 | 0 | 0 |
| **cộng** | **915** | **23** | **24** |

- **lost** (vé TRƯỚC đúng UC mong đợi, SAU sai): **5** (so trên 39 lượt có UC mong đợi: golden W1-01 = `use_case` ghim trong ca; golden workflow UC = workflow suy từ tên file).
- **gained** (TRƯỚC sai, SAU đúng): **0**.
- **đổi UC không phải vì «boom» + chữ KM** (phải rỗng): **0**; đổi `kw_scores` không có «boom»+KM: **0**.

## 3. Ticket đổi UC

«Có boom+KM» = chữ có «boom/bom» **và** (khuyến mãi | KM | CTKM đứng riêng thành từ), kiểm bằng hai regex của dòng INC-21.2, độc lập với engine.

| # | nguồn | mã ca | dự án | mã | UC mong đợi | TRƯỚC | SAU | boom+KM | điểm TRƯỚC → SAU | chữ |
|---:|---|---|---|---|---|---|---|:-:|---|---|
| 1 | test_ams_2084_sr232_routing.py | L47 | FADS |  | — | INC-21.1 | INC-21.2 | ✔ | INC-02.1 0.25, INC-21.1 1, SR-23.2 0.2 → INC-02.1 0.25, INC-21.2 2, SR-23.2 0.2 | In BOM sản phẩm khuyến mãi không lên |
| 2 | test_ams_2084_sr232_routing.py | L47 | TADS |  | — | INC-21.1 | INC-21.2 | ✔ | INC-21.1 1, SR-22.2 0.2 → INC-21.2 2, SR-22.2 0.2 | In BOM sản phẩm khuyến mãi không lên |
| 3 | test_ams_2084_sr232_routing.py | L47 | VADS |  | — | INC-21.1 | INC-21.2 | ✔ | INC-21.1 1 → INC-21.2 2 | In BOM sản phẩm khuyến mãi không lên |
| 4 | test_ams_2084_sr232_routing.py | L49 | FADS |  | — | INC-21.1 | INC-21.2 | ✔ | INC-02.1 0.25, INC-21.1 2, SR-23.2 0.2 → INC-02.1 0.25, INC-21.2 2, SR-23.2 0.2 | Không in được BOM sản phẩm khuyến mãi |
| 5 | test_ams_2084_sr232_routing.py | L49 | TADS |  | — | INC-21.1 | INC-21.2 | ✔ | INC-21.1 2, SR-22.2 0.2 → INC-21.2 2, SR-22.2 0.2 | Không in được BOM sản phẩm khuyến mãi |
| 6 | test_ams_2084_sr232_routing.py | L49 | VADS |  | — | INC-21.1 | INC-21.2 | ✔ | INC-21.1 2 → INC-21.2 2 | Không in được BOM sản phẩm khuyến mãi |
| 7 | test_ams_2084_sr232_routing.py | L52 | FADS |  | INC-21.1 | INC-21.1 | INC-21.2 | ✔ | INC-02.1 0.25, INC-21.1 2, SR-23.2 0.2 → INC-02.1 0.25, INC-21.2 2, SR-23.2 0.2 | Boom giá sản phẩm hotsale không in được BOM, shop đã áp mã KM |
| 8 | test_ams_2084_sr232_routing.py | L52 | TADS |  | INC-21.1 | INC-21.1 | INC-21.2 | ✔ | INC-21.1 2, SR-22.2 0.2 → INC-21.2 2, SR-22.2 0.2 | Boom giá sản phẩm hotsale không in được BOM, shop đã áp mã KM |
| 9 | test_ams_2084_sr232_routing.py | L53 | FADS |  | INC-21.1 | INC-21.1 | INC-21.2 | ✔ | INC-21.1 1, SR-23.2 0.2 → INC-21.2 2, SR-23.2 0.2 | In Bom: sản phẩm có CTKM nhưng không lên boom giá |
| 10 | test_ams_2084_sr232_routing.py | L53 | TADS |  | INC-21.1 | INC-21.1 | INC-21.2 | ✔ | INC-21.1 1, SR-22.2 0.2 → INC-21.2 2, SR-22.2 0.2 | In Bom: sản phẩm có CTKM nhưng không lên boom giá |
| 11 | test_ams_2084_sr232_routing.py | L53 | VADS |  | INC-21.1 | INC-21.1 | INC-21.2 | ✔ | INC-21.1 1 → INC-21.2 2 | In Bom: sản phẩm có CTKM nhưng không lên boom giá |
| 12 | test_ams_2498_inc211_sku_tokens.py | L76 | FADS |  | — | INC-21.1 | INC-21.2 | ✔ | INC-02.1 0.25, INC-21.1 1, SR-23.2 0.2 → INC-02.1 0.25, INC-21.2 2, SR-23.2 0.2 | [8] SKU 99000106 tại shop 99901 chưa có chương trình khuyến mãi hotsale áp cho shop, nên màn In Bom không có … |
| 13 | test_ams_2498_inc211_sku_tokens.py | L76 | TADS |  | — | INC-21.1 | INC-21.2 | ✔ | INC-21.1 1, SR-22.2 0.2 → INC-21.2 2, SR-22.2 0.2 | [8] SKU 99000106 tại shop 99901 chưa có chương trình khuyến mãi hotsale áp cho shop, nên màn In Bom không có … |
| 14 | test_ams_2498_inc211_sku_tokens.py | L76 | VADS |  | — | SR-02.2-VAC | — | ✔ | INC-21.1 1, SR-02.2-VAC 2 → INC-21.2 2, SR-02.2-VAC 2 | [8] SKU 99000106 tại shop 99901 chưa có chương trình khuyến mãi hotsale áp cho shop, nên màn In Bom không có … |
| 15 | test_ams_2498_inc211_sku_tokens.py | L80 | FADS |  | — | INC-21.1 | INC-21.2 | ✔ | INC-02.1 0.25, INC-21.1 1, SR-23.2 0.2 → INC-02.1 0.25, INC-21.2 2, SR-23.2 0.2 | SKU 99000106: Shop chưa có chương trình khuyến mãi hotsale áp cho sản phẩm nên màn In Bom không có boom hotsa… |
| 16 | test_ams_2498_inc211_sku_tokens.py | L80 | TADS |  | — | INC-21.1 | INC-21.2 | ✔ | INC-21.1 1, SR-22.2 0.2 → INC-21.2 2, SR-22.2 0.2 | SKU 99000106: Shop chưa có chương trình khuyến mãi hotsale áp cho sản phẩm nên màn In Bom không có boom hotsa… |
| 17 | test_ams_2498_inc211_sku_tokens.py | L80 | VADS |  | — | SR-02.2-VAC | — | ✔ | INC-21.1 1, SR-02.2-VAC 2 → INC-21.2 2, SR-02.2-VAC 2 | SKU 99000106: Shop chưa có chương trình khuyến mãi hotsale áp cho sản phẩm nên màn In Bom không có boom hotsa… |
| 18 | test_ams_2513_inc211_one_comment.py | L82 | FADS |  | — | INC-21.1 | INC-21.2 | ✔ | INC-02.1 0.25, INC-21.1 1, SR-23.2 0.2 → INC-02.1 0.25, INC-21.2 2, SR-23.2 0.2 | SKU 00001002: Shop chưa có chương trình khuyến mãi hotsale áp cho sản phẩm nên màn In Bom không có boom hotsa… |
| 19 | test_ams_2513_inc211_one_comment.py | L82 | TADS |  | — | INC-21.1 | INC-21.2 | ✔ | INC-21.1 1, SR-22.2 0.2 → INC-21.2 2, SR-22.2 0.2 | SKU 00001002: Shop chưa có chương trình khuyến mãi hotsale áp cho sản phẩm nên màn In Bom không có boom hotsa… |
| 20 | test_ams_2513_inc211_one_comment.py | L82 | VADS |  | — | SR-02.2-VAC | — | ✔ | INC-21.1 1, SR-02.2-VAC 2 → INC-21.2 2, SR-02.2-VAC 2 | SKU 00001002: Shop chưa có chương trình khuyến mãi hotsale áp cho sản phẩm nên màn In Bom không có boom hotsa… |
| 21 | test_ams_2515_inc211_pl_classify.py | L134 | FADS |  | — | INC-21.1 | INC-21.2 | ✔ | INC-02.1 0.25, INC-21.1 1, SR-23.2 0.2 → INC-02.1 0.25, INC-21.2 2, SR-23.2 0.2 | SKU 00001002: Shop chưa có chương trình khuyến mãi hotsale áp cho sản phẩm nên màn In Bom không có boom hotsa… |
| 22 | test_ams_2515_inc211_pl_classify.py | L134 | TADS |  | — | INC-21.1 | INC-21.2 | ✔ | INC-21.1 1, SR-22.2 0.2 → INC-21.2 2, SR-22.2 0.2 | SKU 00001002: Shop chưa có chương trình khuyến mãi hotsale áp cho sản phẩm nên màn In Bom không có boom hotsa… |
| 23 | test_ams_2515_inc211_pl_classify.py | L134 | VADS |  | — | SR-02.2-VAC | — | ✔ | INC-21.1 1, SR-02.2-VAC 2 → INC-21.2 2, SR-02.2-VAC 2 | SKU 00001002: Shop chưa có chương trình khuyến mãi hotsale áp cho sản phẩm nên màn In Bom không có boom hotsa… |

Tóm tắt chuyển đổi: INC-21.1 → INC-21.2: 19; SR-02.2-VAC → —: 4.

## 4. Mọi ticket có «boom» trong nguồn golden (không đổi UC)

Cùng bảng, ca mà SAU = TRƯỚC (có thể đổi `kw_scores`, xem cột cuối).

| nguồn | mã ca | UC mong đợi | TRƯỚC | SAU | boom+KM | `kw_scores` đổi |
|---|---|---|---|---|:-:|:-:|
| wf_ams_inc_21_1 | boom_shown_guides_the_user | wf_ams_inc_21_1 | INC-21.1 | INC-21.1 |  |  |
| wf_ams_inc_21_1 | config_missing_is_no_masterdata | wf_ams_inc_21_1 | INC-21.1 | INC-21.1 |  |  |
| wf_ams_inc_21_1 | defined_group_missing_is_data | wf_ams_inc_21_1 | INC-21.1 | INC-21.1 |  |  |
| wf_ams_inc_21_1 | eleven_skus_asks_requester | wf_ams_inc_21_1 | INC-21.1 | INC-21.1 |  |  |
| wf_ams_inc_21_1 | every_sku_fails_503 | wf_ams_inc_21_1 | INC-21.1 | INC-21.1 |  |  |
| wf_ams_inc_21_1 | every_sku_fails_degrades | wf_ams_inc_21_1 | INC-21.1 | INC-21.1 |  |  |
| wf_ams_inc_21_1 | invalid_typed_shop_does_not_open_lookups | wf_ams_inc_21_1 | INC-21.1 | INC-21.1 |  |  |
| wf_ams_inc_21_1 | missing_shop_asks_requester | wf_ams_inc_21_1 | INC-21.1 | INC-21.1 |  |  |
| wf_ams_inc_21_1 | mixed_need_info_and_be_rsa_hands_to_team | wf_ams_inc_21_1 | INC-21.1 | INC-21.1 |  |  |
| wf_ams_inc_21_1 | named_type_the_pair_does_not_define_is_8d | wf_ams_inc_21_1 | INC-21.1 | INC-21.1 |  |  |
| wf_ams_inc_21_1 | no_hotsale_promotion_replies | wf_ams_inc_21_1 | INC-21.1 | INC-21.1 |  |  |
| wf_ams_inc_21_1 | no_image_asks_requester | wf_ams_inc_21_1 | INC-21.1 | INC-21.1 |  |  |
| wf_ams_inc_21_1 | no_monitor_degrades | wf_ams_inc_21_1 | INC-21.1 | INC-21.1 |  |  |
| wf_ams_inc_21_1 | no_stock_is_by_design | wf_ams_inc_21_1 | INC-21.1 | INC-21.1 |  |  |
| wf_ams_inc_21_1 | not_in_boom_data_goes_to_data | wf_ams_inc_21_1 | INC-21.1 | INC-21.1 |  |  |
| wf_ams_inc_21_1 | old_machine_code_is_looked_up_and_not_found | wf_ams_inc_21_1 | INC-21.1 | INC-21.1 |  |  |
| wf_ams_inc_21_1 | one_sku_fails_the_other_concludes | wf_ams_inc_21_1 | INC-21.1 | INC-21.1 |  |  |
| wf_ams_inc_21_1 | price_zero_goes_to_data | wf_ams_inc_21_1 | INC-21.1 | INC-21.1 |  |  |
| wf_ams_inc_21_1 | price_zero_on_an_undefined_pair_is_8d | wf_ams_inc_21_1 | INC-21.1 | INC-21.1 |  |  |
| wf_ams_inc_21_1 | print_issue_input_overrides_the_text | wf_ams_inc_21_1 | INC-21.1 | INC-21.1 |  |  |
| wf_ams_inc_21_1 | printed_blank_goes_to_be_rsa | wf_ams_inc_21_1 | INC-21.1 | INC-21.1 |  |  |
| wf_ams_inc_21_1 | raw_shop_cell_is_five_digits | wf_ams_inc_21_1 | INC-21.1 | INC-21.1 |  |  |
| wf_ams_inc_21_1 | rerun_after_own_comment_keeps_8b | wf_ams_inc_21_1 | INC-21.1 | INC-21.1 |  |  |
| wf_ams_inc_21_1 | shop_only_in_returned_comment | wf_ams_inc_21_1 | INC-21.1 | INC-21.1 |  |  |
| wf_ams_inc_21_1 | sku_not_on_pim_asks_requester | wf_ams_inc_21_1 | INC-21.1 | INC-21.1 |  |  |
| wf_ams_inc_21_1 | team_handover_with_a_failing_sku_is_neutral | wf_ams_inc_21_1 | INC-21.1 | INC-21.1 |  |  |
| wf_ams_inc_21_1 | two_skus_worst_conclusion_wins | wf_ams_inc_21_1 | INC-21.1 | INC-21.1 |  |  |
| wf_ams_inc_21_1 | typed_inputs_win_over_the_ticket | wf_ams_inc_21_1 | INC-21.1 | INC-21.1 |  |  |
| wf_ams_inc_21_1 | undefined_pair_not_in_boom_is_8d | wf_ams_inc_21_1 | INC-21.1 | INC-21.1 |  |  |
| wf_ams_inc_21_1 | unnamed_print_type_asks_requester | wf_ams_inc_21_1 | INC-21.1 | INC-21.1 |  |  |
| wf_ams_inc_21_1 | used_phone_checks_warehouse_060 | wf_ams_inc_21_1 | INC-21.1 | INC-21.1 |  |  |
| wf_ams_inc_21_1_broken | broken_used_phone_read_as_no_stock | wf_ams_inc_21_1 | INC-21.1 | INC-21.1 |  |  |
| wf_ams_w1_01 | route_inc21_boom_title | INC-21.1 | INC-21.1 | INC-21.1 |  |  |

## 5. Chuỗi trong test / mock có «boom» (không đổi UC)

859 lượt chạy, đều SAU = TRƯỚC. Theo file nguồn: `test_2763_file_protection.py` 3; `test_ams_2065_inc151_monitor_sso.py` 3; `test_ams_2084_sr232_routing.py` 1; `test_ams_2334_reply_handoff.py` 3; `test_ams_2394_inc211_required_fields.py` 51; `test_ams_2395_inc211_monitor_sso.py` 75; `test_ams_2398_inc211_one_source.py` 78; `test_ams_2400_inc211_sku.py` 18; `test_ams_2403_agent_comments.py` 15; `test_ams_2406_inc211_lookup_error_kind.py` 33; `test_ams_2472_comment_one_statement.py` 12; `test_ams_2474_comment_one_conclusion.py` 24; `test_ams_2498_inc211_sku_tokens.py` 117; `test_ams_2506_inc211_reply_to_testing.py` 6; `test_ams_2513_inc211_one_comment.py` 30; `test_ams_2515_inc211_pl_classify.py` 12; `test_ams_2517_no_handback.py` 3; `test_ams_2518_inc211_team_row_wins.py` 15; `test_ams_2535_inc211_support_request.py` 6; `test_ams_2602_inc022_v130_mutations.py` 3; `test_ams_2756_sr201_pack.py` 3; `test_approval_ticket.py` 3; `test_boot_step_timing.py` 3; `test_chat_2960_display.py` 3; `test_chat_form_derived_notes.py` 3; `test_chat_run_public_error.py` 6; `test_document_hardening.py` 6; `test_gateway_stream_unredact.py` 3; `test_ict_sales_library_defs.py` 30; `test_intake_archive.py` 3; `test_mcp_conformance_checker.py` 3; `test_rate_limit_redis.py` 3; `test_s1_w1_pack.py` 39; `test_s3_w2_inc211.py` 117; `test_s3_w2_inc211_masterdata.py` 84; `test_s3_w2_inc211_rsa_product.py` 30; `test_safe_expression_vocabulary.py` 3; `test_slot_derive_object_into.py` 6; `test_write_ref.py` 3.

## 6. Ca đổi hành vi cần chủ quyết (lost = 5 lượt, 2 chuỗi, cùng một file test)

Không ca golden nào bị làm sai (0 lost trong 1726 ticket golden, 33 ticket có «boom»). Hai chuỗi trong `services/tests/test_ams_2084_sr232_routing.py` (`PASSING_MENTIONS`, dòng 47–53) hiện được ghim là INC-21.1 và đổi sang INC-21.2 đúng theo luật spec (boom + chữ KM):

| chuỗi | ghim hiện tại | SAU |
|---|---|---|
| «Boom giá sản phẩm hotsale không in được BOM, shop đã áp mã KM» | INC-21.1 | INC-21.2 |
| «In Bom: sản phẩm có CTKM nhưng không lên boom giá» | INC-21.1 | INC-21.2 |

- Chuỗi thứ hai là đúng ca INC-21.2 (có CTKM nhưng không lên boom). Chuỗi thứ nhất là «không in được» có nhắc KM thoáng qua: luật chữ không phân biệt được, nên sang INC-21.2; nếu boom không hiện thì quy tắc `boom_missing` của `wf_ams_inc_21_2` (spec §Design, OQ-6) ghi chú nhờ chạy INC-21.1, không kết luận sai.
- Test `test_a_passing_promotion_mention_keeps_the_other_use_cases_route[…]` của file trên sẽ đỏ ở hai tham số này. Agent B **không sửa** hai ghim ấy (đổi kết quả định tuyến là thay đổi hành vi, chờ chủ quyết). Đề xuất nếu chủ đồng ý: đổi hai giá trị `"INC-21.1"` thành `"INC-21.2"` kèm chú thích #3068; hoặc siết luật chữ (vd INC-21.2 loại trừ khi có «không in được»), nhưng khi đó ca FADS-53212 («không hiện KM trên boom») cũng phải cân lại.
- Ca khác nhóm: «Kiểm tra giúp KM boom giá hotsale» (SR-23.2 thắng 2 – 1 trước đây) nay hoà 2 – 2 với SR-23.2 ⇒ «mơ hồ», AMS chọn tay. Không có trong corpus có sẵn, ghi để chủ biết.
- Chuỗi giả định kết luận (không phải ticket) trong `test_ams_2498`, `2513`, `2515` (câu «…chưa có chương trình khuyến mãi hotsale… màn In Bom không có boom…») cũng đổi UC vì chứa «boom» + «khuyến mãi»; chúng là chữ trả lời, không đi qua `s07a`, nên không phải lỗi định tuyến.
- Ở VADS, bốn lượt chạy của chuỗi kết luận nói trên hoà 2 – 2 với `SR-02.2-VAC` (SAU = «mơ hồ»; chúng không phải ticket thật): INC-21.2 để `project` trống như hai dòng INC-21.1 nên cũng tính ở mọi project. Đổi sang `project = FADS` được nếu chủ muốn; chưa làm vì spec không nêu.
