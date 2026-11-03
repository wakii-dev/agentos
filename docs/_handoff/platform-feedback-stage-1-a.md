# platform-feedback — Stage 1-A (Backend) handoff

Spec `docs/specs/platform-feedback.html` (APPROVED, Reviewer Log Pass 2) · GitLab #1809 · nhánh `feat/1809-platform-feedback` · T-1…T-5 · **chưa commit**.

## G4.1 — vị trí, mẫu, canonical path
- Harness: Observability (context + console + build trên mỗi báo cáo, metric) · Security (Redactor server, tệp dưới khoá tenant, magic bytes) · Governance (`feedback.*`, kill switch, audit).
- Mẫu: `runtime/issues/{__init__,store}.py` + `routes_issues.py` + `test_issues_api.py`; migration `chat_attachments.py`; upload `_upload_chat_attachment`.
- Canonical dùng lại: `get_store()` (PgStore `_conn/_exec/_fetchone/_fetchall/_json/_now/audit`), `routes_uploads._store_upload_to_object_store` + `ObjectStoreWriteError`, `_upload_read.read_bounded`, `object_key_scope.tenant_key_prefix` / `require_tenant_scoped_key`, `Redactor`, `auth.require_permission` / `authz_evaluator.authorize` / `errors.permission_denied`, `tenant_of`, `s3_client.get_s3_client/get_s3_presign_client`, `config_infra.get_s3_bucket_if_set`.
- **0 dep mới** (fastapi, python-multipart, boto3 đã có trong `services/requirements.txt`).

## Files changed (đúng danh sách S1-A)
| File | Ghi chú | LOC |
|---|---|---|
| `contracts/openapi/agentos-core.yaml` | tag `feedback`, 8 operation, 12 schema | — |
| `contracts/generated/ts/openapi.ts`, `contracts/generated/python/openapi_models.py` | chỉ qua `make contracts-gen` (rust không đổi — chỉ từ JSON Schema) | — |
| `services/runtime/migrations/platform_feedback.py` (new) | SEQUENCE + 3 bảng + 4 index + RLS ×3, `conn.commit()` | 105 |
| `services/runtime/migrations/__init__.py` | +import, +1 lời gọi sau `_apply_guard_tables_postgres`, chú thích guard 3→1 dòng (net 0) | **500** |
| `services/runtime/migrations/_status_vocab.py` | `platform_feedback.{category,severity,status}`, `_events.{actor_kind,kind}`, `_attachments.{kind,status}` | 320 |
| `services/runtime/migrations/_schema_assert.py` | REQUIRED_TABLES + 3 bảng | 189 |
| `services/runtime/feedback/__init__.py` (new) | hằng số, TRANSITIONS (AD-5), giới hạn, ALLOWED_TYPES, lỗi typed, `count()` | 144 |
| `services/runtime/feedback/store.py` (new) | create/detail/list_mine/list_triage/add_reply/patch/attachment_row/serialize*, cursor | 439 |
| `services/runtime/feedback/attachments.py` (new) | basename, đuôi+content-type+magic, key, put_all (lazy routes_uploads), presign/stream | 210 |
| `services/runtime/feedback/redaction.py` (new) | `RedactionPolicy(platform, feedback.intake, mask_identity, use_presidio_ner)` | 42 |
| `services/api/routes_feedback.py` (new) | 8 route, kill switch router-dependency, `_errors()` | 231 (≤400) |
| `services/api/_feedback_forms.py` (new) | đọc multipart bounded, parse context | 65 |
| `services/api/permissions.py` | +`feedback.submit` (_BASELINE_ROLES), +`feedback.triage` (_ADMIN_ONLY, admin_floor) | 413 |
| `services/api/config_flags_extra.py` | +`feedback_enabled()` (`AGENTOS_FEEDBACK_ENABLED`, mặc định `true`) | **499** |
| `services/api/_v2_bootstrap.py` | lazy `from . import routes_feedback` + `include_router` | 71 |
| `services/tests/test_feedback_api.py` (new) | 58 test (sau tham số hoá) | 410 |
| `services/tests/test_feedback_store.py` (new) | 54 test | 275 |
| `services/tests/test_platform_feedback_migration.py` (new) | 13 test | 175 |
| `services/tests/test_rbac_matrix.py` | `_EXPECTED_DEFAULTS` +2, `_ADMIN_CLASS` + `feedback.triage` | 530 |
| `services/tests/test_tenant_member_converge.py` | BASELINE + `feedback.submit` | 134 |

## API thật (Stage 2 FE dựa vào đây)
Mọi đường KHÔNG có `/api` (FE gọi `/api/feedback…` qua `call()`; ingress/BFF strip). **Tắt** (`AGENTOS_FEEDBACK_ENABLED=false`) ⇒ MỌI route `404 {"detail":{"error":"FEEDBACK_DISABLED","detail":"Chức năng báo lỗi & góp ý đang tắt"}}` — kiểm trước cả auth.

| Method · path | operationId | Quyền | Request | 2xx |
|---|---|---|---|---|
| GET `/feedback/settings` | `get_feedback_settings` | feedback.submit | — | 200 `FeedbackSettings` |
| POST `/feedback` | `create_feedback` | feedback.submit + tenant | multipart: `category`, `severity`, `description`, `context` (chuỗi JSON, tuỳ chọn), `files` (lặp 0–5) | 201 `Feedback` |
| GET `/feedback/mine?cursor&limit` | `list_my_feedback` | feedback.submit | limit 1–200 (mặc định 50) | 200 `FeedbackPage` |
| GET `/feedback/triage?status&category&tenant_id&cursor&limit` | `list_feedback_triage` | feedback.triage \| service | — | 200 `FeedbackPage` |
| GET `/feedback/{feedback_id}` | `get_feedback` | người báo (của mình) \| triage | — | 200 `FeedbackDetail` |
| PATCH `/feedback/{feedback_id}` | `update_feedback` | feedback.triage \| service | JSON `FeedbackTriagePatch` | 200 `Feedback` |
| POST `/feedback/{feedback_id}/replies` | `create_feedback_reply` | người báo \| triage | multipart: `body`, `files` (lặp 0–5) | 201 `FeedbackEvent` |
| GET `/feedback/{feedback_id}/attachments/{attachment_id}` | `download_feedback_attachment` | người báo \| triage | — | 302 `Location` presigned (Content-Disposition attachment, 300 s) / 200 stream (`X-Content-Type-Options: nosniff`) |

Response JSON:
```jsonc
// FeedbackSettings
{"enabled": true, "limits": {"max_files": 5, "max_total_bytes": 52428800, "max_description": 4000,
  "max_recording_seconds": 60,
  "allowed_types": ["image/png","image/jpeg","image/gif","image/webp","video/webm","video/mp4","text/plain","application/json",".log"]}}
// Feedback (mọi key luôn có mặt)
{"feedback_id":"fb_<16hex>","code":"FB-0001","tenant_id":"fptshop","reporter_sub":"finance.approver",
 "category":"bug|how_to|suggestion","severity":"blocker|major|minor",
 "status":"received|triaging|need_info|in_progress|resolved|not_a_bug|duplicate|closed",
 "description":"<đã che>","context":{…đã che…},"ai_category":null,"ai_summary":null,"jira_key":null,
 "created_at":"<ISO>","updated_at":"<ISO>"}
// FeedbackPage
{"items":[Feedback…],"next_cursor":"<opaque>|null","has_more":false}
// FeedbackDetail  (LỒNG, không phẳng)
{"feedback": Feedback, "events":[FeedbackEvent… cũ→mới], "attachments":[FeedbackAttachment… status active]}
// FeedbackEvent  (không lộ actor_sub)
{"event_id":"fbe_<16hex>","feedback_id":"fb_…","actor_kind":"reporter|team|system",
 "kind":"created|status_changed|reply","from_status":null|Status,"to_status":null|Status,
 "body":"<đã che>|null","created_at":"<ISO>"}
// FeedbackAttachment (không có object_key)
{"attachment_id":"fba_<16hex>","feedback_id":"fb_…","event_id":"fbe_…|null",
 "kind":"screenshot|recording|file","file_name":"x.png","content_type":"image/png","size_bytes":123,"created_at":"<ISO>"}
```
- `created` event có `to_status:"received"`; tệp gửi cùng báo cáo có `event_id` = event `created`; tệp của trả lời có `event_id` = event `reply` (FE nhóm tệp theo event).
- `kind` tệp suy theo loại (không có field riêng): ảnh ⇒ `screenshot`, video ⇒ `recording`, txt/log/json ⇒ `file`.
- `content_type` lưu là loại chuẩn suy từ đuôi; `video/webm;codecs=vp9` khai báo vẫn nhận. `.log` gửi `application/octet-stream`/rỗng/`text/*` đều nhận (lưu `text/plain`).
- Trả lời của người báo khi `need_info` ⇒ thêm event `system/status_changed → triaging` (sau event reply 1 µs, thứ tự ổn định).
- PATCH: chỉ key gửi lên được áp; `null` xoá `ai_category`/`ai_summary`/`jira_key`; `status: null`/`reply: ""` ⇒ 422; status trùng hiện tại = không đổi; trường lạ ⇒ 422 (list FastAPI).

### Mã lỗi (`{"detail": {"error": CODE, "detail": "<tiếng Việt>"}}` — dạng KbErrorEnvelope, như /uploads)
| HTTP | error | Khi |
|---|---|---|
| 401 | (chuỗi) | thiếu/sai token |
| 403 | `PERMISSION_DENIED` (problem+json: `code`, `permission`=`feedback.submit`/`feedback.triage`) | thiếu quyền |
| 403 | `NO_TENANT` (`{"detail":{"error":"NO_TENANT","message":…}}`) | token không có chain |
| 404 | `FEEDBACK_DISABLED` | kill switch tắt |
| 404 | `FEEDBACK_NOT_FOUND` | không có / không phải của mình / tệp không có |
| 409 | `FEEDBACK_ILLEGAL_TRANSITION` | chuyển trạng thái sai, trả lời báo cáo `closed` |
| 413 | `FILE_TOO_LARGE` | một tệp riêng nó > 50 MiB |
| 413 | `FEEDBACK_TOO_LARGE` | cộng dồn các tệp > 50 MiB |
| 422 | `FEEDBACK_INVALID` | enum sai, mô tả rỗng/>4000, body rỗng/>4000, context không phải object JSON / >64 KiB / console >50, >5 tệp, tên tệp `''`/`..`/`.x`/ký tự điều khiển/>200, cursor sai, tệp rỗng |
| 422 | `FEEDBACK_FILE_TYPE` | đuôi không cho phép (svg/html/exe…), content-type ≠ đuôi, magic bytes / UTF-8 sai |
| 422 | (list FastAPI) | thiếu field form, trường lạ trong PATCH, limit ngoài 1–200 |
| 500 | — | Redactor lỗi (không lưu gì) |
| 502 | `OBJECT_STORE_UNAVAILABLE` | MinIO ghi lỗi hoặc bucket chưa cấu hình mà có tệp (không ghi DB); khi tải: không đọc được |

Metric: `agentos_feedback_submitted_total{category,severity}`, `agentos_feedback_status_changes_total{to}`, `agentos_feedback_rejected_total{reason=<error code>}`, `agentos_feedback_orphan_objects_total`. Audit: `feedback.created`, `feedback.status_changed`, `feedback.replied`.

### Schema yaml (dán nguyên văn từ `contracts/openapi/agentos-core.yaml`)
```yaml
    FeedbackCategory: { type: string, enum: [bug, how_to, suggestion] }
    FeedbackSeverity: { type: string, enum: [blocker, major, minor] }
    FeedbackStatus:
      type: string
      enum: [received, triaging, need_info, in_progress, resolved, not_a_bug, duplicate, closed]
    Feedback:            # required = mọi property; additionalProperties: false
      properties:
        feedback_id: { type: string, pattern: '^fb_[0-9a-f]{16}$' }
        code: { type: string, pattern: '^FB-[0-9]{4,}$' }
        tenant_id: { type: string }
        reporter_sub: { type: string }
        category / severity / status: $ref enum ở trên
        description: { type: string, minLength: 1 }
        context: { type: object, additionalProperties: true }
        ai_category / ai_summary / jira_key: { type: [string, 'null'] }
        created_at / updated_at: { type: string, format: date-time }
    FeedbackPage:        # allOf PageMeta + items: Feedback[]; required [items, next_cursor, has_more]
    FeedbackEvent:       # required = mọi property; additionalProperties: false
      properties:
        event_id: { type: string, pattern: '^fbe_[0-9a-f]{16}$' }
        feedback_id: { type: string }
        actor_kind: { enum: [reporter, team, system] }
        kind: { enum: [created, status_changed, reply] }
        from_status / to_status: oneOf [FeedbackStatus, null]
        body: { type: [string, 'null'] }
        created_at: { format: date-time }
    FeedbackAttachment:  # required = mọi property; additionalProperties: false
      properties:
        attachment_id: { pattern: '^fba_[0-9a-f]{16}$' }
        feedback_id, event_id ([string,null]), kind (screenshot|recording|file),
        file_name, content_type, size_bytes (integer ≥0), created_at
    FeedbackDetail:      # required [feedback, events, attachments]; additionalProperties: false
    FeedbackSettings:    # {enabled: const true, limits: {max_files, max_total_bytes, max_description,
                         #   max_recording_seconds, allowed_types: string[]}}; additionalProperties: false
    FeedbackCreateForm:  # required [category, severity, description]; description maxLength 4000;
                         # context string maxLength 65536; files: binary[] maxItems 5
    FeedbackReplyForm:   # required [body] maxLength 4000; files: binary[] maxItems 5
    FeedbackTriagePatch: # {status?, reply? (1..4000), ai_category? ([string,null] ≤200),
                         #  ai_summary? ([string,null] ≤4000), jira_key? ([string,null] ≤64)}; additionalProperties: false
```
(Bản đầy đủ: yaml dòng tìm `# ── platform feedback (spec platform-feedback)` trong `components.schemas`, và `# ── platform feedback ("Báo lỗi & góp ý"` trong `paths`.) Tên type TS sinh ra: `components["schemas"]["Feedback" | "FeedbackPage" | "FeedbackDetail" | "FeedbackEvent" | "FeedbackAttachment" | "FeedbackSettings" | "FeedbackCreateForm" | "FeedbackReplyForm" | "FeedbackTriagePatch" | "FeedbackCategory" | "FeedbackSeverity" | "FeedbackStatus"]`.

## Exit gate (lệnh nguyên văn, exit code thật)
| Lệnh | Exit | Ghi chú |
|---|---|---|
| `make contracts-gen` | **0** | |
| `make contracts-check` | **2** trên index thật — **0** với index tạm | `check.sh` so `git diff` với INDEX; file sinh ra chưa stage (cấm commit/stage trong stage) ⇒ drift. Chạy lại với `GIT_INDEX_FILE=<bản sao index>` + `git add` các file của S1-A (index thật không đổi): `[contracts/check] OK — contracts and generated clients are in sync.` |
| `.venv/bin/ruff check services/api/routes_feedback.py services/api/_feedback_forms.py services/runtime/feedback services/runtime/migrations/platform_feedback.py` | **0** | + ruff trên mọi file khác đã sửa/test: 0 |
| `bash scripts/lint-guardrails.sh` | **0** | `PASSED WITH WARNINGS: 333` (toàn repo, sẵn có). `--staged` (index tạm như trên): **0**, 2 WARN `bare except Exception` ở `store.py` (`except Exception: _orphaned(...); raise` — đếm object mồ côi rồi re-raise, không nuốt) |
| `test "$(wc -l < …/__init__.py)" -le 500 && … config_flags_extra.py -le 500 && … routes_feedback.py -le 400` | **0** | 500 / 499 / 231 |
| `grep -n "routes_feedback" services/api/_v2_bootstrap.py` | **0** | dòng 59, 61 |
| `DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash scripts/test-eks.sh services/tests/test_feedback_api.py … test_issues_api.py -o addopts='' -ra` | **1** | ❌ **not run — EKS unreachable**: ` ✗ kube context eks-agentos-dev not found (KUBECONFIG=/Users/huyenduong/.kube/agentos-eks-dev.yaml)`. Không dựng PG local (G13). |

Kiểm tĩnh bổ sung (đã chạy, exit 0): `python -m py_compile` mọi file đổi; `import services.api.routes_feedback, services.runtime.feedback.store, services.runtime.migrations.platform_feedback`; smoke TestClient không-DB (app cục bộ, store giả, `authorize` = code default): settings 200 + shape, anon 401, user thường → triage 403 `PERMISSION_DENIED`/`feedback.triage`, kill switch 404 `FEEDBACK_DISABLED` cả 8 route, 6 tệp → 422 `FEEDBACK_INVALID`, context `[1]` → 422, `.svg` → 422 `FEEDBACK_FILE_TYPE`, PATCH trường lạ → 422; thứ tự route (`/settings`, `/mine`, `/triage` trước `/{feedback_id}`); kiểm thuần Python: vocab ⇄ hằng số, TRANSITIONS, `classify` 6 nhận / 6 từ chối, `safe_file_name`, `content_disposition` (ASCII + RFC 5987), `validate_context`, cursor encode/decode, render DDL.
Số test pytest pass/fail: **chưa có** (EKS). Test mới collect được (pytest `--collect-only` ngoài conftest PG): **125** = api 58 · store 54 · migration 13.

## Lệch spec / quyết định tự chủ (cần orchestrator ghi §Design)
1. **FeedbackDetail lồng** `{feedback, events, attachments}` (không phẳng): `Feedback` có `additionalProperties:false`, `allOf` phẳng sẽ không thoả được (đúng lỗi IR-W3 ghi ở `PageMeta`).
2. **Dạng lỗi** dùng `{"detail":{"error":CODE,"detail":…}}` (như `/uploads`, `KbErrorEnvelope`) thay vì `AppException` canonical: các mã `FEEDBACK_*` phải đăng ký ở `error_registry.py` (ngoài danh sách file). 403 quyền vẫn là `errors.permission_denied` (problem+json) đúng spec. Chuyển sang canonical = việc riêng nếu reviewer yêu cầu.
3. **`kind` tệp suy theo loại** (ảnh ⇒ screenshot, video ⇒ recording, khác ⇒ file) vì form không có field kind (spec cấm thêm field). Ảnh người dùng tự tải cũng thành `screenshot`.
4. **FILE_TOO_LARGE vs FEEDBACK_TOO_LARGE**: không có giới hạn riêng mỗi tệp; tệp đầu đã vượt 50 MiB ⇒ `FILE_TOO_LARGE`, cộng dồn vượt ⇒ `FEEDBACK_TOO_LARGE` (cả hai 413).
5. **Context >64 KiB ⇒ 422 `FEEDBACK_INVALID`** (không phải 413) — là lỗi field.
6. **`FeedbackEvent` không có `actor_sub`, `FeedbackAttachment` không có `object_key`/`sha256`** (tối thiểu, không lộ tên thành viên team / key nội bộ).
7. Thêm 2 lỗi typed ngoài danh sách gợi ý: `FeedbackStorageUnavailable` (502) và base `FeedbackError` (mang `code`); `FEEDBACK_FILE_TYPE` là `FeedbackValidationError(code=…)`. Thêm `MAX_FILE_NAME = 200`, `ACTOR_KINDS/EVENT_KINDS/ATTACHMENT_KINDS/ATTACHMENT_STATUSES`.
8. `allowed_types` trong settings = 8 MIME + `".log"` (dùng thẳng cho `<input accept>`).
9. Presigned URL hết hạn 300 s (runs_views dùng 3600; tệp feedback nhạy hơn). Stream fallback chỉ khi presign ném lỗi không phải lỗi domain.
10. `test_migration_registry_split.py::_EXPECTED_APPLY_ORDER` (ngoài danh sách) KHÔNG cần sửa để xanh (snapshot lọc theo tên đã biết), nhưng theo quy ước nên thêm `"_apply_platform_feedback_postgres"` sau `"_apply_guard_tables_postgres"` — đề nghị orchestrator làm khi gộp.
11. Hàm route là `def` (threadpool) cho GET/PATCH; POST multipart `async` + `asyncio.to_thread` cho Redactor/MinIO/DB.

## Cho Stage 2 (C)
- Gửi: `FormData` với `category`, `severity`, `description`, `context = JSON.stringify(collectContext(route))`, `files` append lặp lại (đặt tên tệp có đuôi đúng: `screenshot.png`, `recording.webm`/`.mp4`). Trả lời: `body`, `files`.
- Hiển thị widget chỉ khi `GET /feedback/settings` 200. Tải tệp: link `/api/feedback/{id}/attachments/{attId}` (302 → MinIO; BFF gắn Bearer).
- Đọc lỗi qua formatter dùng chung từ `detail.error` (không `e.message`).
