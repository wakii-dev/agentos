# ams-sr-09-1 — Stage 3 bước 1: đưa phần việc SR-09.1 lên origin/ci (#2757)

Chưa commit, chưa push. Mọi thay đổi vẫn nằm trong working tree của `tmp/wt-2757`.

## Base

- Trước: `9aeaa03b`. Sau: **`6c62eaafd`** (origin/ci, hơn base cũ 147 commit).
- Cách làm: `git stash push --include-untracked -m sr091` → `git rebase origin/ci` (nhánh không có commit riêng nên HEAD chỉ dời sang 6c62eaafd) → `git stash pop` (có xung đột, git giữ lại stash `stash@{0}: sr091` làm bản dự phòng thứ hai) → gỡ xung đột bằng tay.
- Bản sao lưu (đừng xoá): `d:\Work\agentos\tmp\sr091-backup-20261208-084136\`. Gồm `patch.diff` (`git diff 9aeaa03b`), `untracked\` (15/15 tệp) và `modified\` (69/69 tệp đã sửa, giữ nguyên đường dẫn).

## Xung đột và cách gỡ

| Tệp | Cách gỡ |
|---|---|
| `packs/ams-w1-ticket-coordination.json` + overlay `authoring/` | Lấy nguyên bản của origin/ci. Chỉ áp lại dữ liệu SR-09.1 bằng script: `ams_required_fields` thay 4 dòng cũ bằng 5 dòng mới (system, inside_code, email, job_title, purpose). `ams_use_case_keywords` thay 4 dòng SR-09.1 cũ bằng 5 dòng mới, đặt ở vị trí của dòng đầu cũ. `ams_use_case_fields` thêm 3 dòng (TADS, FADS, VADS). Thêm dòng PL `8.ICT - Hệ thống khác` của FADS vào `ams_assignee_by_pl` (assignee rỗng), `ams_pl_tenant` và `ams_pl_chain`; origin/ci chưa có các dòng này. Thêm `_comment` mới ghi version trên ci. Không đổi bước nào. |
| `infra/eks/mcp-mocks.yaml` | Giữ cả hai bên: mock `vac-injection-history-read` của ci, cộng thêm 4 khối của `iam-catalog` / `iam-user-access` (Deployment + Service). Dòng comment liệt kê server có cả hai. |
| `docs/specs/_tools/dwf_catalog_lc_reads.py`, `dwf_server_notes.py` | Giữ dòng `vac-injection-history-read` của ci, thêm hai dòng IAM. |
| ~50 `services/tests/test_*.py` (version literal) | Lấy bản của ci, rồi đổi literal mà ci đang dùng sang giá trị mới (xem bảng version). Ở ba tệp có thêm sửa nội dung (`test_s1_w1_pack.py`, `test_s1_w1_02_pic_evidence.py`, `test_ams_2333_required_data.py`), áp lại đúng phần sửa của SR-09.1. |
| `test_mcp_mock_catalog.py` | Lấy bản ci, thêm `iam-catalog`, `iam-user-access`. |
| pack W6 + overlay | origin/ci đã sửa W6 (wf_ams_sr_17_1 1.7.3, `region_pick`). Lấy bản ci và chạy lại `tmp/sr091/splice.py` với `BASE = "origin/ci"`. Thay đổi của ci vẫn còn (6 lần `region_pick`). Fragment không đổi nên workflow SR-09.1 không đổi và không phải dựng lại golden. |

Ngoài vùng xung đột, có các test của ci phải sửa theo dữ liệu mới:
- `test_ams_2332`: số route chưa có dòng fields giảm từ 25 xuống 24 (SR-09.1 đã có dòng).
- `test_ams_2474`: thêm `(W6, wf_ams_sr_09_1, s06_handoff / s06r_handoff)` vào `REPLY_NOTE_HANDOFFS`.
- `test_ams_2579`, `2641`, `2756`, `2771`, `2774`, `2618_w1_group_route`: version literal.
- `test_ams_2757_sr091_pack.py`: `BASE = "6c62eaafd"`.
- `test_ams_2757_sr091_w1.py`: version mới.

## Version (origin/ci → nhánh)

| Mục | ci | Nhánh |
|---|---|---|
| wf_ams_w1_01 (pack + overlay) | 1.100.4 | **1.101.0** |
| wf_ams_w1_02 (pack + overlay; đọc ba bảng PL) | 1.61.0 | **1.61.1** |
| ams_required_fields | 1.14.0 | 1.15.0 |
| ams_use_case_keywords | 1.37.0 | 1.38.0 |
| ams_use_case_fields | 1.43.0 | 1.44.0 |
| ams_assignee_by_pl | 1.6.0 | 1.7.0 |
| ams_pl_tenant / ams_pl_chain | 1.1.0 | 1.2.0 |
| ams_use_case_routes | 1.20.0 | không đổi |
| W6: wf_ams_sr_09_1 2.0.0, wf_ams_sr_09_1_remind, ams_system_owners 1.0.0 | — | giữ như stage 2 |

## Kiểm tra

- `scripts/check_pack_versions.py --base origin/ci` chạy trên W1 pack + overlay, W6 pack + overlay, 2 fragment và `library-lc-iam.json`: **rc 0**.
- `scripts/pack_lint.py` W1: **OK (0 finding)**. W6: 1 finding `[rai] RAI record signed for pack_version '1.1.0', pack is '1.2.0'`. Finding này cũng có trên origin/ci (pack_version 1.2.0 là của ci).
- `tmp/sr091/runall.py`: chạy 4 tệp golden trên cả long_chau và fptshop. Main và remind ra exit 0 (strict 1.0). Hai tệp `_broken` ra exit 1 đúng như mong đợi.
- pytest (`--noconftest`, mỗi tệp một process, chạy song song 6–7): **67 tệp**. Gồm các tệp được yêu cầu, mọi tệp có version literal bị đổi, và `test_ams_2618_*` / `2756` / `2641` / `2771` / `2774`. Kết quả cuối: xanh, trừ các test dưới đây. Mỗi test này đã được chứng minh **cũng đỏ trên origin/ci 6c62eaafd sạch**, chạy trong worktree tạm `tmp/wt-ci-6c62` (đã gỡ):
  - `test_ams_2126_sr231_pack.py::test_w1_sr231_golden_passes_offline`, `::test_d9_the_goldens_pin_the_finish_sentence_of_each_workflow`
  - `test_ams_2389_inc022_w1_routing.py::test_w1_01_does_not_hand_off_to_inc022_when_tested` (`jira_get_issue` 2 lần so với 1 mong đợi)
  - `test_ams_2393_uc_unassigned.py::test_all_three_conclusion_tables_are_enumerated` (`ams_w4_inc_18_1_conclusions`)
  - `test_ams_2474_comment_one_conclusion.py::test_every_reply_and_note_handoff_into_w1_02_is_covered_here` (sau khi sửa, chỉ còn mục của ci `wf_ams_sr_14_1 s02e_handoff`), `::test_the_fixed_use_cases_are_republished_with_a_changelog[...inc_02_3-1.9.0]`
  - `test_ams_2587_w1_02_keep_assignee.py::test_mid_wait_monitor_change_drops_assignee_never_substitutes_m2[uc_unassigned-M1_to_empty]`
  - `test_ams_w1_access_confirmation.py::test_confirmation_feeds_the_existing_ask_back_and_writes_follow_one_approval`
  - `test_s1_w6_pack.py::test_the_pack_lints_clean_and_needs_only_the_rai_item_from_ci`, `test_s3_w6_pack.py::test_the_pack_lints_with_zero_findings` (finding RAI của ci)
  - ERROR do cần Postgres (`--noconftest`), cũng lỗi trên ci: `test_ams_2345_ticket_lock.py` (9), `test_ams_2333_table_owner_pg.py` (2), `test_s1_w6_pack.py::test_installs_in_both_tenants…`, `test_s3_w6_pack.py::test_installs_per_tenant…`. Cần chạy lại trên EKS (`scripts/test-eks.sh`).
- Số test pass của các tệp chính: `test_ams_2757_sr091_pack` 31, `test_ams_2757_sr091_w1` 77, `test_lc_iam_library_defs` 23, `test_s1_w1_pack` 34, `test_mcp_mock_catalog` 405, `test_mcp_conformance_checker` 240, `test_ams_2579_inc122_aegis` 81, `test_ams_2333_required_data` 83.
- Log: `tmp/sr091-par.log` (lượt 1), `tmp/sr091-par2.log` (lượt 2 sau khi sửa), `tmp/sr091-ci-*.log` (đối chứng trên ci).

## Còn lại

- `stash@{0}` (sr091) vẫn còn trong repo. Bản sao lưu nằm trong thư mục backup. Xoá stash khi đã chắc chắn.
- Chưa chạy: test cần PG trên EKS, E2E.

## Sửa sau review (2026-12-08)
- P0 từ khoá: none_of trên 5 dòng SR-09.1 (ams_use_case_keywords 1.38.0). tmp/rev_kw2.py + rev_kw3.py (không dấu): 747/744 câu ví dụ UC khác × 3 project, 0 đổi route; test mới trong test_ams_2757_sr091_w1.py.
- P2: hệ thống ngoài bảng owner ⇒ 2.4 «trưởng bộ phận hoặc owner hệ thống»; nhắc ⇒ «trưởng bộ phận». Golden +2 ca (main 32, remind 8), 4 file × 2 tenant đạt.
- Bỏ test git-show W1 (P2). splice.py BASE = HEAD.
- Test: test_ams_2757_sr091_w1 + _pack + test_s1_w1_pack 167 pass; pack_lint W1 0; check_pack_versions --base HEAD rc 0.
- origin/ci đã đi tiếp 18 commit (4e2f7c670), chạm 57 file của nhánh: rebase lại ngay trước khi mở MR.
