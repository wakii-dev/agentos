# kb-audience-directory-picker — Execution Prompt
> Plan: docs/specs/kb-audience-directory-picker.html (approved 2026-12-04) · Issue #2737 · Stages: 4 · Deliverables: 8 (T-1…T-8)

## TASK
Quyền xem của văn bản KB chọn từ danh bạ định danh (Keycloak), server từ chối nhóm / vai trò không có trong
danh bạ ở mọi cửa ghi, cảnh báo văn bản cũ có quyền xem không khớp và cho sửa Quyền xem trên tab Thông tin.

## WORKING DIR
`D:\Data\Work\FPT\AgentOS\agentos\tmp\wt-2737`, branch `feat/2737-kb-audience-directory-picker` (cắt từ `origin/ci` @ `7d27a316`).

## CONTEXT
- Danh bạ: cửa đọc DUY NHẤT `services/runtime/keycloak_client.get_keycloak_admin_client` (+ `directory_errors`).
  Claim `groups` = full path (`/kb/hr/lead`); roles = realm ∪ client `agentos-api` (∩ `auth.VALID_ROLES`).
- Đo dev (T-1): 190 nhóm, `GET /groups` không trả nhóm con (phải duyệt `/groups/{id}/children`); baseline 1 văn bản
  quyền xem `group ECOM` không khớp.
- Test backend: `bash scripts/test-eks.sh services/tests/<file>.py` (Job trên EKS, PG riêng). FE: `cd services/ui-v2 && npm run check:fe && npm run test`.
- Kết quả T-1 đầy đủ: spec §Design "T-1".

## OWNER DECISIONS
- OQ-1: hiện mọi nhóm của realm trừ nhóm `/chains/<t>` của tenant khác.
- OQ-2: nguồn = nguồn định danh (Keycloak; sau là SSO/IAM, ADR-0097); Portal không giữ danh sách riêng.
- OQ-3: rà văn bản cũ (R-7 cảnh báo `audience_unmatched`) + sửa Quyền xem trên tab Thông tin (R-8) làm luôn.

## CONSTRAINTS
- G0 (Context + Validation + Security), G4.1 (đọc trước khi viết, không gold-plating), G5 / P2.3 (budget: route 400,
  tsx 300, khác 500; `routes_kb_admin.py` 399 không được tăng; `keycloak_client.py` 500 không được tăng), P4 (token,
  typed client `lib/*Api.ts` + TanStack Query, a11y, mọi chữ qua `t()`), P3.3 (route không prefix `/api`).
- Chỉ sửa file ở mục "Song song với các spec khác" của spec + ngoại lệ đã ghi trong Autonomous Decisions
  (`contracts/openapi/agentos-core.yaml` + `contracts/generated/*`, một dòng `DocNeedsAction.tsx`), test của chúng, i18n
  (`src/i18n/en/kb.json`, `src/i18n/vi.json`, baseline), user-guide VN/EN, spec, handoff.
- Không đổi schema, không đổi cách so khớp ở truy xuất. Không commit giữa stage.

## CONTRACT (cố định trước stage 2 — hai nhánh BE/FE cùng đọc)
```
GET /kb/audience-options                       (kb.admin)
200 {"groups":[{"value":"/kb/hr/lead","label":"/kb/hr/lead"}], "roles":[{"value":"hr.lead","label":"hr.lead"}]}
503 KEYCLOAK_UNAVAILABLE (workflow_problem envelope như _people_directory.unavailable)

POST /kb/documents · POST /kb/documents/link · PATCH /kb/documents/{id} (khi có audience)
422 {"error":"VALIDATION_ERROR","fields":{"audience":"Nhóm «x» không có trong danh bạ"},"detail":"<cùng câu>"}
503 KEYCLOAK_UNAVAILABLE — chỉ khi có dòng group/role; chỉ "all" ⇒ không gọi danh bạ

GET /kb/warnings        → {..., "unavailable": []|["audience_unmatched"]}
GET /kb/warnings/counts → {..., "unavailable": [...]}  (loại không kiểm được vắng khỏi counts, không tính total)
item kind="audience_unmatched": {document_id, display_code, title, uploader_username, category_id,
                                 department_slug, since: null, unmatched: [{"kind":"group","value":"ECOM"}]}
```

## STAGES (DAG)

### Stage 1: T-1 đọc trước khi viết — ✅ (orchestrator, read-only)
- Exit gate: spec §Design "T-1" có đủ 9 mục; `grep -c "T-1 — Kết quả" docs/specs/kb-audience-directory-picker.html` = 1.

### Stage 2: BE ‖ FE — Reads: spec §Design "T-1" + CONTRACT ở trên
| Agent | Deliverables | FILES TO WRITE (không chồng nhau) | Template / canonical path |
|---|---|---|---|
| BE | T-2 (R-1), T-3 (R-4, R-5), T-7 backend (R-7), case PATCH của R-8 | `services/runtime/keycloak_admin_groups.py` (mới), `services/runtime/keycloak_client.py` (2 dòng), `services/runtime/knowledge/kb_audience_directory.py` (mới), `services/runtime/knowledge/kb_warnings.py`, `services/api/_kb_audience_directory.py` (mới), `services/api/routes_kb_audience.py` (mới), `services/api/routes_kb_admin.py`, `services/api/routes_kb_doc_link.py`, `services/api/routes_kb_warnings.py`, `contracts/openapi/agentos-core.yaml`, `contracts/generated/*`, tests `services/tests/test_kb_audience_options.py` (mới), `test_kb_audience_check.py` (mới), `test_kb_warnings.py`, `test_kb_documents_admin.py`, `test_kb_doc_link.py` (+ test route hiện có bị đỏ vì danh bạ) | `keycloak_admin_idp.py` (mixin), `_admin_users_chain.home_members` (duyệt children), `_people_directory.unavailable` (503), `kb_directory.py` (runtime đọc danh bạ) |
| FE | T-4 (R-2, R-3), T-7 FE, T-8 (R-8) | `services/ui-v2/src/lib/kbAudienceApi.ts` (mới), `components/kb/AudienceEditor.tsx`, `AudienceEditor.test.tsx` (mới), `components/kb/DocumentMetaForm.tsx`, `DocumentMetaForm.test.tsx`, `lib/kbLabels.ts`, `lib/kbLabels.messages.ts`, `lib/kbLabels.test.ts`, `lib/kbLifecycleTypes.ts`, `components/kb/WarningsList.tsx`, `components/kb/DocNeedsAction.tsx` (1 dòng), `src/i18n/en/kb.json`, `src/i18n/vi.json` (+ baseline nếu gate đòi) | `kbLifecycleApi.ts` (client trên `http.ts`), `DocumentMetaForm` (token/Field), `ScopeMultiSelect.tsx` |
- Exit gate BE: `bash scripts/test-eks.sh services/tests/test_kb_audience_options.py services/tests/test_kb_audience_check.py services/tests/test_kb_warnings.py services/tests/test_kb_documents_admin.py services/tests/test_kb_doc_link.py services/tests/test_kb_openapi_route_coverage.py services/tests/test_kb_routes.py` xanh; `ruff check` các file đã sửa; `wc -l services/api/routes_kb_admin.py` ≤ 399, `services/runtime/keycloak_client.py` ≤ 500.
- Exit gate FE: `cd services/ui-v2 && npm run check:fe && npx vitest run src/components/kb src/lib/kbLabels.test.ts` xanh; `DocumentUploadForm.test.tsx` xanh không sửa.
- Handoff: `docs/_handoff/kb-audience-directory-picker-stage-2-be.md`, `…-stage-2-fe.md`.

### Stage 3: T-5 tài liệu — Reads: stage-2 handoffs
- user-guide VN (`docs/guide/user-guide.html`, mục "Thêm văn bản" › Quyền xem) + EN (`docs/guide/agentops-user-guide.html`):
  Quyền xem vs Phạm vi áp dụng, cách chọn nhóm, cảnh báo mới, sửa trên tab Thông tin. `npm run check:i18n` xanh.
- Handoff: `…-stage-3-done.md`.

### Final stage: T-6 — deploy dev EKS → E2E qua ingress (§Verification spec) → review diff (G8) → quét bí mật (G9) → commit → rebase origin/ci → MR vào `ci` ("Closes #2737"), không merge.

## ORCHESTRATOR
Đọc lại spec mỗi stage · chạy stage qua sub-agent · kiểm exit gate bằng lệnh · FAIL ⇒ quy trình G4.3 trong stage đó ·
viết handoff · mở stage sau.

## ERROR RECOVERY
Agent trả thiếu ⇒ chạy lại phần thiếu · hạ tầng EKS lỗi ⇒ khởi động lại, không mock · việc dài ⇒ chạy nền ·
công cụ freshness không có ⇒ ghi `unverified`.

## FINAL EXIT
R/T 100% ✅ · E2E đạt §Verification · review 0 P0–P1 · scan CLEAN · commit · MR mở (không merge).
