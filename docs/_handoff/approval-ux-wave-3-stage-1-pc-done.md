# approval-ux-wave-3 — Stage 1 · P-C (C-1..C-3) — done

> Spec: `docs/specs/approval-ux-wave-3.html` (không sửa) · Nhánh `feat/3242-approval-ux-wave-3` (#3242) · Chưa commit, chưa push.

## Files changed

| File | Việc |
|---|---|
| `services/api/_approval_scope.py` | thêm `member_domains(p)`; `failed_run_visible(..., members=)` mở thêm nhánh "chưa có Monitor ⇒ cả lĩnh vực"; `can_act` giữ luật cũ (`_seen_before_c2`); cập nhật docstring đầu file |
| `services/api/routes_approval_failed_runs.py` | list tính `members` một lần cho cả lô |
| `services/api/_approval_visibility.py` | thêm `visible_to(store, p, rows)` + `visible_run_approval(store, p, run_id)` — CÙNG pipeline `scoped_inbox` + `only_assigned` của `_visible_rows` (đường chuẩn duy nhất cho thẻ chat) |
| `services/api/routes_chat_gateway.py` | `_pending_approval(store, run_id, principal)` đi qua `visible_run_approval`; `chat()` gắn `principal` vào `prepared`; `_confirm_stream` đọc thẻ với người xem (file vẫn ≤ 400 dòng: 399) |
| `services/api/_chat_dispatch.py` | `sheet_run_stream` + nhánh retry-chip + `_start_sheet_plan` chuyển `principal` vào `prepared` |
| `services/api/_kb_chat_follow.py` | `_relay_chain` đọc thẻ với `principal` |
| `services/api/_kb_chat_viewer.py` | thẻ `pending` của người không thấy phiếu ⇒ thẻ trơn (`_hidden`: chỉ id + state, `can_decide=false`, lý do); thẻ "chờ duyệt muộn" (`_with_parked_approval`) chỉ thêm khi người xem thấy phiếu |
| `services/tests/test_approval_view_matrix.py` (mới) | ma trận vai × tab (xem dưới) |
| `services/tests/test_approval_chat_visibility.py` (mới) | thẻ chat theo luật xem chung |
| `services/tests/test_approval_scope.py` | 1 dòng bảng đổi theo C-2 (operator cùng lĩnh vực, dòng chưa Monitor: False → True) + 1 dòng chốt "có Monitor thì vẫn False" |
| `services/tests/test_kb_chat_viewer.py` | fixture thêm seam `membership.decidable_run_ids` (worker không có người duyệt) |
| `services/tests/test_routes_approval_failed_runs.py` | +2 test PG (route list/detail/rerun/resolve cho người cùng lĩnh vực) |
| `docs/guide/user-guide.html` (`approvals-failed-runs`) + `docs/guide/agentops-user-guide.html` (`s5-approvals-failed-runs`) | ai thấy dòng lỗi (có/không Monitor), thẻ chat chỉ hiện phiếu của chính người xem |

Không đổi API shape, không migration. Badge "Cần xử lý" dùng chung `GET /approvals/failed-runs` (`FAILED_RUNS_KEY`, `select: rows.length`) ⇒ khớp luật mới tự động; không có endpoint đếm riêng (đã grep `services/api` + `ui-v2`). Detail `GET /approvals/failed-runs/{id}` dùng cùng `failed_run_visible` ⇒ khớp danh sách.

## Luật trước / sau (vai × tab)

| Vai | Chờ duyệt | Đã duyệt/Từ chối/Tất cả | Cần xử lý |
|---|---|---|---|
| Admin | không đổi (thấy hết) | không đổi | không đổi |
| Lead / auditor (`approvals.view_domain`) | không đổi | không đổi (lĩnh vực của mình) | không đổi (lĩnh vực của mình, có/không Monitor); `can_act` không đổi |
| Monitor đúng | không đổi (`assigned_sub` ⇒ chỉ người đó) | chỉ phiếu mình quyết định | dòng có `monitor_email` = mình: thấy như cũ |
| Monitor khác | không đổi | chỉ phiếu mình quyết | dòng có Monitor khác: không thấy (như cũ) |
| Người cùng lĩnh vực (không `view_domain`) | không đổi (người duyệt được giao của nhân viên số) | chỉ phiếu mình quyết | **ĐỔI**: dòng CHƯA có `monitor_email` ⇒ thấy (chỉ xem); dòng có Monitor ⇒ không; `can_act` = False như trước |
| Người lĩnh vực khác | không đổi | không đổi | không thấy |
| Không có lĩnh vực | không đổi | không đổi | không thấy |
| Dòng không có `domain` | — | — | không mở thêm (fail-closed) |
| Service principal | không đổi | không đổi | không mở thêm |
| Thẻ chat (pending) | **ĐỔI**: trước = mọi phiếu chờ của ca làm trong tenant; sau = chỉ phiếu người xem thấy trong danh sách | — | — |

"Thuộc lĩnh vực" = có cặp (domain, rank) bất kỳ trong `authz_evaluator.principal_pairs(p)` (`member_domains`), không đòi `approvals.view_domain`.

## Test

- `test_approval_view_matrix.py`: 53 test — 47 test hành vi KHÔNG đổi viết trước, XANH trên mã chưa sửa (chạy: 47 passed / 6 failed, 6 đỏ là nhánh mới); sau sửa 53 passed.
- `test_approval_chat_visibility.py`: 14 test (relay, overlay, thẻ muộn, 3 cửa stream: confirm/sheet/chain, "luật chat = luật danh sách", tenant khác, không principal ⇒ đóng).
- Chạy pure: `python -m pytest <files> --noconftest -o addopts='' -q` trên 9 file liên quan: **290 passed, 1 skipped, 1 failed, 5 errors**. 1 failed (`test_chat_run_chain::test_no_handoff_stream_is_byte_for_byte_what_it_was`) và 5 errors (`test_approval_scope` — cần PG/`pg_store`) là có sẵn: đã chạy lại trên cây chưa sửa (`git stash -u`): `test_chat_run_chain` + `test_chat_gateway_routes` + `test_kb_chat_viewer` cho 7 failed y hệt (cùng lỗi `_Conn has no attribute 'cursor'` / thiếu DB), không phát sinh mới.
- **Đỏ khi hoàn lại phần sửa** (đã chạy):
  - hoàn `_approval_scope.py` + `routes_approval_failed_runs.py`: `test_approval_view_matrix` 6 failed + `test_approval_scope::test_failed_run_visible_matrix[operator…]` đỏ (7 failed); trả lại ⇒ xanh.
  - hoàn 4 file chat (`routes_chat_gateway`, `_chat_dispatch`, `_kb_chat_follow`, `_kb_chat_viewer`): `test_approval_chat_visibility` 10 failed / 4 passed; trả lại ⇒ 14 passed.
- `ruff check` các file đổi + `services/api`: All checks passed. `scripts/lint-guardrails.sh --staged` (đã `git add` tạm rồi `git restore --staged`): ALL CLEAN.

## Chưa chạy được (nói thẳng)

- **Test cần PG** (`test_approval_scope.py` phần `pg_store`, `test_routes_approval_failed_runs.py` kể cả 2 test mới, `test_approval_self_decision.py`): `bash scripts/test-eks.sh …` thất bại trên máy này ở bước ECR. Lỗi nguyên văn: `/c/Users/Phuong Anh/tools/awscli/Scripts/aws: line 14: import: command not found … ✗ ECR get-authorization-token failed (profile agentos-dev) — needs ecr:GetAuthorizationToken (OQ-1)`; thử bọc `aws.cmd` cũng lỗi `ModuleNotFoundError: No module named 'awscli'` (AWS CLI Windows hỏng môi trường). Không mock hạ tầng; 2 test PG mới viết theo đúng kiểu fixture của file nhưng **chưa được chạy**.
- E2E trên cluster (G1.7) chưa chạy; sau deploy B kiểm bằng tài khoản thật.

## Việc cần B xem (open question)

1. Thẻ chat **đã quyết định** (approved/rejected) trong transcript KHÔNG đổi (vẫn hiện kết quả cho người hỏi): luật danh sách ẩn phiếu đã quyết của người khác với người thường, áp nguyên văn sẽ làm người tạo yêu cầu không thấy kết quả duyệt trong chat (và vỡ `test_a_settled_card_shows_its_final_state_on_reload`). Em chỉ áp C-3 cho thẻ **đang chờ** (đúng chỗ owner nêu: `list_approvals(status="pending")`). Cần B chốt có áp cho thẻ đã quyết không.
2. Fallback của overlay khi `with_viewer_state` lỗi tổng (đường `except` trả thẻ lưu sẵn, không có `can_decide`) giữ như cũ.
3. Người xem không thấy phiếu `pending` nhận thẻ trơn có `approval_id`/`run_id`/`state` và lý do "Phiếu này không nằm trong danh sách duyệt của anh chị." (không có tên người duyệt, thời gian, ghi chú).
4. `_approval_card` của overlay gọi `visible_to` mỗi thẻ pending: 1 lần `membership` batch/phiếu, chấp nhận được (thẻ ít); phiếu của tenant khác đi `_visible_rows` (hiếm).

## Bổ sung của orchestrator (2026-12-16) — lỗi B phát hiện ở tab Chờ duyệt

- Triệu chứng: khaidd3 (nhân viên AMS) thấy phiếu W1-02 đã giao cho Monitor duytt37, kèm dòng "Anh chị xem được phiếu này nhưng không phải người duyệt được giao".
- Gốc: mọi bước duyệt của `wf_ams_w1_02` khai `visible_to_roles: [ams.lead, ams.operator, ams.approver, ams.auditor]`; `readmit_by_role` mở lại phiếu cho bất kỳ vai nào trong đó, kể cả phiếu đã có `assigned_sub`. Ma trận stage 1 bỏ sót vì fixture `inbox` thay `readmit_by_role` bằng hàm rỗng.
- Sửa (tầng chung, không sửa pack): phiếu có `assigned_sub` chỉ được `readmit_by_role` mở thêm cho người là lead / auditor của lĩnh vực của ca làm (`_approval_scope.manager_domains`, từ `principal_pairs`, không đòi `approvals.view_domain`); lĩnh vực không xác định ⇒ không mở (fail-closed). Phiếu chưa có Monitor giữ như cũ (cả nhóm xem).
- Test: `test_approval_view_matrix.py` +5 (nhân viên AMS không thấy phiếu đã giao Monitor; lead/auditor vẫn thấy, chỉ xem; phiếu chưa có Monitor vẫn mở cho nhóm; lĩnh vực không rõ ⇒ không mở; `manager_domains`). Bỏ nhánh sửa ⇒ 2 test đỏ; trả lại ⇒ xanh. `test_approval_required_visibility.py` 20 passed.
- Docs VN/EN: thêm dòng luật tab Chờ duyệt.
