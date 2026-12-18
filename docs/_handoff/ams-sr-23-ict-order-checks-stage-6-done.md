# AMS SR-23 — Stage 6: SR-23.2 R-11 log NV chọn / đổi KM (#2912)

Spec: `docs/specs/ams-sr-23-ict-order-checks.html` (R-11a…R-11d, AD-17…AD-22, OQ-21…OQ-24, T-8),
duyệt 2026-12-09 (`approve spec ams-sr-23-ict-order-checks`). Nền: `origin/ci` 3fc6679 (đo chính ở 8a35916e).
Nguồn: nghiệm thu AMS sheet 17/11 (FADS-52162 FB-0025); team ICT 09/12: RSA không lưu lịch sử
CTKM trên đơn; AMS đồng ý «NV – giờ – chọn/đổi KM» lấy từ log; chủ use case: giữ PartialReturn.

## Đã làm

| Việc | Chỗ | Version |
|---|---|---|
| 4 bước mới: `s01d_log_scope` (hạn lưu + cửa sổ) → `s01e_search_promotion_log` (1 lời gọi, `scope=actions`, size 500) → `s01f_promotion_log_rows` → `s01g_promotion_log` (một câu, ≤ 10 dòng) | fragment `wf_ams_sr_23_2.json` | 1.4.0 → 1.5.0 |
| Câu «Thao tác khuyến mãi của NV (theo log): …» vào ghi chú ticket, dòng info ảnh bằng chứng, bảng chat | `s03d_ticket_text`, `s02h_check`, `s03c_evidence`, `result_steps` | — |
| Câu R-11c khi mã requester nêu không có trên đơn | `s03d_ticket_text.history_sentence` | — |
| Đầu vào nâng cao `as_of` (mặc định D) | fragment inputs | — |
| Server `ict-log-read` (skill_owner_secret, log-center-ict, `allow_tools: [searchRsaOrderLogs]`) | fragment `mcp_servers` | — |
| Bảng `ams_promotion_log_actions` (POST /api/v1/cart/selected-promotion → «chọn / đổi KM») | overlay W2 | 1.0.0; pack 0.7.52 → 0.7.53 |
| Định nghĩa một tool `mcp_ict_log_read_search_rsa_order_logs` | `library-log-center.json` | 1.0.0; pack 1.1.0 → 1.2.0 |
| Pack W2 đã hoàn thiện: chỉ ghép `wf_ams_sr_23_2`, bảng mới, server mới, pack_version, 1 dòng `_comment` từ generator (phần còn lại của generator đã lệch pack đang ship ở ~15 workflow trên ci — không đụng) | `packs/ams-w2-order-payment-investigation.json` | — |
| Mock 3 khoá `ICT-MOCK-0201\|actions\|02:55Z\|<cuối as_of UTC>` | `tools/mcp_mock/fixtures/ict-log-read.json` | — |
| Golden +6 ca (l1…l5, r_), 52 ca cũ đổi ghi chú (chỉ thêm 2 câu mới, kiểm bằng script), `mock_servers` + ict-log-read | `wf_ams_sr_23_2.jsonl` (+ `_broken`) | 71 ca |
| Test mới 26 + sửa 3 test (tập skill đọc, `as_of`, danh sách skill thư viện) | `test_ams_2912_sr232_promo_log.py`, `test_ams_2084_sr232_pack.py`, `test_ict_log_library_defs.py` | — |

Chênh với bản duyệt (ghi ở AD-17): skill vai trò `mcp_log_search` bị cổng biên dịch từ chối khi
server / tool là hằng ⇒ định nghĩa một tool mới, khuôn INC-12.1.

## Đo (offline, fake engine, `--noconftest`, venv `D:/FRT/agentos/.venv`)

- Golden SR-23.2: 71/71 strict 1.0, evidence 1.0, 0 ghi chưa duyệt; `_broken` thoát 1.
- `test_ams_2912_sr232_promo_log.py`: 26 passed, gồm 4 đột biến đỏ khi gỡ (lọc mã NV, hạn lưu,
  bảng hành động, câu R-11c).
- `scripts/check_pack_versions.py --base origin/ci`: exit 0. `scripts/secret-scan.sh` trên diff: CLEAN.
- Bộ liên quan (W2 golden, SR-23.x, log trace, thư viện log, W3, INC-15.1): 22 đỏ, **trùng từng tên**
  với `origin/ci` 8a35916e sạch (worktree `tmp/wt-2912-base`). Nhánh không thêm đỏ.

## Đỏ có sẵn trên ci (không thuộc #2912 — cần issue riêng)

1. Generator toàn repo hỏng: `FinishError ams-w3-finance-reconciliation.pack.tables.ams_w3_conclusions:
   an extension needs a version and a default per new column` ⇒ mọi test dùng `finished_text`
   (vd `test_the_finished_workflow_is_the_fragment`, `test_b1_f9_…`) đỏ.
2. `test_s3_w2_golden`: SR-20.1 `_broken` có 2 ca; golden SR-03.1, INC-15.2 đỏ.
3. `test_ams_log_trace_golden`: 11 test đỏ.
4. `test_ams_2065`: SR-03.1 / SR-20.1 chưa được khai trong bảng Monitor SSO.
5. 4 test SR-23.2 cũ còn chữ trước #2812 («Đề nghị requester …», «tài khoản chạy chưa có quyền…»,
   bảng trường bắt buộc, version).

## Chưa chạy

- `scripts/test-eks.sh` (AWS của máy này thiếu `ecr:GetAuthorizationToken`) ⇒ 1 test cần PG
  (`test_s1_w3_pack::test_installs_tested_refuses_publish_until_bound_then_publishes`) chưa chạy.
- E2E CI (cần deploy): chat bằng tài khoản tenant fptshop trên một đơn ICT tạo trong 7 ngày có chọn KM.
- Khoá Log Center `log-center-ict` của chủ nhân viên số W2 trên CI (OQ-24).
## Nghiệm thu E2E CI — 2026-12-10 (SR-23.2 1.5.2 · W1-01 1.115.0 · W1-02 1.65.0)
Mục «Chưa chạy» ở trên: E2E CI và OQ-24 đã xong; `scripts/test-eks.sh` vẫn chưa chạy.

| Feedback AMS | Ticket | Run | Kết quả |
|---|---|---|---|
| FB-0022 không bắt buộc mã user thao tác | FADS-53458 | `run_7c01e549935145c3` | ✅ |
| FB-0023 kết luận Bước 8: Assignee = Monitor, giữ Open | FADS-53489 | `run_7955f336a5b84ecb` → `run_c3391ba5a3a34bff` | ✅ Assignee 39668, «0. OPEN» |
| FB-0025.1 log NV chọn / đổi KM | FADS-53472 | `run_5ad96fd1ba844b01` | ✅ đọc Log Center (OQ-24 xong) |
| FB-0025.2 trạng thái đơn nguyên văn | FADS-53458 | `run_7c01e549935145c3` | ✅ |
| FB-0025.3 bỏ giờ chốt đơn | FADS-53458 | `run_7c01e549935145c3` | ✅ |

Ticket test FADS-53458 / 53459 / 53460 / 53472 / 53489 đã chuyển «10. Cancelled».
Ngoài phạm vi SR-23.2 (khung comment dùng chung W1, chủ use case quyết định không sửa): câu mở đầu
comment Bước 8 của W1-02, câu hỏi lại thiếu thông tin của W1-01, Assignee ở nhánh hỏi lại W1-01 (#2993).
