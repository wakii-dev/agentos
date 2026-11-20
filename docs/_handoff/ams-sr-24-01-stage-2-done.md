# ams-sr-24-01 — Stage 2 done (T-7b…T-7d: workflow `wf_ams_sr_24_1`, W1 routing, golden, tests) · #2205
> Spec `docs/specs/ams-sr-24-01.html` (bản 4.9; R-10, R-12, R-13, R-14; AD-1…AD-7) · reads `ams-sr-24-01-stage-1-done.md`
> (hai kỹ năng đọc + mock). Nhánh `feat/2205-ams-sr-24-01`, MR !609. Đã commit và push; đã merge `origin/ci` vào nhánh
> nhiều lần (lần cuối `1fb2713d`, 2026-11-19). Số phiên bản và số workflow cuối cùng nằm ở mục "Số cuối cùng" ở cuối file;
> các bảng cũ hơn trong file là lịch sử của từng lần gộp. Chạy offline (xem "Chưa kiểm").
> Khuôn: `wf_ams_sr_22_1` (fragment viết tay, cùng pack W2) + `docs/_handoff/ams-sr-22-3-aegis-stage-1w-done.md` (W1).

## Workflow `wf_ams_sr_24_1` 1.1.0 (tenant `long_chau`, published, chỉ đọc, 0 bước duyệt, 0 bước ghi)
`s00a_jira_get_issue` → `s00b_ticket_facts` (MSP + mã shop từ ô nhập hoặc tiêu đề / mô tả ticket; khoảng ngày; Monitor) →
`s01a_get_inventory` ∥ `s02a_get_booking` (for_each trên Monitor, `item_actor_sso`, 1 mục) → `s02b_check` (dữ kiện + câu mô tả)
→ `s03a_detect` (`rule_table_decision`, 5 kết luận) → `s03b_conclusion` (`ams_w2_conclusions`) → `s03c_ticket_text` →
`s03d_handoff` (→ `wf_ams_w1_02`: `no_book`, `orphan_book`, `book_has_transactions`) hoặc `s03e_handoff_w104` (→ `wf_ams_w1_04`: `missing_info`, `read_failed`; bản 4.12, #2377, đúng một handoff mỗi lượt). Không kỹ năng mới, không loại kỹ năng mới.
| Kết luận | Điều kiện | PL / người nhận ca |
|---|---|---|
| `missing_info` | thiếu MSP hoặc mã shop hợp lệ (không gọi aegis) | không / không. W1-04 hỏi lại requester (`Dear anh/chị [~reporter],`, giữ trạng thái ticket) |
| `read_failed` | một trong hai lần đọc lỗi (không bao giờ là orphan) | không / không. W1-04 báo Monitor (không lời chào, giữ trạng thái); từ ci #2352 nền tảng giữ handoff khi lỗi là lỗi HỆ THỐNG (lượt `failed`, tab «Chạy lỗi»), chỉ lỗi nguồn TRẢ LỜI (vd cổng 403) mới ra W1-04. Bản 4.9 từng gán PL1.1 / `105671`; bỏ ở bản 4.12 (lỗi hệ thống không đổ cho người khác, chuẩn §3) |
| `no_book` | đọc sạch, không kho nào có `quantityOrder` ≠ 0 (hoặc không có dòng) | không / không (chỉ báo) |
| `orphan_book` | đọc sạch, có ít nhất một kho `quantityOrder` ≠ 0 (không cộng bù giữa kho), 0 giao dịch trong khoảng ngày | PL1.1 / `105671` (clear tay, kiểm lại tồn kho, báo Requester) |
| `book_has_transactions` | đọc sạch, có ít nhất một kho `quantityOrder` ≠ 0, ≥ 1 giao dịch | không / không (chỉ báo Requester kèm danh sách giao dịch; bản 4.9) |
Đọc "thành công" nhưng sai dạng (thiếu `items`, hoặc một dòng tồn không có `quantityOrder` dạng số; booking thiếu `items`) là `read_failed` (bản 4.9).
Khoảng ngày (bản 4.7, theo sheet): 90 ngày trước ngày tạo ticket → 31/12 năm tạo ticket, trang 1, 200 dòng (AD-6). Không Monitor hoặc ticket không đọc
được ⇒ `degraded` có lý do, không kết luận, không chuyển việc (như SR-22.1).

## Files changed
| File | Change |
|---|---|
| `packs/authoring/fragments/wf_ams_sr_24_1.json` | **mới**: workflow + 2 server aegis (`lc-inventory-read`, `lc-booking-read`, L0, `token_strategy user`) + nhãn intent + tenant |
| `packs/authoring/ams-w2-order-payment-investigation.json` | `include_workflows` + `wf_ams_sr_24_1`; `ams_w2_conclusions` 1.19.0 (của `origin/ci`) → **1.20.0** (+5 dòng SR-24.01); 1 dòng `_comment` |
| `packs/ams-w2-order-payment-investigation.json` | pack hoàn chỉnh: workflow thêm vào cuối, 2 server, bảng kết luận, `deployment.workflow_tenants`, nhãn, `_comment`. Cắt ghép từ `_finished()` (đường finish duy nhất); 20 workflow cũ giữ nguyên byte |
| `packs/drafts/ams-w1-ticket-coordination.json` | + dòng route `SR-24.01 → wf_ams_sr_24_1` (để `derive_dispatch` / `widen_contracts` mở rộng input hand-off cho workflow, như INC-21.1) |
| `packs/ams-w1-ticket-coordination.json` | `ams_use_case_routes` **1.10.0**, `ams_use_case_keywords` **1.11.0** (6 luật TADS, không dùng từ "book" trần), `ams_use_case_fields` **1.16.0** (`TADS · SR-24.01` monitor_only, `monitor_ams_required: false`), `wf_ams_w1_01` **1.45.0** (+ target). Mỗi số cao hơn `origin/ci` (1.9.0 / 1.10.0 / 1.15.0 / 1.44.2) đúng một bước, vì `ci` đã dùng các số đó cho dòng khác |
| `services/tests/fixtures/workflow_golden/wf_ams_sr_24_1{,_broken}.jsonl` | **mới**: 9 ca strict / 1 ca broken |
| `services/tests/test_ams_2205_sr2401_pack.py` (20 hàm test = 28 ca pytest), `…_routing.py` (12 hàm = 59 ca) | **mới** |
| `scripts/e2e/fixtures/pack_goldens.json` | + hàng `wf_ams_sr_24_1` / `long_chau` |
| `docs/integrations/mcp-requirements.{html,xlsx}`, `mcp-tool-contracts.html` | sinh lại sau merge `ci` (82 workflow, 200 tool; chạy 2 lần cùng md5). Cũng gồm phần lệch của stage 1 (stage 1 chưa sinh lại) |
| `docs/specs/_tools/dwf_catalog.py` | khoá `"RSA LC"` (OQ-6, stage trước) |
| **ngoài danh sách (chỉ sửa dòng ghim, đỏ nếu không sửa):** `test_s1_w1_pack.py`, `test_ams_2054_inc031_followups.py` (W1-01 1.45.0), `test_ams_2126_sr231_pack.py`, `test_ams_2132_sr221_pack.py` (bảng W1 + W1-01), `test_s3_w2_pack.py`, `test_s3_w2_golden.py`, `test_s3_w2_inc032_pack.py` (bảng kết luận 1.20.0, số workflow 21) |
`test_s3_w2_pack.py` còn một ghim đổi nội dung: "không dòng nào của `ams_w2_conclusions` có assignee" (#2068) thành "đúng hai dòng SR-24.01 (`read_failed`, `orphan_book`) có `105671`" (bản 4.9; trước đó ba dòng); từ bản 4.12 (#2377) đúng một dòng (`orphan_book`).
Không dùng `dwf-tool-bindings.json`: workflow là fragment viết tay như SR-22.1 / SR-23.x (T-7a bỏ).

Sau merge `ci`, merge sạch về chữ nhưng làm đỏ 4 test của nhánh, đã sửa: dòng `SR-24.01` trong `ams_use_case_fields` thiếu cột
`monitor_ams_required` (`ci` thêm ở #2218); `wf_ams_sr_24_1` trong pack W2 có thứ tự `inputs` lệch bộ sinh (lấy lại từ `_finished()`);
`test_ams_2205_sr2401_routing` không còn ghim vị trí target sau SR-22.3 (nay ở cuối `allowed_targets`) và dòng fields có thêm cột
mới; `test_s1_w1_pack` đặt dòng SR-24.01 cuối danh sách fields.
## Kiểm bằng lệnh, trước khi merge `ci` (offline, Python 3.12 trong `tmp/venv-2205`; máy không có PG / kubectl)
- Golden `wf_ams_sr_24_1` (fake engine, `run_golden`): **strict 1.0, evidence 1.0, unapproved_writes 0, rc 0**; `_broken` rc 1.
- Giá trị từng ca đã đọc bằng mắt trước khi ghim: shop 99241 → `orphan_book` (book 40 ở kho 99241010, 0 giao dịch); 99242 → `no_book`;
  99243 → `book_has_transactions` (2 giao dịch, có thể bán −70); 99249 → `read_failed` (504 cả hai); ticket đúng dạng thật TADS-67005.
- `pack_lint` W2: 0 finding (lần đầu có 2 finding: thiếu ví dụ intent, đã thêm). W1: 2 finding = baseline (`voucher_code` của INC-07.1, `shop_value` của SR-05.1).
- Nhóm test liên quan (xem lệnh trong `tmp/files.txt` lúc chạy, 28 file): danh sách đỏ trên nhánh = danh sách đỏ trên worktree sạch HEAD
  (19 failed + 4 errors, đều có sẵn: lint/golden/finisher/fixture PG), 0 đỏ mới; +75 test mới xanh.
- `ruff` các file test đổi: sạch. `check_pack_versions --base origin/ci`: rc 0.

## Kiểm bằng lệnh, sau merge `ci` (2026-11-18, offline, `--noconftest`)
- Chạy lại các file SR-24.01, ghim W1/W2, `library-lc`, mock catalog, conformance, contract doc: 1032 passed, 8 failed. Cả 8 cũng đỏ
  trên `origin/ci` sạch (chạy cùng lệnh); `test_mcp_tool_contracts_doc` đỏ trên `ci`, xanh trên nhánh này.
- `pack_lint` W2 và `library-lc`: 0 finding; W1: 3 finding hand-off, giống hệt `origin/ci`. `check_pack_versions --base origin/ci`: rc 0.
- `secret-scan.sh` trên các file đổi so với `origin/ci`: CLEAN.
- `scripts/wf_readiness.py --workflow wf_ams_sr_24_1` (offline): 24 ok, 2 missing, 14 unknown. Hai missing là `verified_against: null` ở
  `tools/mcp_mock/fixtures/lc-inventory-read.json` và `lc-booking-read.json` (ghi ngày sau lần gọi thật đầu tiên); 14 unknown vì không có
  registry hay DB của cluster.
## Kiểm thật trên Jira (chỉ đọc, 2026-11-17)
- TADS-67005: tiêu đề "Hỗ trợ check book MSP: 00006938. Shop: 80938", mô tả bảng wiki "Mã shop | MSP"; assignee là dev RSA (tài khoản không ghi ở đây).
- JQL `assignee = 105671` khớp TADS-67005; tìm theo tên đăng nhập khác của cùng người không khớp. Username Jira của người nhận ca là `105671`.
- Jira hiển thị tên trong kết quả tìm kiếm lúc là username, lúc là tên đầy đủ: không dùng kết quả hiển thị để đoán username.

## Chưa kiểm
- Chạy qua AgentOS thật: W1-01 nhận diện ticket → W2 → W1-02 duyệt → Jira. T-A đã xong (aegis !320 merge, `deliver-ci` tạo hai server
  lúc 04:23 UTC 2026-11-18); còn thiếu merge MR !609, deploy EKS, và các mục dưới.
- Console đã cấp `lc-inventory-read` / `lc-booking-read` cho use case AMS chưa; `AGENTOS_MCP_AEGIS_BASE_URL` có được đặt trên `ci-agentos`
  chưa (values trong `infra/helm` không đặt; thiếu thì hai server vẫn gọi mock).
- Aegis có chấp nhận phiên SSO của Monitor cho hai server mới không (OQ-8): chưa có lần gọi thật nào bằng token người dùng.
- Khoảng ngày: bản 4.7 theo sheet là 90 ngày, đơn gây book cũ hơn 90 ngày sẽ bị kết luận `orphan_book` (AD-6).
- W1-02 có gán `105671` thành công bằng `ams_w2_conclusions.assignee` không (chưa có ca E2E).
- PL1.1 là PL đúng của SR-24.01 (OQ-15b, giả định theo SR-22.3).
- Test PG trên EKS (`scripts/test-eks.sh`) chưa chạy.

## Số cuối cùng (sau gộp `origin/ci` `1fb2713d`, 2026-11-19; các bảng bên dưới và bảng "Files changed" là lịch sử từng lần gộp)
| Đơn vị | `ci` | nhánh |
|---|---|---|
| `ams_use_case_routes` / `ams_use_case_keywords` / `ams_use_case_fields` (W1) | 1.10.0 / 1.11.0 / 1.20.0 | 1.11.0 / 1.12.0 / 1.21.0 |
| `wf_ams_w1_01` | 1.46.1 | 1.47.0 |
| `ams_w2_conclusions` (pack W2 và overlay `authoring/`) | 1.22.0 | 1.23.0 |
| `library-lc` | 1.6.0 | 1.7.0 |
| `wf_ams_sr_24_1` | — | 1.0.0 (workflow thứ 23 của pack W2) |
Kiểm: `check_pack_versions --base origin/ci` rc 0.

## Gộp `origin/ci` 54aa1ccb (2026-11-18)
19 file xung đột. Cách giải: lấy phía ci làm nền, thêm đúng phần của SR-24.01; pack W2 hoàn chỉnh lấy bản ci rồi ghép
`wf_ams_sr_24_1` + 2 server + 5 dòng bảng từ đường finish duy nhất (21 workflow của ci giữ nguyên nội dung).
| Đơn vị | ci | sau gộp | Lý do |
|---|---|---|---|
| `ams_w2_conclusions` | 1.20.0 (+ INC-19.1) | **1.21.0** | ci đã dùng 1.20.0 cho nội dung khác |
| `ams_use_case_fields` | 1.19.0 | **1.20.0** | + dòng TADS · SR-24.01 sau 3 dòng mới của ci |
| `ams_use_case_routes` / `keywords` | 1.9.0 / 1.10.0 | 1.10.0 / 1.11.0 | không đổi so với nhánh |
| `wf_ams_w1_01` | 1.45.5 | 1.46.0 | chỉ khác ci ở `allowed_targets` + `wf_ams_sr_24_1` |
| `library-lc` | 1.6.0 (+ refund) | 1.7.0 | hai kỹ năng SR-24.01 nối sau kỹ năng refund của ci |
- `dwf_catalog.py`: ci tách lc-promotion-read / lc-refund-read / lc-voucher-read sang `dwf_catalog_lc_reads.py`; hai server
  SR-24.01 vẫn nằm trên dòng lc-rsa-order-read; khoá "RSA LC" giữ nguyên; 500 dòng.
- Tài liệu sinh lại: 71 → 73 hệ thống, 199 → 201 tool, 81 → 82 workflow (chạy 2 lần cùng md5).
- Kiểm: 35 file test liên quan, danh sách đỏ sau gộp = danh sách đỏ trên `origin/ci` sạch (sau khi sửa ghim
  `PREVIOUS_LAST` của `test_lc_inventory_booking_library_defs.py` sang kỹ năng refund). `pack_lint` W2 / library-lc 0 finding,
  W1 4 finding = ci. `check_pack_versions --base origin/ci` rc 0 (chỉ cảnh báo #2068). Secret scan sạch.
- Cột mới của ci `monitor_ams_required`: dòng SR-24.01 để `false`, giống SR-22.1 / SR-22.3 (chưa có quyết định khác).
