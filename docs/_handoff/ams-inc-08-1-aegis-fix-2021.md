# ams-inc-08-1-aegis — fix #2021 (UAT 12/11: lý do lỗi từng đơn bị mất)

> Spec: `docs/specs/ams-inc-08-1-aegis.html` (AD-67, Changelog 2026-11-12, T-29) · Nhánh `fix/2021-ams-inc-08-1-aegis`
> (worktree `tmp/wt-2021`, từ `origin/ci` `fc7a062f`) · Chưa commit, chưa push.

## File đổi

| File | Thay đổi |
|---|---|
| `services/runtime/step_for_each.py` | `ITEM_CAUSE_PATCH = "for-each-item-cause-v1"`; `describe_item_error(exc)` (lỗi Temporal `FailureError` ⇒ `workflow_step_policy._describe_failure`, ngoại lệ thô ⇒ `"Type: message"` như cũ); `run_items(..., describe=describe_item_error)`; `run_on_temporal` truyền `describe_item_error` khi `workflow.patched(ITEM_CAUSE_PATCH)`, không thì `_legacy_item_error` (lượt cũ phát lại chữ cũ). |
| `services/runtime/ai/chat_run_followup.py` | `request_rows` dùng `chat_cards.row_value_text` (formatter có sẵn), bỏ dòng có giá trị rỗng sau khi định dạng. |
| `services/tests/test_for_each_item_cause.py` (mới) | 4 test: `run_items` với `ActivityError` bọc `ApplicationError(type="McpCallActivityError")`; ngoại lệ thô giữ kiểu; Temporal lượt mới (patched) ra nguyên nhân; lượt cũ (chưa patched) ra chữ cũ. |
| `services/tests/test_chat_run_chain.py` | +1 test: ô danh sách hiện `"A, B"`. |
| `docs/specs/ams-inc-08-1-aegis.html` | Changelog, AD-67 (Failure/Root/Why not caught), T-29. |

Pack `ams-w2-order-payment-investigation.json`: **không đổi**. Câu thật của tầng MCP giờ đi vào dòng lý do của `s01b_order_list`
(`'Chưa tra được đơn X trên RSA ICT (' + error[:200] + ') — …'`). Ví dụ với câu `sso_relogin`: phần 200 ký tự đầu chứa
"… Anh chị đăng xuất rồi đăng nhập lại bằng «…»". Còn lại để B/AMS quyết (không sửa ở đây): tiền tố `McpCallActivityError:`
vẫn hiện trong câu, câu bị cắt ở 200 ký tự, và đuôi "AMS tra lại đơn này" vẫn còn sau lý do đăng nhập lại.

## Nguyên nhân gốc

- **A** — `step_for_each.run_items` ghi `f"{type(exc).__name__}: {exc}"`. Trên Temporal `exc` là vỏ `ActivityError`
  ("Activity task failed"), nguyên nhân thật nằm ở `.cause`. Đường lỗi cấp lượt (`workflow.py` `_describe_failure`, R-4)
  đã xử lý đúng, còn đường item thì không. Lý do chưa bắt được: test của `for_each` chỉ ném ngoại lệ thô.
- **B** — `chat_run_followup.request_rows` gọi `str(value)` ⇒ `"['A', 'B']"`.
- **C** (điều tra trên CI, chỉ đọc) — brief ghi sai: `run_127104761bbb4ec2` là **INC-08.1 1.7.0**, không phải W1-02.
  Lượt cha là `run_5f9f56451ce040e6` (W1-01 1.25.3, initiator `ticket_poll`, `_on_behalf_of: tài khoản test quản trị (mật khẩu)`),
  chuyển giao qua `s07c_action`. Trong lượt con:
  - `s00a` (`runner_pat`) đợi đăng nhập khoảng 50 phút rồi chạy tiếp;
  - `s01a[0..1]` bị aegis `getOrderByOrderCode` (`token_strategy=user`) từ chối với `sso_required`, requester
    tài khoản test quản trị (mật khẩu) (tài khoản mật khẩu);
  - lý do của lượt cũng là "ActivityError: Activity task failed" (cùng bug A).

  Cặp v1.6 `run_777f51cd3bee49c3` → `run_09f0f84fc8c6441c` là chuỗi khác: INC-08.1 do một người dùng AMS thật (SSO) chạy chuyển sang
  W1-02 1.12.3. W1-02 succeeded, outcome `rejected` (bị từ chối ở bước duyệt), và mọi bước của nó dùng server `jira`,
  không bước nào cần token SSO của requester.

  Kết luận: hand-off **có** mang danh tính (`_on_behalf_of`); nền tảng từ chối đúng thiết kế (fail-loud, audit
  `sso_required`). Nguyên nhân là **lượt sinh từ trigger chạy thay mặt chủ trigger (tài khoản mật khẩu)** mà lại gọi
  server `user`-strategy. Đây không phải bug nhỏ của nền tảng mà là quyết định cấp owner. Các hướng:
  (a) chủ trigger W1-01 phải là người đăng nhập SSO công ty;
  (b) INC-08.1 sinh từ trigger mà không có phiên SSO của người ⇒ chờ người qua đường `park_if_person_wait` (giống PAT)
  thay vì fail item;
  (c) đừng tự chuyển giao INC-08.1 từ lượt `ticket_poll`.
  Câu `sso_required` cũng nói "anh chị đăng xuất…" với người không có trong cuộc trò chuyện. Chưa sửa; đề nghị mở issue riêng.

## Test

`python -m pytest --noconftest -o addopts='' -p no:cacheprovider` (venv repo):

- `test_for_each_item_cause.py` + `test_chat_run_chain.py` + `test_s1c_data_for_each.py` + item-actor/cross-tenant/replay/
  role-groups/chat_cards: 244 passed, 1 skipped.
  - 11 errors = fixture `pg_conn`/`pg_store` (cần PG; không chạy được khi dùng `--noconftest`).
  - 1 failed `test_project_role_groups.py::test_the_groups_definition_names_no_group_and_keeps_groups_only`
    (`'1.10.0' == '1.8.0'`): cũng đỏ trên HEAD sạch (đã kiểm bằng `git stash`) ⇒ có sẵn trước thay đổi, không do nhánh.
- **Đỏ khi revert** (`git stash` 2 file nguồn): 3 test failed + 2 errors (thiếu `ITEM_CAUSE_PATCH`). Thông báo lỗi:
  `'ActivityError: Activity task failed' != 'McpCallActivityError: FPTShop — …'`.
- `ruff check` 4 file: sạch. `bash scripts/lint-guardrails.sh`: PASSED WITH WARNINGS (cảnh báo có sẵn), index để sạch.

## Chưa kiểm

- Chưa kiểm: pytest PG (`test_s1c_data_for_each.py::test_dev_executor_…`, item-actor PAT, role groups) qua
  `scripts/test-eks.sh` — tạm miễn G13 (local-overrides), sẽ chạy ở chốt chặn trước commit/MR.
- Chưa kiểm: replay Temporal thật với lịch sử cũ (`test_s1c_fix_replay.py` không có fixture chứa item lỗi) và
  time-skipping env; marker `for-each-item-cause-v1` chỉ kiểm bằng monkeypatch `workflow.patched` — tạm miễn G13
  (local-overrides), sẽ chạy ở chốt chặn trước commit/MR.
- Chưa kiểm: deploy + chạy lại FADS-51725 trên ci-agentos (lý do item hiện "đăng nhập lại") — sau merge.
- Chưa kiểm: review G8, scan G9.
