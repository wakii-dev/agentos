# hr-12d-bhxh-increase-maternity-return — Stage 3 done (3 quyết định của user, 2026-11-03)

> Spec `docs/specs/hr-12d-bhxh-increase-maternity-return.html` (Changelog v6, Reviewer Log Pass 5) · nhánh
> `feat/1784-hr-12c-bhxh-increase-new-contract` · worktree `tmp/wt-1784` · không commit. Reads: `…-stage-2-done.md`.

## Quyết định và kết quả

| # | Quyết định | Kết quả |
|---|---|---|
| 1 | Câu lỗi ở BN của bước chung → "Không đọc được ngày hiệu lực" | ✅ Sửa một chỗ ở check `ngay_ky_dau_khong_doc_duoc` của fragment 12c và bản chép trong fragment 12d (bước chung vẫn bằng nhau, `assert_shared_steps_equal` xanh). Golden + test 12c/12d, spec 12c (bảng check), spec 12d, mô tả fragment 12d đã cập nhật. Grep lại: không còn câu cũ trong code/golden/pack/guide (user guide không nhắc câu này); chỉ còn trong các handoff cũ và đoạn Changelog/Pass dẫn lại câu cũ làm lịch sử. |
| 2 | Ngày hết thai sản không đọc được: giữ dòng, không dừng lượt | ⚠️ **DỪNG một phần, không sửa engine** (xem dưới). |
| 3 | Giữ tên "HR-12d - Tăng BHXH do nghỉ thai sản đi làm lại" | ✅ Spec 12d: R-7, `<title>`, `<h1>`, tiêu đề cột bảng "Khác với 12c", Autonomous Decisions (1). R-8 giữ nguyên (là câu người dùng nói). Changelog **v6** (v5 đã là bản implement, nên không ghi trùng v5), Pass 5 append-only. Spec 12c: Changelog v5. |

## Điểm 2: đã kiểm gì, vì sao dừng

Chạy thật `prepare_date_columns` với `column_formats {maternityEndDate: dd/MM/yyyy}`:

| Cột `maternityEndDate` | Kết quả |
|---|---|
| `["", null, ""]` (mọi dòng trống/null) | qua, ba giá trị thành NaT ⇒ X/AD trống, dòng giữ, BN có lý do. **Đã đúng như user muốn.** |
| `["31/10/2026", "x"]` (lẫn) | qua, dòng sai thành trống |
| `["2026-10-31", ""]` (mọi giá trị không trống đều sai định dạng) | **dừng**: `không giá trị nào đọc được theo định dạng ngày 'dd/MM/yyyy'` |

- Nguồn: `services/runtime/operations/_derive_dates.py::prepare_date_columns` (`ParseResult.all_failed`,
  `services/runtime/datetime_util.py`). Chỉ giá trị không trống mới tính; ô trống không bao giờ gây dừng.
- Là chặn "khai sai định dạng" (spec `derive-date-format` R-7) của `column_derive`, dùng chung mọi workflow.
- Không có tham số nào của `column_derive` ở tầng fragment để tắt (`params` chỉ đọc `column_formats` và `derivations`).
  Hàm `dt_*` bắt buộc cột đã khai định dạng (bỏ khai thì `MissingDateFormats`); `dt_of` chỉ nhận literal; không có hàm
  đọc ngày lỏng cho cột. Nên chỉ đổi được bằng cách đổi hành vi chung của engine ⇒ theo giới hạn, **không sửa**.
- Test "dừng ở s05x" (`test_a_column_with_no_readable_date_at_all_fails_the_run_loud`) giữ nguyên vì vẫn đúng thực
  trạng; docstring ghi rõ phạm vi. Không thể viết test "hành vi mới đỏ khi revert" vì hành vi mới chưa có.
- **Phương án nếu B muốn làm** (spec riêng, đụng mọi workflow): thêm tham số tùy chọn ở `column_derive`, ví dụ
  `on_unreadable: "null"` (mặc định giữ hành vi cũ). Khi bật, giá trị sai định dạng thành trống kể cả khi mọi giá trị đều
  sai; 12c/12d bật ở `s05x_variant`; kèm test engine (đỏ khi revert) và đổi test 12c/12d. Chưa làm.

## File đổi trong stage 3

- `packs/authoring/fragments/wf_hr_bhxh_increase_new_contract.json`, `…_maternity_return.json` (câu lỗi; mô tả fragment 12d)
- `packs/hr-h6-social-insurance.json` sinh lại bằng `_dwf_finish_support.finished_text` 2 lần, cùng sha256
  `6c5e27e4…b4c6` (bằng file ghi ra)
- `services/tests/fixtures/workflow_golden/wf_hr_bhxh_increase_{new_contract,maternity_return}.jsonl` (kỳ vọng BN)
- `services/tests/test_hr_bhxh_increase_pack.py`, `test_hr_bhxh_increase_maternity_pack.py`
- `docs/specs/hr-12c-…html`, `docs/specs/hr-12d-…html`; handoff này
- Docs MCP (`mcp-tool-contracts.html`, `mcp-requirements.*`): không ảnh hưởng (tool không đổi), không sinh lại; test doc xanh.

## Bằng chứng (offline, `--noconftest`, exit gate 11 file)

```
5 failed, 460 passed, 2 skipped, 18 errors
```

- FAILED chấp nhận (RAI chưa ký): `test_s2_h6_pack::test_the_pack_lints_clean_and_needs_only_the_rai_item_from_ci`,
  `test_s2c_tenant_scope::test_lint_reports_an_unscoped_ssc_step_of_a_shared_pack`.
- FAILED có sẵn trên HEAD sạch (`git archive HEAD`, chạy `test_s1d_finish.py`: đúng 3 đỏ này, 44 passed):
  `test_the_finished_packs_merge_the_overlay_into_the_checked_in_drafts`, `test_a_finished_pack_keeps_the_draft_structure`
  `[ams-w1-ticket-coordination]` và `[ams-w6-access-config-admin]` (pack AMS, không liên quan).
- ERROR 18: thiếu fixture `pg_conn`/`pg_store`/`self_hosted_llm` (3 ở s2a/s2_h6/s2c, 15 ở `test_mcp_catalog_aegis`).
- Golden 12c và 12d (trong test): `decision_strict == 1.0`, `evidence_rate == 1.0`; bản broken exit 1, `decision_strict 0.0`.
  6 test golden xanh.
- `scripts/secret-scan.sh` trên mọi file đổi/mới: BLOCK=0 WARN=0 CLEAN. `scripts/lint-guardrails.sh`: PASSED WITH WARNINGS
  (331 cảnh báo có sẵn), không BLOCK.

## Điểm còn mở

1. **Điểm 2 chưa làm** cho trường hợp mọi giá trị không trống đều sai định dạng (cần quyết định đổi engine, xem phương án).
2. BN của dòng ngày lỗi giờ có hai câu gần giống: "Không đọc được ngày hiệu lực (cột X); Không đọc được ngày hiệu lực" (hai
   check riêng bắn cùng lúc vì X = AD). Đúng chữ quyết định, nhưng trùng nghĩa; muốn một câu thì bỏ một check hoặc đổi câu của
   check cột X (cả 12c và 12d, vì bước chung). Chưa làm vì ngoài 3 quyết định.
3. Giữ từ stage 2: OQ-10 (X = +1), OQ-11 (CCCD 15 ký tự), 12a/12b chưa có mock 403, RAI 2.2-draft chưa ký, chưa chạy EKS.
