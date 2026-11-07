# hr-16-work-assignment-decision — fix R-20 (GitLab #1930) — done

> Branch `fix/1930-template-docx-fill-skill` (từ origin/ci 4c92f87d). Chưa commit, chưa push (orchestrator commit sau khi verify).

## Lỗi
CI api log sau deploy: `pack sync library-report: failed — PackValidationError: library template_report_fill@1.3.0 (tenant fptshop): changes the input/output contract of 1.2.0 — a breaking change is a NEW skill_id (R-20)`.
Gốc: 1.3.0 đổi input có sẵn `sheet` từ `required:true` sang `required:false` (và thêm `format`); `versioning.infer_bump` coi thay đổi (name,type,required) của input cũ là major, `skill_library.seed_library_entries` từ chối major. Cả pack `library-report` bị từ chối nên HR-12 (`hr-h6-social-insurance`) và HR-16 (`hr-h9-work-assignment-decision`) nằm ở `waiting_library`. Không bắt sớm vì kiểm R-20 chỉ chạy lúc cài vào DB.

## Kết quả `infer_bump` theo cặp (library-report.json)
| Cặp | Trước | Sau |
|---|---|---|
| table_report_file 1.0.0→1.0.1 | patch | patch |
| template_report_fill 1.0.0→1.1.0 | minor | minor |
| template_report_fill 1.1.0→1.2.0 | minor | minor |
| template_report_fill 1.2.0→1.3.0 | **major** | **minor** |
| template_docx_fill 1.0.0 | (không có) | skill_id mới, không có cặp |

Quét 42 file `packs/library-*.json`: sau sửa không còn cặp major nào. Các entry khác của library-report (table_report_file 1.0.0/1.0.1, template_report_fill 1.0.0/1.1.0/1.2.0, table_evidence_image 1.0.0) giống hệt HEAD (so sánh dict).

## Thay đổi
- `services/runtime/workforce_seed/packs/library-report.json`: `pack_version` 1.3.0 → 1.4.0. `template_report_fill@1.3.0` = hợp đồng 1.2.0 (`sheet` bắt buộc) + `split_by` tuỳ chọn, xlsx cố định, bỏ `format`. Thêm `template_docx_fill@1.0.0` (key `report:điền mẫu word theo ô`, L0, credential none; inputs `rows`, `template_input`, `filename`, tuỳ chọn `split_by`, `column_map`; deliverable `docx` + `template.mode = marker` cố định; không có `sheet`/`mode`/`format`). Mã dùng chung `report_delivery`/`operations` giữ nguyên.
- `.../packs/trials/library-report.json`: case 1.3.0 giữ ca xlsx `split_by`, bỏ dòng `refuse` của `format`; thêm case `template_docx_fill@1.0.0` (mẫu Word tổng hợp, 2 shop → 2 file, 2 ca refuse).
- `services/runtime/skills/contract_trial_cases.py`: `templates.<input>` nhận thêm `{"docx": [đoạn văn…]}` để dựng mẫu Word tối thiểu cho trial (trước chỉ dựng xlsx). Đây là phần phụ trợ bắt buộc để skill docx có case hợp đồng.
- `.../packs/hr-h9-work-assignment-decision.json`: `s14_fill` dùng `template_docx_fill@1.0.0`, params `template_input`, `filename`, `split_by` (bỏ `mode`, `format`).
- `services/tests/test_hr_work_assignment_pack.py`: assert skill_ref + params mới, docstring.
- `services/tests/test_s2a_library_defs.py`: thêm `template_docx_fill` vào `S2A_DEFS`/`GENERIC_KEYS`, ghim `template_report_fill` current 1.3.0 trong test PG, test mới `test_template_report_fill_1_3_0_is_a_minor_of_1_2_0_and_word_is_its_own_skill`.
- `services/tests/test_library_versions_no_major_bump.py` (mới, không cần Postgres): với mỗi `packs/library-*.json`, mỗi skill_id, `infer_bump` giữa các phiên bản liền kề (sắp theo semver) không được là `major`. **Đã chạy trước khi sửa: đỏ** (`template_report_fill 1.2.0 -> 1.3.0`, 1 failed / 42 passed); sau sửa xanh.
- `docs/specs/hr-16-work-assignment-decision.html`: Changelog v1.1, §Design AD-10 (lỗi thấy, gốc, vì sao không bắt sớm, sửa), AD-9 ghi bị thay thế, sửa dòng s14_fill và G-4, §Tasks T-4. Không thêm Pass vào Reviewer Log.

## Kiểm
Lệnh DONE-WHEN (`--noconftest -p no:cacheprovider -o addopts=''`): **223 passed, 2 errors**. Hai lỗi là thiếu fixture `pg_store` (kỳ vọng, không tính): `test_s2a_library_defs.py::test_s2a_definitions_are_trialled_and_published_in_both_tenants`, `test_s2b_library_defs.py::test_s2b_definitions_are_trialled_and_published_in_both_tenants`.
- Hai test đó (và các test cài DB khác) cần PG; chưa chạy trên EKS. Test PG s2a có sửa ghim 1.3.0 và thêm skill mới (`later`, `rows`, `by_id`) nhưng **chưa được chạy**: nên chạy `scripts/test-eks.sh services/tests/test_s2a_library_defs.py` trước khi merge.
- Chạy thêm các test liên quan thư viện/pack không cần PG: 265 passed, 3 skipped, 2 failed, 11 errors (PG). 2 failed là `test_wl_gen.py::test_every_no_step_binding_has_no_tool_and_a_note` và `test_wl_orders_library_defs.py::test_every_family_row_is_answered_by_a_definition_on_its_server`: **đỏ sẵn trên HEAD**, đã chứng minh bằng stash (cùng 2 failed khi không có thay đổi của tôi), không liên quan thay đổi này.
- `ruff check` các file .py đã đổi: All checks passed. `bash scripts/lint-guardrails.sh`: exit 0, 0 BLOCKED (333 warning có sẵn). `scripts/secret-scan.sh` trên các file đã đổi: BLOCK=0 WARN=0, CLEAN.
- Chưa kiểm: cài thật vào DB (R-20 tại `seed_library_entries`), deploy CI, E2E.
