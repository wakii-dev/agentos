# hr-12f — Stage 2 (agent B2) done: hướng dẫn + RAI nháp

Files changed (4):
- `docs/guide/user-guide.html` — đoạn HR-12f (VN) ngay sau 12e.
- `docs/guide/agentops-user-guide.html` — đoạn HR-12f (EN) ngay sau 12e.
- `docs/guide/digital-worker-team-test-guide.html` — dòng nhóm An Xử Lý BHXH: pack 1.5.0, thêm 12f + spec (12e cũng chỉ sửa dòng này, không có hàng riêng).
- `docs/governance/rai/hr-h6-social-insurance.json` — `data_classes.wf_hr_12f` (employee_personal_data, health_data, social_insurance) + revision "2.5" `status: draft`, chữ ký A CHƯA điền. Đầu hồ sơ (pack_version 1.4.0, signed_by/at, authority) giữ nguyên: sửa thì lint RAI mất hiệu lực chữ ký; A ký 1.5.0 thì đổi 3 trường đó. Hệ quả: khi pack lên 1.5.0, pack_lint báo lệch bản RAI cho tới khi A ký (đúng chủ ý).

Verified: json.tool OK; html.parser 3 file OK; secret-scan CLEAN; lint-copy-jargon OK (chỉ quét ui-v2, không quét docs/guide); test_gov_rai_records: 3 đỏ (18 xanh), cùng 3 đỏ trên bản HEAD của file RAI (baseline, không do thay đổi này).
Not verified: hiển thị trình duyệt; không có test nào đọc user-guide.
