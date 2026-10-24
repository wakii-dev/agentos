# Show-me (dựng từ dữ liệu) — wiring audit trên `origin/ci`

> 2026-10-24 · KhoiPD@fpt.com (M) · worktree `tmp/wt-showme` @ `63ca6d12` (`origin/ci`), nhánh `feat/v3-showme-baseline`.
> Read-only audit (STEP 1). Mỗi ô dưới đã đọc code cả hai phía của biên; số liệu đo nằm ở `showme-baseline-k1.md`.

## Kết luận

**Trước bản sửa: KHÔNG.** Với cờ `intake.from_example` BẬT, người dùng trên Portal vẫn **không** dựng được đội/quy trình từ "file mẫu + file kết quả mong đợi". Engine, API, BFF và màn bước 3 đều có và đã nối. Cái thiếu là **một mắt xích duy nhất ở FE**: Portal không có chỗ nào nạp file vào slot `expected`, nên bước 3 luôn dừng ở `MISSING_EXPECTED_SAMPLE`.

Ngoài ra còn hai lệch nhỏ ở biên, cũng chặn hoặc gây rối:

- Bước 2 không hiện các file đầu vào đã nạp ở trang Dạy việc.
- FE không biết cờ show-me của tenant.

## Đường đi của người dùng (đã đọc từng biên)

| # | Chặng | Code | Trạng thái |
|---|---|---|---|
| 1 | Lối vào Portal | `/workflows/new` → `pages/TeachWorkflow.tsx`. Kéo file vào `TeachFileDrop` ⇒ `useTeachSession.uploadSamples` ⇒ `teachApi.uploadSample(session, file, sampleSlotId(file.name))`. Nút **"Xem chi tiết"** (`TeachDraftPanel`, bật khi đã có bản nháp) ⇒ `WizardFlow` (biểu mẫu bước 2→5) trên **cùng** phiên | ✅ có. Không có mục nav riêng, cũng không cần |
| 2 | Slot của file | `sampleSlotId` = **tên file** (`useTeachSession.ts:75`). Không đường nào trên Portal ghi slot `expected`: `WizardEntry.tsx`, nơi duy nhất từng nạp `expected`, đã bị xoá ở `92933a0e` (TD-0563, "dead entry") | ❌ **mắt xích thiếu** |
| 3 | BFF | `services/bff/src/proxy.ts`: `/bff/api/*` chuyển tiếp **chung**, có denylist `DENIED_CORE_PATHS` (login/refresh/metrics/login-guard). `/v2/setup/*` đi qua nguyên vẹn, body stream (multipart OK) | ✅ không cần sửa |
| 4 | API — nạp + đọc cột | `POST /v2/setup/uploads` + `POST /v2/setup/teach/{id}/intake/sample-columns` (slot = `input_name`/`slot_id`) → `sess.intake_spec.sample_columns[slot]`. `row_sample` chỉ giữ **5 dòng** (`_intake_sampling.SAMPLE_ROW_LIMIT = 5`) | ✅ |
| 5 | API — show-me | `routes_v2_setup_build.py`:<br>· `describe-columns` (pass 1: LLM mô tả cột bằng lời)<br>· `build-from-columns` (pass 2: extractor → `map_intake` → `build_from_mapped` → `verify_on_expected`, rồi persist bằng `_v2_setup_persist.persist_built_team`)<br>· `derive` (một phát, `infer_intake_from_example`)<br>· `apply-fix`<br>Slot → dữ liệu: `_v2_setup_derive.build_engine_inputs_from_slots`. Khi FE không gửi slot: expected = slot tên **`expected`**, inputs = mọi slot khác. Cổng: `_require_intake_session` (`intake.structured`, mặc định BẬT) và **trong engine** `intake.from_example` (mặc định TẮT ⇒ `FEATURE_DISABLED`) | ✅ (engine có) |
| 6 | Engine | `intake_from_columns.py` (`describe_columns_from_example`, `build_team_from_columns`, `apply_fix_on_team`), `intake_from_example.py`, `_intake_from_example_verify.verify_on_expected` (chạy `run_chained_preview` + `compute_golden_diff`) | ✅ (chất lượng: xem baseline) |
| 7 | FE bước 3 | `Step3BuildTrial.tsx`. `sampleSlotSelection` (`wizardResume.ts:26`): inputs = mọi key ≠ `expected`, expected = `"expected"` hoặc `""`. Luồng: describe → `DescribeColumnsTable` (người dùng sửa mô tả) → build → `VerifyClusterCard`/apply-fix → `FullValidatePanel` (bắt buộc **xanh trên dữ liệu thật** mới cho sang bước 4) | ✅ có, nhưng không bao giờ tới được vì thiếu #2 |
| 8 | Persist + kích hoạt | `persist_built_team` ghi `intake_spec.definition` + `session_blobs_from_definition` + `v2_setup.built`. Bước 4/5: `WizardFlow.activate` → `POST /v2/setup/teach/{id}/activate` → `routes_teach.activate_taught_workflow` (cùng cửa của Dạy việc, có `worker_id` bắt buộc) | ✅ |

## Lệch ở biên (đã đọc cả hai phía)

| Biên | Phía A | Phía B | Lệch |
|---|---|---|---|
| Slot kết quả: FE ↔ API | `teachApi.uploadSample(…, slot = tên file)` | `build_engine_inputs_from_slots` cần slot `expected` | **Chặn**: `MISSING_EXPECTED_SAMPLE` (`_v2_setup_contracts.missing_example_data`) |
| Danh sách đầu vào: bước 2 ↔ bước 3 | `Step2ReadData` chỉ hiện slot `upload_*` | `sampleSlotSelection` dùng mọi slot ≠ `expected` | Bước 2 báo "Không có file đầu vào" trong khi bước 3 vẫn dùng chúng (gây rối, không chặn) |
| Cờ tenant: API ↔ FE | Engine đọc `config_flags.intake_from_example_enabled` | Bản nháp (`GET /v2/setup/teach/{id}`) không mang cờ này. Khuôn sẵn có: `publish_gate_enabled`, `intake_structured_enabled` | FE không ẩn/hiện được lối vào theo cờ |

## Bản sửa tối thiểu (STEP 3; chi tiết ở MR)

- **API** `routes_v2_setup.v2_get_draft`: chiếu thêm `intake_from_example_enabled`. Dùng **cùng resolver** engine gate, chỉ ở facade v2 nên hợp đồng v1 không đổi.
- **FE**: thành phần mới `components/wizard/steps/ExpectedResultUpload.tsx`, đặt trong khối "Kết quả mong đợi" của bước 2 và chỉ hiện khi cờ BẬT. Nó dùng lại `teachApi.uploadSample` với slot `expected`, rồi làm mới query `["intake", id]`.
- **FE** `Step2ReadData`: bộ lọc đầu vào dùng cùng luật với bước 3 (mọi slot ≠ `expected`, trừ nguồn portal).
- Không thêm route, mục nav, cờ hay endpoint mới.

## Không thiếu / không cần làm

- **Nav/IA:** đặt lối vào trong Dạy việc → "Xem chi tiết" → bước 2. Không tạo mục mới.
- **Persistence:** đã có (`sample_columns`, `v2_setup`, `intake_spec.definition`).
- **Kích hoạt:** đã đi qua cửa Dạy việc.
