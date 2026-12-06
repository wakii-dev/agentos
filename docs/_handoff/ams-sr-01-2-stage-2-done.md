# ams-sr-01-2 — Stage 2 done (golden, test pack, mock khách giả)
Nhánh `feat/2746-ams-sr-01-2`, thư mục chính `d:\private\agentos`, chưa commit, chưa push. Số liệu do orchestrator kiểm ngày 2026-12-05. Danh sách ca và tên test lấy từ `wf_ams_sr_01_2.jsonl`, `wf_ams_sr_01_2_broken.jsonl` và `services/tests/test_ams_2746_sr012_pack.py`.

## Files Stage 2
| File | Thay đổi |
|---|---|
| `services/tests/fixtures/workflow_golden/wf_ams_sr_01_2.jsonl` | viết lại cho `wf_ams_sr_01_2` 2.0.0 (13 ca) |
| `services/tests/fixtures/workflow_golden/wf_ams_sr_01_2_broken.jsonl` | viết lại cho 2.0.0 (2 ca, cố tình sai) |
| `services/tests/test_ams_2746_sr012_pack.py` | MỚI (27 hàm test, liệt kê bên dưới) |
| `services/tests/test_s3_w5_pack.py` | bỏ các kiểm tra ghim bản sinh cũ của SR-01.2; thêm SR-01.2 vào tập `replaced`; thêm `test_the_hand_written_sr_01_2_has_no_update_and_no_approval`; kiểm tra của SR-01.1 giữ nguyên ý nghĩa |
| `services/tests/test_s3_w5_golden.py` | cùng chỉnh sửa như trên (bỏ ghim bản sinh cũ, thêm SR-01.2 vào `replaced`) |
| `tools/mcp_mock/fixtures/vac-person-lookup.json` | CHỈ thêm khách giả `LP900000000000000011` có `isActive` false (ca `already_inactive`); không sửa khách giả của SR-18.1 |

## Bảng ca golden (`wf_ams_sr_01_2.jsonl`, 13 ca)
Mọi ca: `writes` 0, không gọi `jira-confluence`, không gọi `rsa-vaccine.update_customer`, không duyệt tay (`human_approvals` 0). Mock RSA chọn theo `lcvId` của lần tra: …02 đang hoạt động, …11 đã inactive, …10 trả rỗng, …08 lỗi 404, …09 lỗi 500, id khác = khách mặc định có `lcvId` khác ticket.

| id ca | kind | Kết luận mong đợi |
|---|---|---|
| `sr012_matched_active_with_ticket_name` | matched | `matched`; bàn giao WF-W1-02, đội `rsa_vaccine`, PL `Vaccine`, `reply_only` false, `proof_note` chép nguyên văn họ tên ghi trên ticket + tên ảnh; tra RSA 1 lần |
| `sr012_matched_without_a_name_on_the_ticket` | matched | `matched`; `ticket_name` rỗng; `proof_note` chỉ còn phần ảnh |
| `sr012_matched_phone_beside_the_name_is_not_copied` | matched | `matched`; ticket có SĐT cạnh họ tên, tên được chép và SĐT không bị chép |
| `sr012_already_inactive` | already_inactive | `already_inactive`; bàn giao WF-W1-02 `reply_only` true, không đội, không PL |
| `sr012_no_customer_empty_answer` | no_customer | `no_customer` (RSA trả rỗng); `reply_only` true, `evidence_files` rỗng, không có `report.ref` |
| `sr012_no_customer_404` | no_customer | `no_customer` (RSA trả 404); `reply_only` true |
| `sr012_read_failed_tool_error` | read_failed | `read_failed` (RSA lỗi); `run.status` degraded, không bàn giao |
| `sr012_read_failed_lcv_differs_from_the_ticket` | read_failed | `read_failed` (RSA trả `lcvId` khác ticket); degraded, không bàn giao |
| `sr012_missing_info_no_image` | missing_info | `missing_info` (ticket không có ảnh); không tra RSA, degraded, không bàn giao |
| `sr012_missing_info_no_customer_code` | missing_info | `missing_info` (không có mã LP); không tra RSA, degraded |
| `sr012_missing_info_phone_only_asks_for_the_lp_code` | missing_info | `missing_info` (chỉ có SĐT); `cc` rỗng, `ready` 0, không tra RSA |
| `sr012_two_lp_codes_ask_for_one` | missing_info | `missing_info` (hai mã LP); không tra RSA, degraded |
| `sr012_no_monitor` | no_monitor | `no_monitor` (ticket không có Monitor); không tra RSA, degraded, không bàn giao |

## Bảng ca `_broken` (2 ca, kỳ vọng kiểu định nghĩa cũ ⇒ phải bị bắt)
| id ca | kind | Vì sao sai |
|---|---|---|
| `sr012_broken_expects_the_old_write_and_comment` | matched | đòi `update_customer` 1, `jira_add_comment` 1, `writes` 1, `human_approvals` 1 và đích `wf_ams_w1_04` |
| `sr012_broken_inactive_profile_is_not_matched` | already_inactive | đòi `matched` và bàn giao có đội/PL/ảnh cho hồ sơ đã inactive |

## Test trong `test_ams_2746_sr012_pack.py`
`test_the_fragment_replaces_the_draft_and_is_what_the_pack_ships` · `test_only_the_handoff_only_inputs_differ_between_the_fragment_and_the_pack` · `test_nothing_of_the_generated_1_2_7_is_left` · `test_the_workflow_uses_only_the_two_read_tools_asks_no_approval_and_runs_no_model` · `test_the_customer_is_read_once_as_the_monitor_and_only_the_lcv_and_the_active_flag_are_used` · `test_the_inactive_person_of_the_mock_is_inactive_and_has_no_name_or_phone` · `test_the_only_hand_off_is_the_w1_02_card` · `test_w1_02_accepts_and_consumes_every_key_the_hand_off_sends` · `test_every_key_w1_01_hands_over_is_declared_by_this_workflow` · `test_the_check_is_red_when_the_four_widened_inputs_are_removed` · `test_the_w1_gate_rows_are_the_image_and_one_two_branch_customer_code_row` · `test_one_lp_code_is_looked_up_with_the_monitor_and_the_name_is_copied_as_written` · `test_the_name_stops_before_a_digit_so_a_phone_is_never_copied` · `test_without_exactly_one_lp_code_nothing_is_looked_up_and_the_ask_names_the_lp_code` · `test_a_typed_lp_code_wins_over_the_ticket` · `test_s00b_stops_before_any_lookup` · `test_the_verdict_for_every_case` · `test_the_evidence_table_has_only_the_lp_code_the_state_and_the_result` · `test_the_rule_table_is_exclusive_and_returns_the_verdict_for_every_case` · `test_requester_and_project_texts_have_no_ams_no_code_no_name_and_no_technical_word` · `test_matched_goes_to_the_project_team_with_pl_vaccine_the_image_a_note_and_the_ticket_name_for_the_card_only` · `test_already_inactive_and_no_customer_only_reply_to_the_requester` · `test_a_stop_hands_nothing_over_and_says_what_a_person_should_do` · `test_the_guards_and_the_degraded_case_of_each_verdict` · `test_displayed_text_has_no_banned_v2_jargon_word` · `test_the_golden_covers_every_verdict_and_never_writes_or_asks_an_approval` · `test_the_golden_passes_offline_and_the_broken_one_exits_non_zero` · `test_the_broken_golden_expects_what_the_old_definition_did`.
Một số test được tham số hoá (nhiều ca mỗi hàm), nên số ca pytest lớn hơn 27.

## Kết quả kiểm
1. `test_ams_2652_sr181_pack.py` + `test_ams_2746_sr012_pack.py` + `test_s3_w5_golden.py` + `test_vac_person_lookup_library_defs.py`: **176 passed**. Gồm `test_golden_passes_and_the_broken_set_exits_non_zero`: golden đúng pass, `_broken` bị bắt.
2. `test_s3_w5_pack.py`: 8 passed, 1 skipped, 1 error ở `test_installs_and_publishes_only_once_bound`. Lỗi này có sẵn trên nền sạch (cần PostgreSQL; B miễn test PG).
3. ruff 0.16.0 (bản CI): All checks passed cho `test_ams_2746_sr012_pack.py`, `test_ams_2746_sr012_w1.py`, `test_s3_w5_pack.py`, `test_s3_w5_golden.py`, `test_ams_2332_monitor_gate_by_route.py`.
4. `test_mcp_tool_contracts_doc.py::test_build_is_deterministic_and_committed_file_is_current`: ĐỎ, nhưng đỏ sẵn trên nền sạch `origin/ci` 4120a806 (`docs/integrations/mcp-tool-contracts.html` lệch bản dựng). B chọn KHÔNG sinh lại trong #2746 để giữ MR đúng phạm vi; bằng chứng ghi vào issue #2370 (trùng #1991, #1791). Khi sinh lại, tài liệu sẽ có delta SR-01.2: bỏ `rsa-vaccine` `get_customer`/`update_customer`, dùng `vac-person-lookup.getVaccinePersonByLcvId`. `test_mcp_requirements_doc.py`: đạt.
5. Nợ `shop_value`: `widen_contracts` thêm `shop_value` vào 26 workflow trên nền sạch; đã ghi vào issue #2075 có sẵn.

## Lưu ý cho review
- Agent B (Stage 1) sửa `none_of` của dòng từ khoá SR-18.1 «active lại mã KH» để nhận cả «hóa/hoá» và «khóa/khoá», tránh hoà điểm 3-3 với SR-01.2. Test SR-18.1 vẫn đạt.
- Khách giả mới `LP900000000000000011` chỉ phục vụ ca `already_inactive`; khách giả của SR-18.1 không đổi.

## Không chạy (B miễn)
Test cần PostgreSQL, `scripts/test-eks.sh`, E2E.

## Việc tiếp theo (Stage 3)
Review G8, quét bí mật G9, cập nhật spec §Tasks và issue #2746. Commit chỉ khi B kiểm và xác nhận; push/MR chỉ khi B yêu cầu.
