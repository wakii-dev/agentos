# platform-feedback — Execution Prompt
> Plan: docs/specs/platform-feedback.html (phạm vi B chốt 2026-11-03 trong chat; **chờ `approve spec platform-feedback`** — không code trước khi có câu này, G1.3) · Stages: 3 + final · Deliverables: T-1…T-11 (T-12 E2E, T-13 review/scan do orchestrator)

## TASK
Kênh "Báo lỗi & góp ý" giai đoạn 1 (GitLab #1809): nút nổi trên mọi trang Portal → panel (loại, mức độ, mô tả, chụp/quay/đính kèm, ngữ cảnh đã che) → `POST /feedback` → Postgres (3 bảng RLS) + MinIO → mã FB-xxxx → trang `/feedback`; API phân loại cho team AI; kill switch. Không LLM, không Jira.

## WORKING DIR
`/Users/huyenduong/Documents/Dev/Git-lab/frt-agent-os/agentos/tmp/wt-1809`, nhánh `feat/1809-platform-feedback` (cắt từ `origin/ci` @ `1b4210d6`). Chỉ ghi trong worktree này.

## CONTEXT
- Mẫu domain: `services/runtime/issues/` + `services/api/routes_issues.py` + `services/tests/test_issues_api.py` ("Báo sai" T-29 — KHÔNG mở rộng nó, AD-1).
- Upload chuẩn: `services/api/routes_uploads.py::_store_upload_to_object_store` (+ `ObjectStoreWriteError` ⇒ 502), `services/api/_upload_read.py::read_bounded`, `services/infra/object_key_scope.py::tenant_key_prefix`.
- Ràng buộc LOC (hard 500, không có dòng ratchet): `services/api/app.py` 500, `services/api/_app_bootstrap.py` 500, `services/runtime/migrations/__init__.py` 500; `services/api/config_flags.py` 507 = trần ratchet; `services/api/config.py` 1178 = trần. ⇒ router ở `_v2_bootstrap.include_tail_routers`, flag ở `config_flags_extra.py` (493), migration net-0 LOC (AD-2, AD-3).
- pytest: PG-only, chạy như Job trên EKS: `DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash scripts/test-eks.sh <files> -o addopts='' -ra`. FE: `cd services/ui-v2 && npm run check:fe && npm run test`.
- Máy không vào được EKS ⇒ ghi rõ trong handoff stage, KHÔNG dựng PG/docker/kind local (G13), không mock thay E2E.
- Worktree chưa có toolchain (đã kiểm 2026-11-03): không có `.venv` (dùng `../../.venv/bin/{python,ruff}` của checkout chính), không có `services/ui-v2/node_modules` (chạy `npm ci` trong `services/ui-v2` trước stage 1-B/2), không có `scripts/contracts/{node_modules,.venv}` (chạy `bash scripts/contracts/install.sh` trước `make contracts-gen`). Trong các lệnh dưới, `.venv/bin/…` = `../../.venv/bin/…` nếu worktree vẫn chưa có `.venv`.

## OWNER DECISIONS
- Phạm vi giai đoạn 1 (Reviewer Log Pass 0, 2026-11-03 "chốt"): như §Requirements R-1…R-15.
- OQ-1: LLM + Jira (DAA `reqs.frt.vn`) = giai đoạn 2, spec riêng. Trường `ai_category`, `ai_summary`, `jira_key` chỉ dự phòng (nullable, không logic).
- OQ-2…OQ-7 còn mở — KHÔNG làm (không vai trò Keycloak mới, không build-arg SHA, không sửa `redactor_patterns.py`, không hạn lưu, không thông báo, không gợi ý "Báo sai").
- Quyết định tự chủ AD-1…AD-15 trong §Design là ràng buộc cho các agent.

## CONSTRAINTS
G0 · G3 · G4 (đọc module + caller + mẫu trước khi viết; chỉ sửa file trong danh sách của mình) · G5 (budget `routes_*.py` ≤ 400, `*.tsx` ≤ 300, test ≤ 800, khác ≤ 500; env chỉ đọc trong `config_flags_extra.py`; SQL tham số hoá; `Path(name).name`) · P3.3 (route không tiền tố `/api`) · P4 (token ngữ nghĩa, `call()` + TanStack Query, focus trap, mọi chữ qua `t()`; copy không "agent"/"trợ lý"/"archetype"/"op-chain", không hiện "user agent" — dùng "Trình duyệt") · P7.
Cấm: sửa `services/ui-v2/src/lib/http.ts`, `services/runtime/ai/redactor*.py`, `lib/nav.ts`, `services/bff/**`; thêm dep npm/pip; sửa `scripts/.code-health-size-baseline.tsv`. **Không commit / push trong stage.** Fixture chỉ dữ liệu giả (email `user@example.com`, SĐT dạng `0900000000` ghép trong test để không lọt scan).

## STAGES (DAG)

| Node | Agent | Phụ thuộc |
|---|---|---|
| S1-A | Backend (contract → migration → domain → router → pytest) | — |
| S1-B | FE capture/diagnostics modules | — |
| S2-C | FE API client + UI + trang + i18n | S1-A (contract), S1-B (modules) |
| S3-D | Tài liệu người dùng VI/EN | S2-C (nhãn UI) |
| Final | Orchestrator: deploy + E2E + review + scan | S1–S3 |

### Bảng sở hữu file dùng chung (mỗi file đúng 1 chủ)

| File dùng chung | Chủ |
|---|---|
| `contracts/openapi/agentos-core.yaml`, `contracts/generated/**` (chỉ qua `make contracts-gen`) | A |
| `services/api/permissions.py`, `services/tests/test_rbac_matrix.py`, `services/tests/test_tenant_member_converge.py` | A |
| `services/api/config_flags_extra.py`, `services/api/_v2_bootstrap.py` | A |
| `services/runtime/migrations/__init__.py`, `_status_vocab.py`, `_schema_assert.py` | A |
| `services/ui-v2/src/App.tsx`, `components/AppShell.tsx`, `components/ErrorBoundary.tsx` | C |
| `services/ui-v2/src/i18n/vi.json` (chỉ `npm run i18n:extract`), `scripts/fe-i18n-rules.json` | C |
| `docs/guide/user-guide.html`, `docs/guide/agentops-user-guide.html` | D |
| `docs/specs/platform-feedback.html` (§Tasks), `docs/_handoff/platform-feedback-stage-*-done.md` | Orchestrator |

### Stage 1 — song song (A ∥ B, không chung file)
| Agent | Deliverables | FILES TO WRITE | Mẫu / canonical |
|---|---|---|---|
| A | T-1…T-5 | xem sub-prompt A | issues, uploads, chat_attachments, kb.read |
| B | T-6 | `services/ui-v2/src/components/feedback/{screenCapture,screenRecorder,diagnostics,redact,buildInfo}.ts` + `*.test.ts` cùng tên | Web API chuẩn |
- Exit gate A: lệnh trong sub-prompt A, tất cả exit 0 (pytest: không có đỏ mới so với baseline `origin/ci`).
- Exit gate B: `cd services/ui-v2 && npx vitest run src/components/feedback && npx tsc --noEmit -p tsconfig.json && npx eslint src/components/feedback` exit 0.
- Handoff: mỗi agent ghi `docs/_handoff/platform-feedback-stage-1-{a,b}.md`; orchestrator gộp thành `docs/_handoff/platform-feedback-stage-1-done.md` (file đổi · shape API thật · số test · version đã kiểm).

### Stage 2 — C (đọc `platform-feedback-stage-1-done.md`)
| Agent | Deliverables | FILES TO WRITE |
|---|---|---|
| C | T-7…T-10 | xem sub-prompt C |
- Exit gate: `cd services/ui-v2 && npm run check:fe && npm run test && npm run build` exit 0; `.venv/bin/python scripts/error_contract_inventory.py --check-baseline docs/reports/error-contract-inventory.json` exit 0; `wc -l` mọi `*.tsx` mới ≤ 300.
- Handoff: `docs/_handoff/platform-feedback-stage-2-done.md`.

### Stage 3 — D (đọc stage-2-done)
| Agent | Deliverables | FILES TO WRITE |
|---|---|---|
| D | T-11 | `docs/guide/user-guide.html`, `docs/guide/agentops-user-guide.html` |
- Exit gate: `grep -c 'id="feedback"' docs/guide/user-guide.html docs/guide/agentops-user-guide.html` ≥ 1 mỗi file; `grep -ciE "\bagents?\b|trợ lý" <đoạn mới>` = 0; nhãn khớp `services/ui-v2/src/i18n/vi.json` / `en/feedback.json`.
- Handoff: `docs/_handoff/platform-feedback-stage-3-done.md`.

### Final stage — orchestrator
1. Claim/nhãn: `bash scripts/gitlab/claim.sh 1809 --spec platform-feedback --no-worktree` (milestone = slug spec; hook commit-msg kiểm).
2. Deploy: `./scripts/deploy-fast.sh api ui-v2` (không cần `--helm`: không đổi values; flag mặc định bật) → `kubectl --context eks-agentos-dev get pods -n agentos`.
3. E2E qua ingress (P3.4): port-forward `kubectl --context eks-agentos-dev port-forward -n ingress-nginx svc/ingress-nginx-controller 9443:443` + `curl --connect-to dev-agentos.frt.vn:443:127.0.0.1:9443 https://dev-agentos.frt.vn/api/feedback/settings` (401 không token = route đúng; 404 = route lệch). Trình duyệt tự động (tài khoản `tmp/dev-eks/secrets/e2e-users.json`): nút → panel → tải ảnh + mô tả có email giả → "Đã ghi nhận – FB-…" → `/feedback` → admin `PATCH need_info` + trả lời → người báo trả lời → `triaging`. Kiểm bảng `platform_feedback*` có dòng, mô tả đã che, object dưới `tenants/<t>/feedback/`. Chụp/quay thật: chạy tay 1 lần trên Chrome desktop, ghi bằng chứng (headless = `unverified`).
4. Senior review (G8, model mạnh nhất, prompt mẫu ở rules G8) trên `git diff $(git merge-base origin/ci HEAD)..HEAD` + file mới, vòng tới 0 P0–P3.
5. Scan: `bash scripts/secret-scan.sh <file đổi + file mới>` + quét semantic; cập nhật §Tasks ✅/❌ + note issue #1809. Dừng ở trạng thái sẵn sàng commit (commit chỉ khi B yêu cầu sau khi tự test).

## ORCHESTRATOR
re-read spec mỗi stage · chạy stage bằng sub-agent · verify exit gate bằng lệnh (không tin lời kể) · FAIL ⇒ G4.3 trong stage đó · ghi handoff · launch stage kế · cập nhật §Tasks.

## ERROR RECOVERY
agent trả thiếu ⇒ chạy lại đúng phần thiếu · EKS/test-eks không chạy được ⇒ ghi lỗi nguyên văn, không mock · job dài ⇒ background · tra doc không được ⇒ ghi `unverified`.

## FINAL EXIT
T-1…T-11 ✅ (code + test + wired) · E2E qua ingress đạt (hoặc ❌ ghi rõ lý do) · review 0 P0–P1 · scan CLEAN · sẵn sàng commit, chưa commit.

---

## Sub-prompt S1-A — Backend

```text
TASK: T-1…T-5 của spec platform-feedback: contract → migration → domain runtime/feedback → router /feedback → quyền + kill switch + đăng ký → pytest.
WORKING DIR: /Users/huyenduong/Documents/Dev/Git-lab/frt-agent-os/agentos/tmp/wt-1809 (nhánh feat/1809-platform-feedback). Không commit.
CONTEXT: Spec docs/specs/platform-feedback.html (§Requirements R-5…R-14, §Design: data model, API, AD-1…AD-15). Không LLM, không Jira.
  ai_category/ai_summary/jira_key chỉ là cột nullable. Ràng buộc LOC: app.py/_app_bootstrap.py/migrations/__init__.py = 500/500; config_flags.py 507 = trần.
FILES TO READ (trước khi viết):
  .kiro/steering/rules.md (G4, G5, P2.3, P3.2, P3.3) · docs/conventions/api-contract.md §3–§4
  contracts/openapi/agentos-core.yaml: /issues (~3064), /uploads (~3487, UploadForm), Issue (~10128), IssuePage (~10181), PageMeta (~9202), Error (~9106)
  scripts/contracts/gen.sh · Makefile (contracts-gen ~162)
  services/runtime/migrations/{chat_attachments.py,guard_tables.py,_tenant_rls.py,_status_vocab.py,_schema_assert.py,__init__.py (dòng 100-112, 403-410)}
  services/runtime/issues/{__init__.py,store.py} · services/api/routes_issues.py · services/tests/test_issues_api.py
  services/api/routes_uploads.py (_store_upload_to_object_store, _upload_chat_attachment) · services/api/_upload_read.py · services/infra/object_key_scope.py · services/infra/s3_client.py · services/api/config_infra.py (get_s3_bucket_if_set) · services/api/routes_runs_views.py (presign ~229-271)
  services/api/permissions.py · services/api/auth.py (require_permission ~417, require_service_principal ~456, tenant_of ~183, current_principal ~355, make_dev_token ~206) · services/api/authz_evaluator.py (authorize ~119, service ~134)
  services/api/config_flags_extra.py (price_crawler_live) · services/api/routes_kb_ocr.py (import config_flags_extra) · services/api/_v2_bootstrap.py
  services/runtime/ai/redactor.py (RedactionPolicy, Redactor.redact) · services/runtime/memory/typed_store.py (_MEMORY_REDACTION: mẫu dùng ngoài LLM)
  services/runtime/migrations/rbac_implicit_converge.py · services/tests/test_rbac_matrix.py · services/tests/test_tenant_member_converge.py · services/tests/test_fresh_db_migrate_pg.py
FRESHNESS: không dep mới (fastapi, python-multipart, boto3 đã có trong services/requirements.txt). Ghi "0 dep mới" vào handoff.
DELIVERABLES + FILES TO WRITE (chỉ những file này):
  contracts/openapi/agentos-core.yaml                       (tag feedback; 8 operation theo bảng API §Design; schemas Feedback, FeedbackPage(allOf PageMeta),
                                                             FeedbackDetail, FeedbackEvent, FeedbackAttachment, FeedbackSettings, FeedbackCreateForm,
                                                             FeedbackReplyForm, FeedbackTriagePatch, FeedbackCategory/Severity/Status; additionalProperties:false)
  contracts/generated/**                                    (CHỈ qua `make contracts-gen`)
  services/runtime/migrations/platform_feedback.py          (new; STATEMENTS + apply_postgres; SEQUENCE platform_feedback_code_seq; 3 bảng; index; tenant_rls_statements ×3)
  services/runtime/migrations/__init__.py                   (+import, +1 lời gọi sau _apply_guard_tables_postgres; rút chú thích guard 3→1 dòng; tổng ≤ 500)
  services/runtime/migrations/_status_vocab.py              (platform_feedback.status/category/severity, _events.actor_kind/kind, _attachments.kind/status)
  services/runtime/migrations/_schema_assert.py             (REQUIRED_TABLES + 3 bảng)
  services/runtime/feedback/__init__.py                     (new; CATEGORIES, SEVERITIES, STATUSES, TERMINAL, TRANSITIONS (AD-5), giới hạn: MAX_FILES=5,
                                                             MAX_TOTAL_BYTES=50 MiB, MAX_DESCRIPTION=4000, MAX_REPLY=4000, MAX_CONTEXT_BYTES=64 KiB,
                                                             MAX_CONSOLE_ENTRIES=50, MAX_RECORDING_SECONDS=60, ALLOWED_TYPES; lỗi typed
                                                             FeedbackNotFound/FeedbackValidationError/FeedbackConflict/FeedbackTooLarge; count())
  services/runtime/feedback/store.py                        (new; create/read/list_mine/list_triage/add_reply/patch/serialize; keyset cursor như issues;
                                                             1 transaction; store.audit feedback.created|status_changed|replied; reply lúc need_info ⇒ triaging)
  services/runtime/feedback/attachments.py                  (new; kiểm đuôi+content_type+magic bytes (png/jpeg/gif/webp/webm/mp4), text decode UTF-8;
                                                             key = tenant_key_prefix(tenant,"feedback",feedback_id) + f"{attachment_id}-{safe_name}";
                                                             ghi qua routes_uploads._store_upload_to_object_store — import lazy để không vòng)
  services/runtime/feedback/redaction.py                    (new; RedactionPolicy(domain="platform", feature="feedback.intake", mask_identity=True,
                                                             use_presidio_ner=True); redact_text, redact_context (chỉ chuỗi); lỗi ⇒ raise, không nuốt)
  services/api/routes_feedback.py                           (new; APIRouter(prefix="/feedback", tags=["feedback"]); ≤ 400 LOC; cổng feedback_enabled() ⇒
                                                             404 FEEDBACK_DISABLED ở MỌI route; _errors() map lỗi typed; triage dep: p.is_service ⇒ qua,
                                                             ngược lại authz_evaluator.authorize(p,"feedback.triage") ⇒ errors.permission_denied)
  services/api/_feedback_forms.py                           (new; đọc multipart: List[UploadFile] ≤5, read_bounded từng tệp với ngân sách còn lại,
                                                             Path(name).name, từ chối ''/'..'/dot-prefix; parse context JSON ≤ 64 KiB)
  services/api/permissions.py                               (+Permission("feedback.submit", _BASELINE_ROLES, …),
                                                             +Permission("feedback.triage", _ADMIN_ONLY, …, admin_floor=True))
  services/api/config_flags_extra.py                        (+feedback_enabled() đọc AGENTOS_FEEDBACK_ENABLED, mặc định "true"; ≤ 500 LOC)
  services/api/_v2_bootstrap.py                             (lazy `from . import routes_feedback` + app.include_router, kèm 1 dòng chú thích spec)
  services/tests/test_feedback_api.py                       (new; app cục bộ như test_issues_api.py; MinIO giả bằng patch
                                                             services.infra.s3_client.get_s3_client + services.api.config_infra.get_s3_bucket_if_set
                                                             (routes_uploads import 2 hàm này LAZY trong thân hàm, dòng 57-58);
                                                             service principal qua app.dependency_overrides[current_principal])
  services/tests/test_feedback_store.py                     (new; transitions tham số hoá, cursor, cô lập tenant/reporter, redaction)
  services/tests/test_platform_feedback_migration.py        (new; apply 2 lần, bảng + RLS + CHECK tồn tại)
  services/tests/test_rbac_matrix.py                        (_EXPECTED_DEFAULTS +2 khoá; _ADMIN_CLASS + "feedback.triage")
  services/tests/test_tenant_member_converge.py             (BASELINE + "feedback.submit")
  docs/_handoff/platform-feedback-stage-1-a.md              (handoff)
TEMPLATE + CANONICAL PATH + BOUNDARY CONTRACTS:
  Template: issues (store/router/test), chat_attachments (migration), _upload_chat_attachment (upload). Canonical: PgStore get_store(),
  _store_upload_to_object_store, read_bounded, tenant_key_prefix/require_tenant_scoped_key, Redactor, require_permission/authorize,
  tenant_of (fail-closed), store.audit. Tải tệp: presigned 302 (ResponseContentDisposition=attachment) như routes_runs_views, fallback stream + nosniff.
  Boundary: yaml ⇄ router (field-by-field, cùng tên snake_case, enum đủ); DB CHECK ⇄ hằng số domain; multipart field names
  (category, severity, description, context, files / body, files). Không tạo field/endpoint ngoài spec.
EXIT GATE (tất cả exit 0):
  make contracts-gen && make contracts-check
  .venv/bin/ruff check services/api/routes_feedback.py services/api/_feedback_forms.py services/runtime/feedback services/runtime/migrations/platform_feedback.py
  bash scripts/lint-guardrails.sh
  test "$(wc -l < services/runtime/migrations/__init__.py)" -le 500 && test "$(wc -l < services/api/config_flags_extra.py)" -le 500 && test "$(wc -l < services/api/routes_feedback.py)" -le 400
  grep -n "routes_feedback" services/api/_v2_bootstrap.py
  DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash scripts/test-eks.sh services/tests/test_feedback_api.py services/tests/test_feedback_store.py \
    services/tests/test_platform_feedback_migration.py services/tests/test_rbac_matrix.py services/tests/test_tenant_member_converge.py \
    services/tests/test_fresh_db_migrate_pg.py services/tests/test_issues_api.py -o addopts='' -ra
  (EKS không tới được ⇒ ghi nguyên văn lỗi vào handoff, đánh ❌ phần pytest, không dựng PG local.)
HANDOFF: docs/_handoff/platform-feedback-stage-1-a.md — file đổi, operationId + schema thật (dán đoạn yaml), mã lỗi, số test pass/fail, LOC các file giới hạn.
```

## Sub-prompt S1-B — FE capture / diagnostics

```text
TASK: T-6 của spec platform-feedback: module thuần TS không phụ thuộc API — chụp 1 khung, quay ≤60 s, gom ngữ cảnh + console, che dữ liệu, mã build.
WORKING DIR: /Users/huyenduong/Documents/Dev/Git-lab/frt-agent-os/agentos/tmp/wt-1809/services/ui-v2. Không commit.
CONTEXT: Spec §Requirements R-3, R-4, R-6, R-7; §Design AD-7, AD-8, AD-14, bảng G3. Module KHÔNG có chữ hiển thị (không t(), không vi.json):
  lỗi trả mã typed ("unsupported" | "denied" | "cancelled" | "failed"), agent C map sang thông báo.
FILES TO READ: .kiro/steering/rules.md P4 · vite.config.ts (test block) · src/test/setup.ts · src/test/jsdomNodeWeb.ts ·
  src/lib/http.ts (CHỈ đọc — không sửa, không import) · MDN getDisplayMedia + MediaRecorder (kiểm lại trước khi code, G3).
FRESHNESS: 0 dep mới. Ghi vào handoff: getDisplayMedia chỉ secure context + user gesture, không có trên trình duyệt di động; preferCurrentTab
  chỉ Chromium (feature-detect); mime recorder theo isTypeSupported: video/webm;codecs=vp9 → vp8 → video/webm → video/mp4.
DELIVERABLES + FILES TO WRITE (chỉ những file này):
  src/components/feedback/screenCapture.ts   isScreenCaptureSupported(); captureScreenshot(): Promise<{ok:true, blob:Blob(image/png), width, height}
                                              | {ok:false, code}>; video→canvas 1 khung; luôn stop() mọi track (finally).
  src/components/feedback/screenRecorder.ts  isScreenRecordingSupported(); pickRecorderMime(); startRecording({maxSeconds=60, onTick?}) →
                                              {stop(): Promise<Blob>, cancel()}; constraints width 1280/height 720/frameRate 15,
                                              videoBitsPerSecond ~1_500_000; tự dừng ở maxSeconds hoặc track 'ended'; stop mọi track.
  src/components/feedback/redact.ts          redactText(s): che JWT (eyJ…\.eyJ…\.…), Bearer <tok>, (cookie|set-cookie|authorization)\s*[:=]…,
                                              email, SĐT VN (\+?84|0)[35789]\d{8} → "[redacted]"; redactUrl(u): che giá trị query
                                              token|access_token|id_token|refresh_token|code|state|session|sid.
  src/components/feedback/buildInfo.ts       appBuildId(): tên tệp entry đã băm từ <script type="module" src*="/assets/"> (vd index-AbC123.js), không có ⇒ "dev".
  src/components/feedback/diagnostics.ts     installDiagnostics() (idempotent) / uninstallDiagnostics(); ring buffer 50 {level, message≤2000, at};
                                              bọc console.error/warn (gọi tiếp bản gốc), window 'error' + 'unhandledrejection';
                                              collectContext(route) → {url (redactUrl), route, timestamp ISO, user_agent, viewport {w,h},
                                              locale, app_build, console[]} đã che, JSON ≤ 64 KiB (cắt bớt console cũ nhất nếu vượt).
  src/components/feedback/{screenCapture,screenRecorder,redact,buildInfo,diagnostics}.test.ts
  docs/_handoff/platform-feedback-stage-1-b.md (đường dẫn từ repo root)
TEMPLATE + CANONICAL PATH + BOUNDARY CONTRACTS: test cạnh file (vitest, jsdom, mock navigator.mediaDevices / MediaRecorder bằng vi.fn,
  fake timers cho 60 s). Shape collectContext() là boundary với cột JSONB `context` + schema yaml của agent A: tên khoá snake_case như trên — giữ đúng.
  Không đụng file ngoài danh sách. Không raw palette, không fetch.
EXIT GATE: npx vitest run src/components/feedback && npx tsc --noEmit -p tsconfig.json && npx eslint src/components/feedback (exit 0);
  wc -l mỗi file ≤ 500.
HANDOFF: docs/_handoff/platform-feedback-stage-1-b.md — API export từng module (chữ ký), mã lỗi, shape context, số test.
```

## Sub-prompt S2-C — FE client + UI + trang + i18n

```text
TASK: T-7…T-10 của spec platform-feedback: lib/feedbackApi.ts, nút + panel mount trong AppShell, trang /feedback, i18n area feedback.
WORKING DIR: /Users/huyenduong/Documents/Dev/Git-lab/frt-agent-os/agentos/tmp/wt-1809/services/ui-v2. Không commit.
CONTEXT: Đọc docs/_handoff/platform-feedback-stage-1-done.md (shape API thật + export module của B). Spec R-1…R-11, R-14; §Design IA, AD-11…AD-14.
  Agent DUY NHẤT chạy `npm run i18n:extract` và sửa vi.json, App.tsx, AppShell.tsx, ErrorBoundary.tsx, scripts/fe-i18n-rules.json.
FILES TO READ: .kiro/steering/rules.md P4 · docs/conventions/frontend-architecture.md · docs/conventions/ux-design-system.md ·
  src/components/AppShell.tsx · src/App.tsx (RequireAuth ~60-67, catch-all ~132) · src/lib/nav.ts (KHÔNG sửa; navLabel ném lỗi với route ngoài nav) ·
  src/components/ErrorBoundary.tsx · src/main.tsx · src/components/sessions/Modal.tsx · src/components/ui.tsx · src/styles.css (@theme) ·
  src/lib/http.ts (call, ApiError — không sửa) · src/lib/kbLifecycleApi.ts (FormData) · src/lib/teachLessonApi.ts + .test.ts (so với contracts/generated/ts/openapi.ts) ·
  src/pages/SkillTypeProposals.tsx (list + states) · src/components/kb/GateLogTab.test.tsx · src/lib/i18n.ts · src/i18n/enMessages.ts ·
  scripts/check-fe-i18n.mjs + scripts/fe-i18n-rules.json (areas, glossary banned_en) · scripts/lint-copy-jargon.mjs + contracts/naming-map.json (copy_jargon, keep) ·
  src/lib/teachErrors.ts (formatApiError) · scripts/error_contract_inventory.py (FE patterns cần tránh: e.message, setXError(e.raw)).
FRESHNESS: 0 dep mới (React ^19.3.1, @tanstack/react-query ^5.104.5, react-router-dom ^6.28.0 có sẵn).
DELIVERABLES + FILES TO WRITE (chỉ những file này):
  src/lib/feedbackTypes.ts, src/lib/feedbackApi.ts (+ feedbackApi.test.ts: khoá type ⇄ contracts/generated/ts/openapi.ts)
     feedbackApi = { settings, submit(FormData), listMine, get, reply(FormData), attachmentUrl(id, attId) } qua call(); không useQuery trong lib.
  src/components/feedback/feedbackMessages.ts      (defineMessages id "feedback.*": loại, mức độ, 8 trạng thái tiếng Việt, lỗi capture theo mã của B)
  src/components/feedback/FeedbackButton.tsx       (useQuery settings; 404/403/lỗi ⇒ return null; nút fixed bottom-right z-40, aria-label;
                                                    giữ state panel; installDiagnostics() khi mount; ẩn panel trong lúc chụp/quay)
  src/components/feedback/FeedbackPanel.tsx        (Modal size="lg": loại, mức độ, mô tả bắt buộc + aria-describedby, xem trước ngữ cảnh
                                                    (nhãn "Trình duyệt", không "user agent"), cảnh báo ảnh/video có thể chứa dữ liệu,
                                                    nút "Gửi đến team AI", thành công ⇒ "Đã ghi nhận – FB-xxxx" + link /feedback/:id, link "Báo cáo của tôi")
  src/components/feedback/FeedbackAttachments.tsx  (chụp / quay (đếm giây, dừng) / chọn tệp (accept theo settings.limits.allowed_types) / fallback tải ảnh;
                                                    chặn >5 tệp, >50 MB, loại lạ trước khi gửi)
  src/components/feedback/FeedbackTimeline.tsx     (sự kiện created/status_changed/reply, tệp tải được qua attachmentUrl)
  src/pages/MyFeedback.tsx                         (PageHeader, list + Badge trạng thái token ngữ nghĩa, Spinner/ErrorNote/EmptyState, cursor "Xem thêm";
                                                    useParams feedbackId ⇒ Modal chi tiết + form trả lời (+ tệp), invalidateQueries)
  src/components/feedback/*.test.tsx, src/pages/MyFeedback.test.tsx
  src/components/ErrorBoundary.tsx                 (+ prop tuỳ chọn fallback?: ReactNode; không truyền ⇒ y như cũ)
  src/components/AppShell.tsx                      (sau </main>: <ErrorBoundary fallback={null}><FeedbackButton /></ErrorBoundary>)
  src/App.tsx                                      (route /feedback và /feedback/:feedbackId bọc RequireAuth, trước path="*")
  src/i18n/en/feedback.json (new) · ../../scripts/fe-i18n-rules.json (areas.feedback = ["feedback"]) · src/i18n/vi.json (npm run i18n:extract)
  ../../docs/_handoff/platform-feedback-stage-2-done.md
TEMPLATE + CANONICAL PATH + BOUNDARY CONTRACTS: data qua call() + TanStack Query; nav bằng <Link>/useNavigate; style token (bg-card, text-ink,
  border-line, bg-status-*-bg/text-status-*); Modal có sẵn (focus trap); lỗi API hiển thị qua formatter dùng chung, không e.message.
  Boundary: FormData field names = contract (category, severity, description, context=JSON.stringify(collectContext(route)), files[] lặp /
  body, files); snake_case giữ nguyên; enum đủ. Copy EN: "Report a problem", "Send to the AI team", "My reports"; tránh "run" danh từ,
  "worker" trần, "tenant", "agent". Mỗi *.tsx ≤ 300 LOC (tách sub-component nếu cần — chỉ trong components/feedback/).
EXIT GATE: npm run check:fe && npm run test && npm run build (exit 0);
  (cd ../.. && .venv/bin/python scripts/error_contract_inventory.py --check-baseline docs/reports/error-contract-inventory.json);
  wc -l src/components/feedback/*.tsx src/pages/MyFeedback.tsx (mỗi file ≤ 300); git diff --stat chỉ chứa file trong danh sách.
HANDOFF: docs/_handoff/platform-feedback-stage-2-done.md — file đổi, nhãn VI/EN cuối cùng (cho D), số test, ảnh chụp (nếu có) đọc qua sub-agent (G12).
```

## Sub-prompt S3-D — Tài liệu người dùng

```text
TASK: T-11 của spec platform-feedback: thêm mục "Báo lỗi & góp ý" (VI) / "Report a problem" (EN).
WORKING DIR: /Users/huyenduong/Documents/Dev/Git-lab/frt-agent-os/agentos/tmp/wt-1809. Không commit.
CONTEXT: đọc docs/_handoff/platform-feedback-stage-2-done.md (nhãn UI cuối cùng). Spec R-15, IA §Design.
FILES TO READ: docs/guide/user-guide.html (cấu trúc group/section, mục lục, callout role/tip) · docs/guide/agentops-user-guide.html ·
  services/ui-v2/src/i18n/en/feedback.json · services/ui-v2/src/i18n/vi.json (id feedback.*).
FILES TO WRITE: docs/guide/user-guide.html · docs/guide/agentops-user-guide.html — mỗi file 1 <section id="feedback" class="feature"> trong nhóm
  "Bắt đầu"/tương đương + 1 dòng mục lục: mở nút, chọn loại/mức độ, chụp/quay/đính kèm (giới hạn 5 tệp/50 MB/60 s, di động chỉ tải ảnh),
  ngữ cảnh tự gom + dữ liệu được che, mã FB-xxxx, trang /feedback, 8 trạng thái, trả lời khi "Cần thêm thông tin"; callout quyền
  (mọi người dùng; tắt bởi quản trị ⇒ không thấy nút).
EXIT GATE: grep -c 'id="feedback"' docs/guide/user-guide.html docs/guide/agentops-user-guide.html (≥1 mỗi file); đoạn mới không chứa
  "agent"/"trợ lý"; nhãn khớp i18n.
HANDOFF: docs/_handoff/platform-feedback-stage-3-done.md.
```
