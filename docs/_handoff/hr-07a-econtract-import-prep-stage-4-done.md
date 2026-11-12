# hr-07a-econtract-import-prep — Stage 4 done (T-8 senior review + scan)

> Spec: `docs/specs/hr-07a-econtract-import-prep.html` (Reviewer Log Pass 9). Trước: `…-stage-3-done.md`.
> Jira AIN-1513 · GitLab #1997 · nhánh `feat/1997-hr-07a-econtract-import-prep`, HEAD 9d9122a9. **Chưa commit.**
> Báo cáo: `.superpowers/sdd/hr-07a-econtract-import-prep/final-review-report.md` (review toàn nhánh) và `final-fix-report.md` (vòng sửa sau review).

## Kết quả review
- Review toàn nhánh: 24 finding. P1 2/2 đã vá; P2 7, P3 14 (vá phần an toàn trong phạm vi; còn lại → B hoặc issue nợ). Re-review các bản vá: đạt.
- Vòng sửa sau review (re-review: đạt):
  - **AD-16**: cột "Chặn khi đã có 2 HĐ liên tiếp" phải đúng Có / Không. Trước đây "có", "Có " hay ô trống để lọt người đã có 2 HĐ liên tiếp mà không báo.
  - **AD-17**: Mã NV có khoảng trắng thừa ⇒ E-FILE. Trước đây "NV01" và "NV01 " cùng nối một nhân viên, ra 2 HĐ.
  - **AD-18**: mẫu không có nhân viên thì không ra file (R-8), dùng `guard` có sẵn; lượt vẫn succeeded.
  - **AD-19**: cặp chặn 2 HĐ mà Inside không trả cờ ⇒ loại.
  - **AD-20**: Khối trống ⇒ V4 cho mẫu có level; Trạng thái trống có lý do riêng.
  - `dt_add_months`: tháng NaN / `pd.NA` ⇒ null, nhận số nguyên numpy. `uploaded_table_intake`: ô NaT / `pd.NA` không tính là khoá (chỉ đổi ca báo trùng sai, cả 1.1.0).
  - Playwright kiểm nhãn cột 2 bảng; test thiếu cột ở file quy đổi (R-4).
- Mỗi bản sửa lỗi có test đỏ-khi-gỡ. Vẫn 33 bước; golden không đổi: 10 Bị loại / 2 Cảnh báo / 8 hợp lệ / 5 file.
- Pack: sha256 `870d10f5ce25b6292d59472d30af13ca64946b20543af19573959ac8ad0bb009`; sinh lại 2 lần như nhau. MCP docs không đổi.

## Gates — kết quả thật
- pytest offline, 26 module (danh sách trong stage-3-done): **chỉ 6 test đỏ có sẵn trên HEAD**. Lần chạy đầy đủ cuối của orchestrator trước vòng sửa sau review: 799 passed. Vòng sửa: các module liên quan cho 163 passed, chỉ baseline đỏ. Re-review: 65 passed, 1 skipped.
- `pack_lint`: chỉ `[rai]` (chờ A ký 1.1.0). `check_pack_versions --base origin/ci` rc 0. `legacy_name_gate` rc 0. `lint-guardrails.sh`: 0 cảnh báo trên file của nhánh.
- `secret-scan.sh` trên mọi file đổi / mới: CLEAN.
- Dò dữ liệu thật: mọi file đổi / mới của nhánh (kể cả xlsx) so với tên, email, mã PS, số dài trong file quy đổi thật của BU ⇒ **0 trùng**. Đã so 49 giá trị, 69 file, không in giá trị ra.
- Không thêm thư viện (requirements, package.json, lockfile không đổi). Context7: không cần.
- **CHƯA chạy:** bộ PG (`scripts/test-eks.sh`) vì thiếu kubeconfig EKS trên máy này. E2E T-9 cần EKS và tài khoản (OQ-T15).

## Cho B
- Duyệt hoặc bỏ AD-16 … AD-20 (đều theo hướng an toàn: dừng / loại dòng thay vì ra kết quả sai không báo).
- Các OQ đang mở: OQ-T14 … OQ-T20. A ký RAI 1.1.0.
- 5 cột đề nghị thêm vào sheet HĐ đang là cột bắt buộc, chờ BU trả lời (T-0).
- Sửa ô NaT trong khoá áp cho cả `uploaded_table_intake@1.1.0` đã publish. Chỉ ca báo trùng sai thay đổi.
- Issue nợ cần mở trên GitLab (ledger đóng từ 2026-10-30): danh sách trong `final-review-report.md` §Findings (debt) và ledger, gồm:
  - kiểm trùng của intake so khoá khác cách phép nối so (F9);
  - `_conditions.col_ref` trim tên cột;
  - Inside `data: []` cho lỗi khó hiểu;
  - một trường ngày sai toàn bộ làm dừng cả lượt;
  - `pd.Period` qua `jsonsafe_outputs` thành `{}`;
  - guard chứa nguyên một dòng bị giới hạn 4000 ký tự (pack ams-log-trace);
  - gợi ý provenance của `wf_readiness`;
  - generator `_sample()` minItems; pin `test_project_role_groups.py:131`;
  - tiêu đề thẻ xác nhận Cowork bị viết thường; đường run chưa hiện `trimmed_rows`;
  - các test đỏ có sẵn trên HEAD.

## Stage 5 (chưa làm được ở máy này)
1. Có kubeconfig EKS dev ⇒ chạy bộ PG `DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash scripts/test-eks.sh <module Stage 1–3> -n 4`, so với baseline `ci`.
2. T-9:
   - deploy api + worker, restart mock MCP;
   - lưu 6 file giả (AD-12: owner / admin);
   - chạy lane `hr_07a` (Playwright + `hr_07a_cowork_e2e.py`) với tài khoản OQ-T15;
   - thêm một ca 1 dòng để thấy bước điền được bỏ qua trên engine thật (AD-18 mới kiểm trên fake engine);
   - B chạy một lần trên Cowork thật và một lần trên Portal.
3. T-10: B test xong ⇒ commit (ghi "#1997", "AIN-1513") ⇒ MR vào `ci` khi B bảo push. `factory.jsonl` và `factory_scenario.json` phải vào cùng commit.
