# ams-sr-01-2 — Stage 1 done, Agent B (W1 pack: gate, keywords, fields)
Agent B bị huỷ giữa chừng; orchestrator đã kiểm và sửa. Nhánh `feat/2746-ams-sr-01-2`, chưa commit, chưa push. Số liệu lấy từ `git diff` của hai pack W1, từ `services/tests/test_ams_2746_sr012_w1.py` và từ các log trong `d:/private/tmp-vac/logs/`.

## Pack W1 (authoring + hoàn chỉnh)
Files: `services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json`, `services/runtime/workforce_seed/packs/authoring/ams-w1-ticket-coordination.json` (authoring chỉ đổi 1 dòng `_comment` + version W1-01).

| Bảng / workflow | Cũ → mới | Thay đổi |
|---|---|---|
| `ams_required_fields` | 1.11.0 → 1.12.0 | thêm 2 dòng SR-01.2 (bên dưới) |
| `ams_use_case_keywords` | 1.32.0 → 1.33.0 | SR-01.2 từ 2 lên 5 dòng (thêm 3 dòng, bên dưới); sửa `none_of` của dòng SR-18.1 «active lại mã KH» |
| `ams_use_case_fields` | 1.37.0 → 1.38.0 | thêm 1 dòng `VADS · SR-01.2` |
| `wf_ams_w1_01` | 1.95.2 → 1.95.3 | chỉ đổi version (không đổi bước) |
| `wf_ams_w1_02` | không đổi | diff không có dòng nào của nó |

Dòng thêm vào `ams_required_fields` (nguyên văn):
- `{use_case: "SR-01.2", field: "image", label: "ảnh user đính kèm trên ticket", pattern: "", source: "image_attachment", ask: "Anh/chị đính kèm giúp em ảnh user gửi kèm yêu cầu (ảnh chụp màn hình hoặc chứng từ)", tier: ""}`
- `{use_case: "SR-01.2", field: "customer_code", label: "mã profile khách hàng (mã LP hoặc SĐT, cần ít nhất một)", pattern: "(?<![a-z0-9])lp\\d{7,18}(?!\\d)|(?<!\\d)(?:0|\\+?84)[ .\\-]?[35789](?:[ .\\-]?\\d){8}(?!\\d)", source: "text", ask: "Anh/chị bổ sung giúp em mã khách hàng Long Châu hoặc số điện thoại của khách cần xử lý", tier: ""}`

Dòng thêm vào `ams_use_case_keywords` (cả ba `use_case: SR-01.2`, `project: VADS`, `weight: 3`, `none_of: []`): `all_of` = `(?i)vô\\ hiệu\\ (?:hóa|hoá)` · `(?i)ngừng\\ hoạt\\ động` · `(?i)khóa\\ profile|khoá\\ profile`.
Sửa `none_of` của dòng SR-18.1: `(?i)vô\\ hiệu\\ ho[áa]` → `(?i)vô\\ hiệu\\ (?:hóa|hoá)` và `(?i)khoá\\ profile` → `(?i)khóa\\ profile|khoá\\ profile` (ticket viết «hóa»/«khóa» hoà điểm 3-3 với SR-01.2 nên không route được).
Dòng thêm vào `ams_use_case_fields`: `{project: "VADS", use_case: "SR-01.2", pl: "", epic: "", assignee: "", monitor_only: true, monitor_ams_required: false}`.

~33 file test chỉ đổi số version ghim (`git diff --stat -- services/tests`: 33 files, 51 insertions, 51 deletions). Test mới: `services/tests/test_ams_2746_sr012_w1.py`.

## Baseline so với nhánh (cùng danh sách file `d:/private/tmp-vac/logs/b_files.txt`, trừ test mới)
- Nền sạch `origin/ci` 4120a806 (`base_tests.log`): 18 failed + 9 errors.
- Nhánh (`b_tests.log`): 20 failed + 9 errors, 1282 passed.
- Đỏ MỚI đúng 2, đã sửa:
  - (a) `test_ams_2332_monitor_gate_by_route.py::test_the_fixture_covers_the_reproduced_gap`. Root: dòng `ams_use_case_fields` VADS·SR-01.2 mới làm số use case chưa có dòng giảm 29 → 28 (đúng chủ ý). Fix: hạ mốc ratchet thành `>= 28`, chú thích `#2746: SR-01.2 got its row` (cách đã dùng cho #2652, #2465).
  - (b) `test_s1_w1_pack.py::test_the_only_lint_finding_is_the_rai_checklist`. Root: W1-01 `s07c_action` bàn giao `channel`, `customer_phone`, `message_content`, `message_date` mà `wf_ams_sr_01_2` mới không khai báo (sẽ bị từ chối lúc chạy). Tầng: pack W5 hoàn chỉnh được áp delta bằng tay ở Stage 1-A, bỏ qua bước `widen_contracts` (`scripts/_pack_from_template_finish.py:401`) của bộ sinh. Fix: chạy chính `widen_contracts` trên mọi pack, lấy đúng 4 khai báo nó tạo cho `wf_ams_sr_01_2` (`handoff_only`, `advanced`, `required: false`) và thêm vào pack W5 (indent 2, `ensure_ascii` False, CRLF). `wf_ams_sr_01_2` nay có 44 inputs như SR-18.1 (fragment 40; 4 input widen chỉ nằm ở pack).
- Sau fix: `test_ams_2332_*` + test lint + `test_ams_2746_sr012_w1.py`: 86 passed. `check_pack_versions.py` (HEAD và `--base origin/ci`) sạch. `pack_lint` W5 0 finding, W1 0 finding (SyntaxWarning `\[` có sẵn trên nền sạch, 40 lần).

## Nợ phát hiện, NGOÀI phạm vi (không sửa)
`widen_contracts` chạy trên nền sạch `origin/ci` cũng thêm `shop_value` vào 26 workflow (W2, W3, W4, W5, W6). Các pack hoàn chỉnh đã lệch bộ sinh về `shop_value` từ trước #2746. Cần mở issue `kind::tech-debt` riêng.

## Gap còn lại
- «Mô tả lỗi» bắt buộc (sheet AMS): CHƯA có. Diff `ams_required_fields` chỉ có hai dòng `image` và `customer_code`; không có dòng mô tả lỗi, Hành động, Lý do hay họ tên (comment `_comment` ghi: chưa có mẫu mô tả dùng được cho form h3 của VADS). Ghi là gap theo OQ-1 / OQ-10; `test_name_action_and_reason_are_not_required_fields` ghim hiện trạng này.
- Ticket chỉ có SĐT qua được cổng W1 (một dòng hai nhánh); `wf_ams_sr_01_2` tự ra `missing_info` xin mã LP (OQ-8).
- Epic: không có nguồn nên dòng fields để `epic: ""`.
- Không chạy: test cần PostgreSQL, `test-eks.sh`, E2E (B miễn).
