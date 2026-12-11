# pack-sync-skip-older — Stage 1 done (T-1..T-4)

> Spec: `docs/specs/pack-sync-skip-older.html` · GitLab #3050 · nhánh `fix/3050-pack-sync-skip-older` (gốc `bc1eeeb42`) · 2026-12-11
> Chưa commit, chưa push, chưa deploy. T-5 (kiểm trên CI) và T-6 (review, scan, commit) là stage 2.

## Files changed

| File | Thay đổi |
|---|---|
| `services/runtime/workforce_seed/workflow_seed.py` (mới, 171 dòng) | `_seed_workflow`, `_newer_current` chuyển nguyên từ `loader.py` + nhánh `on_older='skip'` + `_current_version` |
| `services/runtime/workforce_seed/loader.py` (500 → 391) | `seed_worker_pack(..., on_older="refuse")`, `_seed_instance(..., on_older)`, khóa `skipped` trong tóm tắt, docstring đầu file; import lại `_seed_workflow`, `_newer_current`, `_seed_usage_strategies` |
| `services/runtime/workforce_seed/pack_tables.py` (299 → 327) | `ON_OLDER_REFUSE/ON_OLDER_SKIP/ON_OLDER`, `skipped_item`, `install_tables(..., on_older=, skipped=)`, `_install` |
| `services/runtime/workforce_seed/pack_sync.py` (483 → 496) | `_install` truyền `skip` cho pack nhân viên số; `_sync_worker` trả thêm danh sách bỏ qua; `_finish(..., skipped=)` |
| `services/runtime/workforce_seed/pack_sync_db.py` (103 → 145) | `record(..., skipped=)`, `skipped_items`, `skipped_detail`, `count_skipped` |
| `services/runtime/factory_metrics.py` (143 → 164) | counter + `record_pack_sync_skipped` |
| `services/tests/test_pack_sync_skip_older_pg.py` (mới, 13 test) | #2724, #3040, bảng (R-2), `edit_roles` vẫn raise, hàng trùng số cao hơn bản đang chạy (F-3), câu mẫu của pack (AD-6), sync hai lần + nâng số (R-5), cài tay (R-4), hợp đồng tóm tắt, gộp nhiều tenant (reviewer) |
| `docs/specs/pack-sync-skip-older.html` | Changelog, Autonomous Decisions AD-1..AD-13, ghi chú G4.3, §Tasks T-1..T-4 |
| `docs/specs/pack-sync-after-deploy.html` | một dòng Changelog trỏ sang spec này |

Không có file nào ngoài danh sách của execution prompt, trừ `workflow_seed.py` (module tách, spec §Design cho phép).

## Contract / shape

- `seed_worker_pack(store, pack, *, tenant_id=None, maintainer_sub=None, owner_sub=None, on_older="refuse")`.
  Giá trị khác `refuse` / `skip` ⇒ `ValueError` trước mọi câu ghi. Pack thư viện không dùng tham số này.
- `install_tables(store, conn, pack, tenant_id, error=PackTableError, *, on_older="refuse", skipped=None) -> list[str]`;
  bảng bị bỏ qua được nối vào `skipped`.
- Tóm tắt của mỗi instance có thêm `"skipped": [{"kind": "workflow"|"table", "id", "pack_version", "db_version"}]`
  (rỗng khi không có). Pack HO-shared: mỗi phần tử của `instances[]` mang danh sách riêng.
- Quy trình bị bỏ qua: không vào `published`, không vào `unpublished`, vẫn có trong `workflow_ids`; không có câu ghi nào
  vào `workflows`, `workflow_versions`, `mcp_usage_strategies`; không thử publish; không ghi câu mẫu của pack.
- `db_version`: quy trình = bản đang chạy khi nó cao hơn số của pack, còn lại là chính số trùng (không bao giờ thấp hơn số pack); bảng = version mới nhất của bảng trong tenant.
- Bảng bị bỏ qua trong hai trường hợp: version thấp hơn bản mới nhất và chưa từng cài; cùng version khác dòng.
  Cùng version, cùng dòng, khác `edit_roles` và "bảng thuộc pack khác" vẫn raise ở cả hai chế độ (AD-4 đã đảo sau review).
- `pack_sync`: trạng thái `synced`; `detail` = `bỏ qua (DB mới hơn): workflow wf_x pack 2.1.0 / DB 2.2.0; table t_y pack 1.0.5 / DB 1.1.0`
  (đứng sau câu "N quy trình ở tested" nếu có, cắt theo `_DETAIL_MAX`; thêm ` (tenant)` khi các mục thuộc từ hai tenant).
- Audit `pack.synced`: payload có thêm `skipped` = danh sách đầy đủ, mỗi mục thêm `tenant_id` (chỉ khi danh sách khác rỗng).
- Log: một dòng WARNING cho mỗi mục, logger `agentos.runtime.workforce_seed.pack_sync`.
- Metric: `agentos_pack_sync_items_skipped_total{pack,kind}`, `kind` ∈ `workflow`, `table`.

## Verification (chạy thật, 2026-12-11)

ECR: `aws --profile agentos-dev ecr get-authorization-token` ⇒ `AccessDeniedException` (#2982), nên không dùng được
`scripts/test-eks.sh`. Test chạy trong pod tạm `agentos-test-3050-skip-older` (ns `agentos-test`, context `eks-agentos-dev`):
image test có sẵn `frt/agentos/agentos-worker:test-dev-a8c6185108b7` + PG sidecar `postgresql-pgvector:17.6-pgvector0.8.7`,
hai cây chép vào pod (cây sửa; cây gốc `git archive bc1eeeb42`), cả hai bỏ thư mục `qa-lab/`. Pod và Secret đã xoá.

| Lệnh | Kết quả |
|---|---|
| test mới trên cây gốc + file test | `8 failed, 2 passed` — đỏ vì `PackValidationError: ... already published with a DIFFERENT definition`, `... a table version only moves forward`, `... different edit_roles`, `unexpected keyword argument 'on_older'` |
| test mới trên cây sửa | `10 passed in 11.91s` |
| `pytest services/tests -k "pack or seed_worker" -n 4 -q -ra` — cây sửa | `76 failed, 3501 passed, 18 skipped in 1237.78s` |
| cùng lệnh — cây gốc | `76 failed, 3491 passed, 18 skipped in 1244.47s` |
| so hai danh sách đỏ (`comm`) | chỉ ở cây sửa: 0 · chỉ ở cây gốc: 0 ⇒ **không có đỏ mới** |
| 7 file lân cận trên cây cuối (`test_pack_sync_{skip_older,run}_pg`, `test_pack_sync_plan`, `test_seed_worker_pack_cli`, `test_s1e_pack_tables_admin`, `test_s1c_data_pilot`, `test_dwf_usage_token_strategy`) | sửa: `4 failed, 74 passed` · gốc: `4 failed, 64 passed`, cùng 4 test |
| Sau review Pass 1 (pod tạm mới, cùng công thức): file test mới trên cây sửa | `13 passed in 15.41s` |
| cùng file, bản sao hoàn ba chỗ sửa của lượt review (F-1, F-3, lọc quy trình bị bỏ qua khỏi `_after_commit`) | `3 failed, 10 passed` — đúng 3 test mới của lượt này |
| 7 file lân cận, cây sửa sau review | `4 failed, 77 passed in 66.47s` — cùng 4 test đỏ có sẵn như cây gốc (`test_pack_sync_plan::test_the_manifest_lists_every_shipped_pack_exactly_once`, `test_s1c_data_pilot::test_w1_01…`, `…w1_02…`, `…w1_03…`); cây gốc không chạy lại ở lượt này |
| `ruff check` 7 file đã sửa | `All checks passed!` |
| `bash scripts/lint-guardrails.sh` | rc 0, `PASSED WITH WARNINGS: 349`; 0 dòng nêu file đã sửa |
| import `loader`, `pack_sync`, `workflow_seed`, `factory_metrics` bằng venv của repo | ok |
| `scripts/secret-scan.sh` trên 3 file mới | `BLOCK=0 WARN=0 INFO=0` |

76 test đỏ có sẵn ở cả hai cây, theo file: test_ams_2054_inc031_followups.py (1), test_ams_2077_sr223_pack.py (1), test_ams_2084_sr232_pack.py (1), test_ams_2085_sr233_pack.py (5), test_ams_2086_sr021_vac_pack.py (2), test_ams_2087_sr022_vac_pack.py (1), test_ams_2090_sr222_pack.py (1), test_ams_2126_sr231_pack.py (3), test_ams_2132_sr221_pack.py (1), test_ams_2172_sr131_pack.py (1), test_ams_2205_sr2401_pack.py (2), test_ams_2333_required_data.py (1), test_ams_2335_lean_card_comment.py (1), test_ams_2383_inc03_code_epic_greeting.py (2), test_ams_2482_handoffs_into_w1_02.py (1), test_ams_2597_sr051_field_args.py (1), test_ams_2613_required_template.py (1), test_ams_2613_w7_flow.py (1), test_ams_2630_sr22_bare_promo_code.py (1), test_ams_2731_sr141_pack.py (1), test_ams_2756_sr201_pack.py (2), test_ams_2924_sr_support_request.py (1), test_ams_w1_monitor_reassign.py (1), test_config_owner_split_4p.py (1), test_dwf_pack_from_template.py (2), test_hr_bhxh_long_leave_pack.py (1), test_kind_aegis_egress.py (1), test_pack_lint_display_labels.py (2), test_pack_lint_user_text.py (14), test_pack_portals.py (1), test_pack_sync_plan.py (1), test_s1_w1_pack.py (2), test_s1_w6_pack.py (2), test_s1c_data_pilot.py (1), test_s1d_finish.py (3), test_s3_w2_inc031_pack.py (1), test_s3_w2_inc032_pack.py (1), test_s3_w2_pack.py (6), test_s3_w5_pack.py (1), test_s3_w6_pack.py (3).
Phần lớn là test dữ liệu pack AMS và lint pack (ví dụ `FinishError: ... is not a step of the draft`, `pack 'mail-worker' ships in packs/ but is in no manifest list`).
Chưa tìm nguyên nhân từng nhóm và chưa mở issue cho chúng (ngoài phạm vi); có thể một phần do image test cũ hơn cây (`a8c6185108b7`) hoặc do bỏ `qa-lab/`.

## Chưa làm / chưa kiểm

- Baseline là commit gốc của nhánh `bc1eeeb42`, không phải đỉnh `origin/ci` (`7443ea608`, hơn một merge #3046 về dữ liệu pack W7). Nhánh chưa rebase.
- Bộ `services/` đầy đủ chưa chạy; chỉ chạy tập `-k "pack or seed_worker"` và 7 file lân cận.
- Pack HO-shared nhiều tenant có mục bị bỏ qua: chưa có test PG (logic gộp ở `pack_sync_db.skipped_items/skipped_detail` chỉ được phủ với một tenant).
- T-5: chưa deploy, chưa kiểm `pack_sync_state` / log / `/metrics` trên CI. Lưu ý: spec `deploy-boot-hardening` ghi pack sync chạy trong Job sống ngắn nên counter không được scrape; bằng chứng trên CI khi đó là log Job + `pack_sync_state` + audit.
- T-6: chưa review G8, chưa commit. Issue cho 76 test đỏ có sẵn: chưa mở.

## Cần B quyết

1. OQ-3 (F-5): bảng version thấp hơn DB và đổi cột bị bỏ qua trong khi quy trình mới của cùng pack vẫn cài; có cần chặn sớm không. (AD-4 không còn là câu hỏi: nhánh `edit_roles` đã trả về raise.)
2. Metric mới có được scrape không nếu pack sync chạy trong Job (xem trên); nếu không thì R-3 trên CI dựa vào detail + log + audit.
