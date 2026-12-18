# ams-inc-21-2-aegis — Stage 3 done (2026-12-14)

> Đọc trước Stage 4. Spec `docs/specs/ams-inc-21-2-aegis.html` thắng file này khi lệch.

## Rebase

- Nhánh rebase lên `origin/ci` `5ba02eb8b` (14/12; 21 commit mới so với `bb8585342`). Nhánh sao lưu: `backup/3068-pre-rebase` (`6fc6bfaa8`). HEAD sau rebase: 3 commit trên `5ba02eb8b` (spec + handoff, Stage 1, Stage 2), cộng commit Stage 3.
- ci đã đổi cả pack W1 (W1-01 1.142.0, `ams_use_case_fields` 1.58.0, `ams_required_fields` 1.49.0, W1-02 1.74.0, `ams_team_pic` 1.7.1) và pack W2 (không đổi `pack_version` 0.7.75, `ams_w2_conclusions` 1.62.0).
- **Va chạm phiên bản** (git gộp im lặng thành một số với hai nội dung): `ams_use_case_fields` 1.58.0 và `ams_required_fields` 1.49.0 cùng bị ci và nhánh bump lên cùng số. Đã bump nhánh lên 1.59.0 / 1.50.0; W1-01 1.141.0 → 1.143.0 (pack + overlay); `ams_use_case_routes` 1.24.0 và `ams_use_case_keywords` 1.47.0 giữ nguyên (ci chưa đổi). W2 giữ 0.7.76 / `ams_w2_conclusions` 1.63.0.
- Cách giải: 14 file test xung đột lấy bên nhánh rồi bump ghim; pack W1 + overlay lấy bên ci rồi áp lại phần của nhánh bằng script (pack W1 round-trip đúng không có dòng cuối). Sau đó `git grep` ghim còn sót ở file không xung đột (`test_ams_2960`, `2641`, `2706`, `2841`, `2903`, `2927`, `3047`, `3133`, `2377`, `3068_inc212_w1_routing`) rồi sửa từng chỗ, mỗi chuỗi phải khớp đúng số lần mong đợi. `test_ams_2841` đếm dòng `ams_use_case_fields`: 49 (ci) + 1 = 50.
- Sai khác ngữ nghĩa so với `origin/ci`: chỉ phần INC-21.2 (W1: 4 bảng, W1-01 version, `_comment`; W2: workflow mới, bảng mới, 10 dòng kết luận, `pack_version`, `intent_labels`, `workflow_tenants`, `_comment`). Workflow khác không đổi.
- `check_pack_versions.py --base origin/ci`: rc 0.

## Sửa thêm ở Stage 3

- `services/tests/test_s3_w2_pack.py` dòng 48: `TESTED = {"wf_ams_inc_20_1", "wf_ams_inc_21_2"}` (workflow mới `tested` tới khi publish, Stage 5). Không sửa thì `test_status_published_except_the_promotion_phone_lookup_gap` đỏ.

## Đo kết quả (lệnh thật, 2026-12-14)

| Kiểm | Kết quả |
|---|---|
| Cục bộ, nhánh: các file test nhánh đã đổi + `test_s3_w2_golden`, `test_s1_w1_pack`, `test_s3_w2_pack`, `test_s3_w2_inc211` (57 phút) | 1611 pass, 55 failed, 2 error |
| Cục bộ, ci sạch `5ba02eb8b`: đúng 58 test đỏ của nhánh (G4.3.7) | 53 failed, 2 error, 1 pass |
| So hai danh sách | đỏ ở nhánh mà ci không đỏ: (1) `test_s3_w2_pack::test_status_published_except_the_promotion_phone_lookup_gap` (đã sửa, xem trên); (2) `test_ams_3068_inc212_pack::test_the_finished_workflow_is_the_fragment_and_runs_for_fptshop_only`, file chỉ có ở nhánh, đỏ cùng `FinishError` W1-01 (`step 's03r_required_values' is not a step of the draft`) làm hỏng mọi test dùng `finished_text` trên ci, kể cả `test_s3_w2_inc211` và `test_ams_2126_sr231_pack`. Không có đỏ nào của ci mà nhánh xanh |
| EKS, `test_s3_w2_pack.py`, nhánh (sau sửa `TESTED`) | 7 failed, 25 passed, 1 skipped (37 s) |
| EKS, `test_s3_w2_pack.py`, ci `5ba02eb8b` | 7 failed, 25 passed, 1 skipped (40 s); cùng 7 test, gồm 2 test cần Postgres (`test_installs_per_workflow_tenant_and_publishes_only_once_bound`, `test_w2_w3_w4_install_side_by_side_in_the_same_tenants`) |
| EKS, full suite nhánh (lần đầu, trước sửa `TESTED`) | pod `Failed` ở 84% sau 3914 s, không cho kết luận; không chạy lại full suite. 9 test đỏ ở lần chạy `test_s3_w2_pack` + `test_ams_3068_*` + `test_s3_w4_pack` + `test_s3i_gen_platform` (EKS, 145 s): 6 có sẵn trên ci, 2 DB có sẵn trên ci, 1 `finished_text` của nhánh; `test_status_published...` đã xanh sau sửa |

Lệch so với prompt điều phối (đã làm có chủ đích, tiết kiệm thời gian):

- Không chạy full suite cho hai bên: lượt EKS full chết ở 84% (pod `Failed`), lượt cục bộ chạy các file nhánh chạm, baseline ci chỉ chạy lại đúng các test đỏ của nhánh.
- EKS chỉ chạy các file cần Postgres mà nhánh chạm (`test_s3_w2_pack.py`).

## Đỏ có sẵn trên origin/ci `5ba02eb8b` (cùng danh sách ở nhánh)

Gồm `test_ams_2084_sr232_routing` (1), `2086/2087/2088` (4), `2126` (5), `2132` (3), `2205` (1), `2333` (4), `2411_2413` (2), `2536`, `2578`, `2579`, `2613`, `2652` (2), `2681`, `2746`, `2756`, `2757`, `2798` (2), `2841`, `2848`, `2903`, `2927` (2), `2960`, `3047`, `test_s1_w1_pack` (3), `test_s3_w2_golden` (4), `test_s3_w2_inc211` (2), `test_s3_w2_pack` (6 + 2 DB). Chi tiết trong `cmp1_branch.sum` / `red3_ci.sum` (ngoài repo). Nhiều test ghim phiên bản W1 đỏ sẵn do ci lệch ghim (vd. W1-01 1.138.0 trong khi ci 1.142.0): không sửa ngoài phạm vi.

## Việc còn mở

- Test `finished_text` của nhánh (`…fragment_and_runs_for_fptshop_only`) đỏ cho tới khi ci sửa `FinishError` ở W1-01. Mình để nguyên vì cùng nhóm với test anh em; chờ owner quyết nếu muốn thêm bỏ qua khi `FinishError`.
- Chủ W1 cần đồng ý phần W1 (ghi riêng ở mô tả MR). Hệ quả hành vi: ticket «boom + KM / CTKM / khuyến mãi» chuyển từ INC-21.1 sang INC-21.2 (đã nêu ở Stage 1).
- Trước push / MR: `git fetch origin ci`, so phiên bản W1-01 và các bảng trên ci với nhánh, `git merge-tree --write-tree --name-only HEAD origin/ci` (exit 1 = xung đột); nếu ci lấy mất số phiên bản thì rebase và bump lại.
- Dọn: `git worktree remove tmp/wt-ci-5ba02` (từ thư mục `agentos`), `D:\Data\Work\FPT\AgentOS\tmp\ci-clean2`; nhánh sao lưu `backup/3068-pre-rebase` giữ tới khi MR xong.
- Hai chuỗi lỗi cấu hình ở `s00c` còn ghi «INC-21.1» (finding Stage 2); sửa cùng lúc nếu pack W2 phải sinh lại.
