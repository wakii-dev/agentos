# hr-12f-bhxh-decrease-long-leave — Stage 2 done (agent B1: T-3, T-4, pack + docs MCP)

> Spec `docs/specs/hr-12f-bhxh-decrease-long-leave.html` · GitLab #2344. Chưa commit. Không đổi engine / op / skill. Docs hướng dẫn + RAI là việc của agent B2 (`…-stage-2b-done.md`).

## File đổi / mới

| File | Thay đổi |
|---|---|
| `services/runtime/workforce_seed/packs/authoring/fragments/wf_hr_12f.json` (mới) | `wf_hr_12f` 1.0.0 "HR-12f - Giảm BHXH nghỉ ốm / không lương", chỉ `long_chau`, trigger chat, form 2 cột; 17 bước (xem dưới); `tables` + `mcp_servers` giống hệt 12a–12e |
| `.../packs/authoring/hr-h6-social-insurance.json` | include `wf_hr_12f`, `pack_version` 1.5.0, ghi chú 2026-11-19, mô tả worker |
| `.../packs/hr-h6-social-insurance.json` | sinh lại bằng finisher, sha256 `ac2c7ee0d771287f9065655f6831614345a5a2c3840459843d3849e86c51795c` (diff chỉ thêm 12f + 1.5.0, không drift khác) |
| `services/tests/fixtures/workflow_golden/files/d02lt-decrease-long-leave-marked-template.xlsx` (mới) | mẫu marker GIẢ = mẫu 12a, bỏ marker AG (16 marker), tiêu đề dòng 1 đổi |
| `…/workflow_golden/wf_hr_12f.jsonl`, `wf_hr_12f_broken.jsonl` (mới) | 5 case (11/2026 12 dòng, 12/2026, 1/2027, 9/2026 = dòng mặc định, HR từ chối) + 1 case broken |
| `services/tests/test_hr_bhxh_long_leave_pack.py` (mới, 482 dòng) | 25 test |
| `test_hr_bhxh_decrease_pack.py`, `test_hr_bhxh_increase_maternity_pack.py`, `test_hr_bhxh_salary_adjust_pack.py`, `test_hr_bhxh_worker_consolidation.py`, `test_s2_h6_pack.py`, `test_s1d_finish.py` | hằng số: pack 1.5.0, include / workflow / allow_tools / effects / FRAGMENTS có 12f |
| `services/tests/fixtures/intent_golden/factory.jsonl`, `factory_scenario.json` | f-0233…f-0237 (`workflow:wf_hr_12f`) + f-0238 (12a), f-0239 (12b) là near-miss hai chiều; scenario thêm 12f rồi `intent_golden_run --refresh-factory-scenario` |
| `docs/integrations/mcp-tool-contracts.html`, `mcp-requirements.{html,xlsx}` | sinh lại (203 tool, 83 workflow) bằng `build_mcp_tool_contracts.py` + `build_mcp_requirements.py` |

Lệnh finish: không có CLI cho riêng H6 (cần workbook mẫu gitignored), nên dùng đúng hàm của `scripts/pack_from_template.py` (`finish` + `derive_dispatch` + `widen_contracts` + `check_markers` + `dump`) trên draft `packs/drafts/hr-h6-social-insurance.json` (script tạm ở scratchpad, không commit); sinh lại đúng bằng pack hiện có khi không đổi gì (so từng byte ở lần chạy cuối).

## Bước của wf_hr_12f

s01 `mcp_lc_inside_hr_get_long_leave_employees@1.0.0` (`run_month`, `run_year`) · s02m/s02j/s02t/s02b/s03/s04/s06b = 12a nguyên byte; s02a = 12a chỉ đổi nguồn · **s05k** `khoa_ky='1'` · **s05r_run_period** `table_lookup` với `reference: [{"khoa_ky":"1","run_month":"${run_month}","run_year":"${run_year}"}]` · **s05_derive** (Z=`ket_thuc_dong`=`dt_text(leaveFrom)`; AA=`den_thang`= tháng đệm 0 & '/' & năm; AB=`phuong_an` OF/KL/''; AD=`ngay_ky_qd`=Z; cột phụ `cccd_sai_do_dai`) · **s06_check** 9 lý do theo thứ tự R-7 · s06b · **s06c** đếm dòng lỗi · s07 (16 trường = 16 marker) · s08 marker sheet "Giảm BHXH", file `d02-lt-decrease-long-leave.xlsx` · s09 approval `hr.approver`, thẻ nêu `${run_month}/${run_year}`, số người, số dòng lỗi.

## Quyết định / hợp đồng

- **Kiểu ô tháng / năm: `integer`** (đã grep: `run_param_check.typed_run_inputs` ép số `integer`/`number`; UI `TypedRunField` dùng `<input type=number step=1>`; không có kiểu "month"). Tháng có `min: 1`, `max: 12` (finisher chấp nhận; nơi chặn thật là schema tool `minimum/maximum` ở mock/aegis). Spec nói "number" — đã chọn `integer` vì ô là số nguyên.
- **Đường 12e chạy được cho số nguyên**: runtime thay `${run_month}` trong bảng literal bằng số nguyên; tool nhận `month`/`year` kiểu integer (output gate của mock kiểm schema); 17/17 bước succeeded. Không phải dừng, không đổi engine.
- Boundary: khoá fixture `"month|year"`; một giá trị end to end qua golden: form (12, 2026) → mock `12|2026` → dòng `NV-MOCK-0721`, Z `01/12/2026`, AA `12/2026`; (1, 2027) → `NV-MOCK-0731`, Z `02/01/2027`, AA `01/2027`; (9, 2026) không có khoá ⇒ dòng mặc định, AA `09/2026`.
- AA đệm số 0 bằng `cell_text(run_month) if run_month >= 10` (không có hàm pad trong vocabulary).
- F-09 (CCCD đủ 12 số): cột phụ `cccd_sai_do_dai` = '1' khi độ dài chữ số ≠ 12 và ≠ 0; "Thiếu số CCCD" (trống/null) và "Số CCCD không đủ 12 số" loại trừ nhau. Chỉ đo độ dài, không kiểm ký tự số.
- **Ràng buộc PII fixture**: ban 9+ chữ số liền chỉ ở `test_mcp_mock_catalog` (mock), golden chỉ cấm SĐT/email (`PII_PATTERNS`); nhưng golden dùng mock server nên mọi dòng golden mang CCCD 7–8 số ⇒ **mọi dòng golden có "Số CCCD không đủ 12 số"**. Ca "CCCD đủ 12 số sạch" được dựng lúc chạy trong test (`test_a_twelve_digit_cccd_is_clean…`: patch `tools.mcp_mock.run_call`, đổi `idCardNumber` trên câu trả lời của mock; 12 số ⇒ AJ trống; 13 và 11 số ⇒ lỗi; thẻ duyệt đếm 11 dòng trên 12 người). Không có chuỗi 9+ số liền nào trong fixture.

## Số liệu

- Golden `wf_hr_12f`: 5 case, `decision_strict` 1.0, `evidence_rate` 1.0, `pii_hits` 0, `unapproved_writes` 0, exit 0. Broken: exit 1, strict 0.0.
- `test_hr_bhxh_long_leave_pack.py`: 25 passed (golden đi qua `_run`, fake engine, ops thật, mock thật).
- Bộ gate (17 file, `--noconftest -o addopts=''`): **669 passed, 3 skipped, 7 failed, 22 error**.
  - 22 error = thiếu fixture `pg_conn`/`pg_store`/`self_hosted_llm` (baseline, như 12e).
  - 7 failed, so với baseline sạch (worktree tại HEAD, `test_s1d_finish` + `test_mcp_requirements_doc` + `test_s2_h6_pack` chạy riêng): 4 `test_s1d_finish` (`merge_the_overlay`, `[ams-w1]`, `overlay_may_not_carry_structure[…3]`, `overlay_authors_how_a_generated_server_is_reached`) và `test_mcp_requirements_doc::test_no_deferred_tool_is_asked_for` (chuỗi `://` ở sheet Tools từ `jira-files-write`, không liên quan 12f) ĐỎ SẴN trên HEAD; `test_mcp_lc_inside_hr_shop_change::…field_for_field` đỏ sẵn (khoá ngày). Còn lại 1 đỏ có chủ đích: `test_s2_h6_pack::test_the_pack_lints_clean_and_needs_only_the_rai_item_from_ci` — RAI ký 1.4.0, pack 1.5.0 (A ký 1.5.0 là việc người, xanh sau đó).
  - Lưu ý: 3 test ams `test_s1d_finish` ở handoff 12e khác tên với 4 test đỏ baseline hôm nay (baseline thay đổi theo HEAD); so danh sách trên cùng HEAD, không so số.
- `pack_lint hr-h6-social-insurance.json`: 1 finding `[rai]` (đúng mong đợi).
- Finish 2 lần (và lần thứ ba sau mutation): cùng sha256 `ac2c7ee0…795c`.
- Mutation (phục hồi xong, sha khôi phục đúng): đổi `run_month < 10` → `< 9` ⇒ 2 test đỏ (golden, AA đệm số 0); đảo ODS⇒KL / OKL⇒OF ⇒ 3 test đỏ (golden, loại nghỉ, sheet điền).
- `scripts/secret-scan.sh` trên mọi file đổi/mới: BLOCK 0, WARN 0, INFO 1 (số trong test, whitelist) — CLEAN.
- Test catalog + `test_mcp_tool_contracts_doc`: 11/12 xanh trong cặp doc (1 đỏ baseline nói trên).

## Chưa kiểm / lưu ý

- Tháng không có dòng (ví dụ 2/2026, `totalEmployee 0`): run **failed ở s08** (generic fill từ chối bảng rỗng: "ô đánh dấu không có cột dữ liệu"), không file, không thẻ duyệt — fail-loud nhưng thông báo là của engine, không riêng 12f. Test `test_a_month_without_rows_fails_loud…` ghim hành vi này. Nếu B muốn "tháng không có ai ⇒ kết thúc sạch với file rỗng / thẻ duyệt nêu 0 người" thì là việc ở tier generic (fill / `template_report_fill`), ngoài phạm vi 12f; chưa có issue.
- Intent golden: chỉ thêm fixture + scenario, kiểm cấu trúc offline (`test_intent_router_golden` 2 error PG, còn lại xanh); chưa chạy router thật trên model (cần PG + H100).
- `min`/`max` của ô tháng: finisher chấp nhận nhưng chưa kiểm UI Portal có thực thi (typed_run_inputs chỉ ép số, không đọc min/max); chặn thật là schema tool.
- Aegis route chưa có (T-0 ngoài); nhãn `getLongLeaveEmployees`, `month`, `year` theo stage 1.
