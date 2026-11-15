# ams-inc-11-1-aegis — Stage 3 done (T-4: golden + tests)

> Spec: `docs/specs/ams-inc-11-1-aegis.html` · Issue #2091 · nhánh `feat/ams-inc-11-1-aegis`. Không commit, không push.
> Không sửa: pack/overlay/draft/binding (Stage 2), engine, `infra/`, spec, golden của workflow khác. Pack W2 sha256 trước/sau Stage 3 giống nhau (`4132b1b0…e8f2`).

## Files changed (Stage 3)

| File | Việc |
|---|---|
| `tools/mcp_mock/fixtures/lc-payment-read.json` | + 8 câu trả lời `getPaymentHistory` (xem dưới) + 1 dòng `_comment`. Bản ghi cũ giữ nguyên từng byte (so từng giá trị; diff chỉ xoá 1 dòng = dòng comment cuối được thêm dấu phẩy). |
| `services/tests/fixtures/workflow_golden/wf_ams_inc_11_1.jsonl` | viết lại: 21 ca trên shape 2.0.0, tenant `long_chau`, `mock_servers` jira-requester-read + vac-order-read + lc-payment-read, mọi ca seed ticket riêng (`mock.records.jira-requester-read`). |
| `services/tests/fixtures/workflow_golden/wf_ams_inc_11_1_broken.jsonl` | đúng 1 ca sai có chủ ý (ca biên "bằng nhau" bị kỳ vọng `exceeds_remaining`) — scorer exit 1. |
| `services/tests/test_s3_w2_inc08_media.py` | tách phần dùng chung thành bộ tham số theo `Entry` (workflow, tenant, bước s00b, bước đầu bị bỏ qua, bước đọc đơn, lý do, ca không ảnh, usage, chiến lược hiệu lực): INC-08.1 và INC-11.1; **một test so hai biểu thức `has_media` phải giống hệt** (+ cùng danh sách đuôi trong câu lý do); phần riêng INC-08.1 (guard đọc đơn, cấu trúc `s00c/s01b`, `jira-confluence` giữ nguyên) và phần riêng INC-11.1 (một cờ `go` + một `stop_reason`, thứ tự ảnh/clip → Monitor → mã) giữ nguyên ý. 57 test. |
| `services/tests/test_s3_w2_inc11.py` (mới) | R-13 (chiến lược, for_each + `actor_from`, tool đọc L0 — cổng ADR-0103), ghim golden (5 kết luận + `amount_unknown`, ca biên, số tới từng đồng, mỗi điểm dừng một lý do), red-on-revert của golden. 10 test. |
| `docs/_handoff/ams-inc-11-1-aegis-stage-3-done.md` | file này. |

`test_s3_w2_golden.py`: **không đổi** (các số đếm 15 workflow / 16 lần chạy không thay đổi).

## Fixture `lc-payment-read` (PC-MOCK-11xx, tổng hợp, không PII)

| Mã | total / đã thu / remainingAmount | Dùng cho |
|---|---|---|
| PC-MOCK-1101 | 500000 / 0 / 500000 | **ca biên**: số đợt 500000 = còn lại 500000 ⇒ `within_remaining` (không phải lỗi) |
| PC-MOCK-1102 | 500000 / 500000 / 0 (đã trả) | nhập tay mã đã trả ⇒ `exceeds_remaining` vượt 500000 |
| PC-MOCK-1106 | 500000 / 0 / 500000 | RSA không có `remainingAmount` ⇒ `remaining_unknown` |
| PC-MOCK-1107 | 700000 / 0 / 700000 | còn lại ≠ RSA 500000 ⇒ `remaining_mismatch` (gap −200000) |
| PC-MOCK-1108 | 500000 / 0 / **vắng** | thiếu `remainingAmount` ⇒ `amount_unknown` (vẫn tính được total − real = 500000) |
| PC-MOCK-1109 | 500000 / 200000 / 300000 | `exceeds_remaining` vượt 200000 |
| PC-MOCK-1131 | 500000 / 500000 / 0 (đã trả) | đợt 1 của VAC-MOCK-1103 |
| PC-MOCK-1132 | 1500000 / 200000 / **1000000** | `remainingAmount` ≠ total − real (1.300.000) ⇒ `remaining_payment_calc` khác cố ý (OQ-4); số còn lại = số đợt = RSA ⇒ `within_remaining` |

## Golden (21 ca; tenant long_chau; Monitor `monitor.mau11@mock.example`)

| Nhóm | Ca (id) | Kết quả ghim |
|---|---|---|
| Kết luận (R-4) | `exceeds_remaining_by_200000` · `equal_boundary_is_within_not_an_error` · `within_and_calc_differs_from_remaining` · `remaining_differs_between_rsa_and_payment` · `rsa_remaining_absent_is_unknown_not_zero` · `payment_remaining_absent_cannot_compare` · `typed_code_of_a_paid_order_exceeds` | `exceeds_remaining` (vượt 200.000 đ) · `within_remaining` (biên) · `within_remaining` (calc 1.300.000 ≠ 1.000.000) · `remaining_mismatch` (−200.000) · `remaining_unknown` · `amount_unknown` · `exceeds_remaining` (500.000). Không `pl` ⇒ `degraded` "Chưa có PL cho kết luận X…", `s03c_handoff` skipped; `amount_unknown` ⇒ degraded "Chưa đủ số…", không chuyển. Mỗi ca ghim `over`, `rem_match`, số tiền, `money_text`, `check_id`, `calls.*`. |
| Bàn giao (R-10) | `handoff_with_pl_succeeds` · `amount_unknown_is_never_handed_over_even_with_a_pl` | succeeded + `target_workflow wf_ams_w1_02` · degraded, `s03c_handoff` skipped |
| Dừng có lý do (R-5) | `order_not_found_degrades` (`{}`) · `order_without_payment_codes_degrades` · `two_codes_without_payment_code_lists_both` (liệt kê PC-MOCK-1131, PC-MOCK-1132) · `single_code_already_paid_is_not_the_round` | đúng một câu, `calls.lc-payment-read = 0` |
| Ảnh/clip (R-12) | `media_no_attachment_stops` · `media_only_pdf_and_xlsx_stops` · `media_lookalike_names_stop` (anh-loi-jpg, ghi-chu.jpg.txt) · `media_uppercase_jpg_runs` (.JPG) · `media_only_mp4_runs` | 3 ca dừng: 0 gọi vac + 0 gọi payment, `has_media false`, `lookup []`; 2 ca chạy tiếp, có `pl` ⇒ succeeded + bàn giao |
| Monitor / mã phiếu (R-13, AD-11/12) | `no_monitor_makes_no_aegis_call` · `no_ticket_code_makes_no_aegis_call` · `media_then_monitor_then_code_one_reason_only` | 0 gọi aegis; ba thứ cùng thiếu ⇒ chỉ lý do ảnh/clip |

Kết quả: `test_the_golden_passes_every_r8_gate[wf_ams_inc_11_1-long_chau]` xanh (decision_strict 1.0, evidence 1.0, 0 ghi, pii 0); `test_the_deliberately_broken_case_exits_non_zero[wf_ams_inc_11_1]` xanh (exit 1).
Kỳ vọng viết tay (không đọc ngược từ engine); chạy đầu tiên chỉ lệch ở chỗ tôi ghim `steps.s02a_get_payment_history.status = skipped` — bộ chạy giả báo `succeeded` với 0 phần tử (không mô hình hoá guard của for_each), nên đổi thành `calls.lc-payment-read.getPaymentHistory = 0`.

## Cổng thoát

```
python -m pytest --noconftest -q -p no:cacheprovider -o addopts='' services/tests/test_s3_w2_golden.py services/tests/test_s3_w2_inc08_media.py \
    services/tests/test_s3_w2_inc11.py services/tests/test_mcp_mock_catalog.py services/tests/test_mcp_catalog_aegis.py
→ 471 passed, 15 errors in 302.81s            (nhánh này)
→ 426 passed, 15 errors in 256.97s            (origin/ci sạch, git archive, cùng 4 file cũ)
```
Danh sách 15 error (fixture `pg_conn`, `--noconftest`): **giống hệt từng tên** (`diff` rỗng). Không còn test đỏ mới: ca `[wf_ams_inc_11_1-long_chau]` đỏ ở cuối Stage 2 nay xanh.
`ruff check services/tests/test_s3_w2_inc08_media.py services/tests/test_s3_w2_inc11.py` → All checks passed (ruff ở `~/.local/bin/ruff`, không có trong `.venv`).
Thêm: `test_lc_library_defs.py` (hợp đồng fixture lc-payment-read), `test_vac_sales_library_defs.py`, `test_s3_w2_pack.py`, `test_ams_2065…` → 82 passed, 2 failed + 2 errors **đúng danh sách có sẵn** trên origin/ci (`test_the_finished_pack_is_the_draft_plus_the_overlay`, `test_ams_2065…only_in_inc_15_1`, hai test PG). `secret-scan` các file đổi: CLEAN.

## Red-on-revert (đã hoàn tác sau mỗi lần; sha256 pack W2 khớp bản trước)

Cách: sửa trực tiếp `ams-w2-order-payment-investigation.json` (dump cùng định dạng, 1–2 dòng khác), chạy `test_s3_w2_golden.py -k inc_11_1` + `test_s3_w2_inc11.py`, trả lại file.

1. **Gỡ guard `go` của `s01b_order_facts`** — golden đỏ:
   ```
   ERROR: golden_config.pack_id 'ams-w2-order-payment-investigation': step 's01b_order_facts': degrade_when_skipped is meaningless without a `guard` — nothing would ever skip the step   (runner từ chối, rc 2)
   FAILED test_s3_w2_golden.py::test_the_golden_passes_every_r8_gate[wf_ams_inc_11_1-long_chau]
   FAILED test_s3_w2_golden.py::test_the_deliberately_broken_case_exits_non_zero[wf_ams_inc_11_1]
   ```
   Chứng minh hành vi (không phải chỉ lỗi cấu trúc): test trong file `test_the_golden_is_red_when_a_guard_or_the_comparison_is_reverted[_no_go_guard]` gỡ guard trong bộ nhớ và chạy golden: **exit 1, 7 ca đỏ** — `media_no_attachment_stops`, `media_only_pdf_and_xlsx_stops`, `media_lookalike_names_stop`, `media_then_monitor_then_code_one_reason_only`, `no_monitor_makes_no_aegis_call`, `no_ticket_code_makes_no_aegis_call`, `order_not_found_degrades` (mỗi ca `run.status` "succeeded" thay vì "degraded", `s01b` chạy thay vì skipped, `run.error` rỗng).
2. **Gỡ `actor_from` ở `s01a_get_vaccine_order_by_ticket`** — golden vẫn xanh (bộ chạy giả không mô hình danh tính; đã ghi nhận), test R-13 đỏ:
   ```
   FAILED test_s3_w2_inc11.py::test_r13_the_order_and_the_payment_are_read_as_the_monitor_the_ticket_as_the_owner
   (+ test_r13_red_when_a_monitor_read_loses_its_actor[s01a…] đỏ vì đã mất sẵn `actor_from` — hệ quả của việc gỡ trong file)
   2 failed, 8 passed
   ```
3. **Gỡ `actor_from` ở `s02a_get_payment_history`** — cùng kết quả:
   ```
   FAILED test_s3_w2_inc11.py::test_r13_the_order_and_the_payment_are_read_as_the_monitor_the_ticket_as_the_owner
   2 failed, 8 passed
   ```
   (Test R-13 dùng chính `step_for_each.actor_sub_of` của engine trên phần tử mà lượt chạy thật tạo ra — `lookup[0]` / `pay_items[0]` — nên đỏ khi `actor_from` mất hoặc trỏ sai trường.)
4. **Đổi `>` thành `>=` trong biểu thức `over` của `s02b_payment_facts`** — golden đỏ ở đúng các ca biên:
   ```
   [score] ✗ equal_boundary_is_within_not_an_error: (lệch ở `money_text`/`run.error`/`check_id` của ca có số đợt = còn lại) 
   [score] ✗ within_and_calc_differs_from_remaining …   ✗ media_uppercase_jpg_runs …   ✗ media_only_mp4_runs …   ✗ rsa_remaining_absent_is_unknown_not_zero …
   FAILED test_s3_w2_golden.py::test_the_golden_passes_every_r8_gate[wf_ams_inc_11_1-long_chau]
   FAILED test_s3_w2_inc11.py::test_the_golden_is_red_when_a_guard_or_the_comparison_is_reverted[_greater_or_equal-red1]   (đỏ vì chính mutation trong file đã không còn dòng `>` để thay — xem ghi chú)
   ```
   Ghi chú: ba mutation trong `test_s3_w2_inc11.py` là mutation trong bộ nhớ nên **xanh ở trạng thái bình thường** (chúng khẳng định golden đỏ khi bị phá); khi tôi phá thêm trực tiếp file pack thì các test đó đỏ phụ vì tiền đề (guard/`>`) không còn. Bằng chứng chính là các dòng golden/R-13 ở trên.

## Lệch / lưu ý

- **Không có ca `within_remaining` thật sự "nhỏ hơn" (số đợt < còn lại phía cổng thanh toán) với `rem_match = yes`**: các đơn vac-order-read của Stage 1 đều có số đợt = còn lại RSA, nên "nằm trong" mà khớp còn lại RSA chỉ xảy ra ở đúng biên; số đợt nhỏ hơn còn lại cổng thanh toán rơi vào `remaining_mismatch` (ca `remaining_differs_between_rsa_and_payment`). Không sửa fixture `vac-order-read.json` (Stage 1). Hai ca `within_remaining` (1101, 1132) đều là biên, nên cùng bắt `>=`.
- **Bộ chạy golden giả không kiểm danh tính Monitor** (không có chỗ nào đọc `actor_from`); danh tính chỉ được ghim ở test R-13 (cấu trúc + `actor_sub_of` trên dữ liệu thật của lượt). Lane `pack_goldens` trên EKS mới kiểm được phiên SSO thật.
- `test_mcp_tool_contracts_doc` vẫn đỏ (Stage 4 sinh lại). `pack_goldens.json`, hướng dẫn test: Stage 4.
- Chưa chạy: pytest PG (`scripts/test-eks.sh`), lane EKS, aegis/Jira thật, rà G8 độc lập.

## Lệnh chạy lại

```
python -m pytest --noconftest -q -p no:cacheprovider -o addopts='' services/tests/test_s3_w2_golden.py services/tests/test_s3_w2_inc08_media.py services/tests/test_s3_w2_inc11.py services/tests/test_mcp_mock_catalog.py services/tests/test_mcp_catalog_aegis.py
~/.local/bin/ruff check services/tests/test_s3_w2_inc08_media.py services/tests/test_s3_w2_inc11.py
```
