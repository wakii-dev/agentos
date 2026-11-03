# hr-12d-bhxh-increase-maternity-return — Stage 2 done (fragment, pack, golden, test, docs, review)

> Spec `docs/specs/hr-12d-bhxh-increase-maternity-return.html` (v4) · GitLab #1785 · nhánh
> `feat/1784-hr-12c-bhxh-increase-new-contract` · worktree `tmp/wt-1784` · không commit.
> Reads: `…-stage-1-done.md`.

## File đổi / mới

| File | Thay đổi |
|---|---|
| `packs/authoring/fragments/wf_hr_bhxh_increase_maternity_return.json` | MỚI. Workflow 1.0.0 "HR-12d - Tăng BHXH do nghỉ thai sản đi làm lại", 14 bước. Sinh từ fragment 12c: chỉ đổi `s01_list_maternity_return` (skill `mcp_lc_inside_hr_get_maternity_end_employees@1.0.0`, from/to nguyên) và `s05x_variant`, cộng chữ riêng (tên, mô tả, nhãn ngày, tên file `d02-lt-increase-maternity-return.xlsx`, tóm tắt s09, intent, `health_data`). |
| `packs/authoring/hr-h6-social-insurance.json` | include 12d; `pack_version` 1.3.0; mô tả worker; ghi chú; `wf_hr_12` thêm 1 câu phủ định chiều đi làm lại |
| `packs/hr-h6-social-insurance.json` | sinh lại bằng finish offline (`_dwf_finish_support.finished_text`), 2 lần, cùng sha256 `0fe63228…c9e9f5`; bằng file đã ship |
| `services/tests/fixtures/workflow_golden/wf_hr_bhxh_increase_maternity_return{,_broken}.jsonl` | MỚI. 6 ca (kỳ 10 có 12 dòng, 30/11→01/12, 31/12→01/01/2027, kỳ 01/01/2027, ca biên nhuận/đảo ngày, HR từ chối) + 1 ca broken |
| `services/tests/test_hr_bhxh_increase_maternity_pack.py` | MỚI, 419 dòng, 21 test |
| `services/tests/test_hr_bhxh_decrease_pack.py` | hằng số: pack 1.3.0, include/tenant của 12d, `allow_tools` + `effects` có tool mới (769 dòng) |
| `services/tests/test_s2_h6_pack.py`, `test_s1d_finish.py` | tập fragment của H6 thêm 12d |
| `docs/guide/user-guide.html`, `agentops-user-guide.html` | đoạn HR-12d (VN/EN) cạnh 12c; nút lịch áp cho 12a–12d |
| `docs/governance/rai/hr-h6-social-insurance.json` | `data_classes` thêm 12d; revision `2.2-draft` CHƯA KÝ cho pack 1.3.0 |
| `docs/specs/hr-12d-bhxh-increase-maternity-return.html` | Changelog v5, Tasks, Autonomous Decisions, Reviewer Log Pass 4 |

## Hợp đồng ranh giới 12c ↔ 12d

- `assert_shared_steps_equal(def12d, "s01_list_maternity_return")` xanh: 12 bước chung giống hệt 12c.
- `s05x_variant` của 12d (5 cột, đúng thứ tự `VARIANT_COLUMNS`): `hieu_luc_tu_ngay` và `ngay_ky_qd` =
  `dt_text(dt_add_days(maternityEndDate, 1), 'dd/MM/yyyy')` (`column_formats {maternityEndDate: dd/MM/yyyy}`), `phuong_an`
  như 12c, `chua_co_so` = `null`, `bat_buoc_so_so_bhxh` = `true`. Không còn `contractSignDate` ở 12d.
- Cột `ngay_ky_qd` trống (ngày lỗi) vẫn kích hoạt check chung `ngay_ky_dau_khong_doc_duoc` của 12c: xem "Điểm còn mở".

## Bug / phát hiện trong stage (G4.3)

- Failure: ca golden chỉ có ngày `""` / `2026-10-31` ⇒ run failed ở `s05x_variant`.
- Root: `column_derive` với `column_formats` dừng cả lượt khi KHÔNG giá trị nào của cột đọc được
  (`OperationError … không giá trị nào đọc được theo định dạng ngày 'dd/MM/yyyy'`). Là hành vi fail-loud có sẵn, dùng
  chung với 12a/12c.
- Xử lý: không sửa op. Golden kỳ 10 trộn dòng ngày lỗi với dòng ngày đọc được (đúng R-6: dòng giữ lại, X/AD trống,
  lý do ở BN); ca cả cột lỗi thành test riêng `test_a_column_with_no_readable_date_at_all_fails_the_run_loud`.

## Bằng chứng (offline, `--noconftest`)

Exit gate (9 file):

```
2 failed, 396 passed, 1 skipped, 3 errors
```

- FAILED (chấp nhận, đòi RAI đã ký): `test_s2_h6_pack::test_the_pack_lints_clean_and_needs_only_the_rai_item_from_ci`,
  `test_s2c_tenant_scope::test_lint_reports_an_unscoped_ssc_step_of_a_shared_pack` (cả hai chỉ còn mục `rai`).
- ERROR (thiếu fixture, không phải do nhánh): `test_s2a_library_defs::…published_in_both_tenants`,
  `test_s2_h6_pack::test_installs_where_scoped_and_publishes_only_once_bound`,
  `test_s2c_tenant_scope::test_each_tenant_instance_polls_only_its_company`.
- Từng file: maternity 21 passed · increase (12c) 34 passed · decrease (12a) 31 passed · decrease_maternity (12b) 11 passed ·
  `test_mcp_mock_catalog` 246 passed · `test_mcp_tool_contracts_doc` 4 passed.
- Rộng hơn (`test_mcp_catalog_aegis` + `test_s1d_finish`): 3 failed + 15 errors; 3 failed là baseline (xem dưới), errors là fixture PG.
- So với HEAD sạch (`git archive HEAD`, chạy `test_s1d_finish`, `test_wl_gen`, `test_dwf_pack_from_template`,
  `test_gov_rai_records`): đúng 9 đỏ giống hệt trước và sau thay đổi ⇒ không đỏ mới.
- Golden 12d (fake engine, long_chau): exit 0, `decision_strict 1.0`, `evidence_rate 1.0`, `unapproved_writes 0`, `pii_hits 0`.
  Bản broken: exit 1, `decision_strict 0.0`.
- Đảo ngược có chủ đích: bỏ `+1` ở X ⇒ 4 test đỏ; `bat_buoc_so_so_bhxh` = false ⇒ 5 test đỏ. Pack khôi phục (sha khớp).
- `scripts/lint-guardrails.sh` (cả repo): PASSED WITH WARNINGS (331 cảnh báo có sẵn), không BLOCK; File Size PASS.
  Budget: `dwf_catalog.py` 500, `test_mcp_catalog_aegis.py` 800, `test_hr_bhxh_decrease_pack.py` 769, test mới 419.
- `scripts/secret-scan.sh` trên mọi file đổi/mới (và chuỗi trong xlsx): BLOCK 0, WARN 0, CLEAN. Spec chứa mẫu response
  Inside toàn số 0 (`000000000000XXX`, `0000000000`) do người dùng cung cấp, không phải PII.

## Senior review (G8), 2026-11-03

Reviewer độc lập (sub-agent) đọc spec, mọi file đổi, chạy lại test, đối chiếu aegis `a435a8a6`:
0 P0, 0 P1. Bảng phạm vi R-1…R-12 đều ✅ offline.
- P2: câu "Không đọc được ngày ký HĐLĐ đầu tiên" hiện ở 12d (xem dưới) — để B.
- P2: assert wire của test catalog yếu hơn bản cũ (`len(wire) == len(real)+1`) ⇒ ĐÃ SỬA: so từng tool + đúng một tool thừa
  là `getMaternityEndEmployees` (pin nguyên văn ở test 12d); file vẫn 800 dòng.
- P3: gộp dòng ở `dwf_catalog.py` (cần để giữ 500 dòng); golden lẫn `9000000.0` / `9000000` (so số học, không ảnh hưởng).
- Spec trỏ tới handoff chưa có ⇒ đã tạo ba file handoff này.

## Điểm còn mở (không tự quyết)

1. OQ-10: `maternityEndDate` có phải ngày nghỉ cuối (X = +1)? Cần một lượt gọi thật trên CI (T-0). Nếu là ngày đi làm lại: bỏ
   `dt_add_days` ở X, AD và cập nhật golden.
2. OQ-11: CCCD 15 ký tự (áp 12c và 12d).
3. Check chung của 12c `ngay_ky_dau_khong_doc_duoc` ("Không đọc được ngày ký HĐLĐ đầu tiên") cũng bắn ở 12d vì AD = X; BN
   của dòng ngày lỗi có hai lý do (test pin thực trạng). Sửa = đổi câu trung tính ở bước chung 12c (sửa golden + test 12c);
   B quyết, vì spec cấm sửa riêng một bên.
4. Lượt chạy dừng cả khi chỉ có dòng ngày lỗi (không còn ngày đọc được nào): hành vi `column_derive` dùng chung. B quyết
   có cần "degrade to resolvable" (giữ dòng, X trống) hay không.
5. 12a/12b chưa có mock `__forbidden__` + test 403 như 12c/12d.
6. RAI: bản 2.2-draft chưa ký (`pack_lint [rai]` đỏ có chủ đích tới khi A ký 1.3.0).
7. Tên workflow: theo yêu cầu giao việc ("…nghỉ thai sản đi làm lại"); spec R-7 ghi "…đi làm lại sau thai sản".

## Chưa chạy (không có quyền EKS trên máy này)

```bash
DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash scripts/test-eks.sh \
  services/tests/test_hr_bhxh_increase_maternity_pack.py services/tests/test_hr_bhxh_increase_pack.py \
  services/tests/test_hr_bhxh_decrease_pack.py services/tests/test_hr_bhxh_decrease_maternity_pack.py \
  services/tests/test_s2a_library_defs.py services/tests/test_mcp_catalog_aegis.py \
  services/tests/test_s2_h6_pack.py services/tests/test_s2c_tenant_scope.py -n 4
./scripts/deploy-fast.sh api worker
kubectl --context eks-agentos-dev -n agentos rollout restart deployment/mcp-mock-lc-inside-hr
# refresh danh mục MCP lc-inside-hr (thao tác quản trị, hỏi trước), lưu mẫu "Tăng BHXH" + mapping cho 12d ở long_chau
python -m services.runtime.ai.eval.workflow_golden_run \
  --golden services/tests/fixtures/workflow_golden/wf_hr_bhxh_increase_maternity_return.jsonl \
  --out tmp/golden/hr12d --tenant long_chau
bash scripts/e2e-local.sh --quick
```

Còn lại cho T-0 / T-6: gọi thật `getMaternityEndEmployees` với token HR (OQ-10), chạy một kỳ qua ingress, kiểm 403 với
người không có quyền HR, HR duyệt file mẫu.
