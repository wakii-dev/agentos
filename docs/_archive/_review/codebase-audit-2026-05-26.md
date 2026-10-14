# Codebase Audit Report — Refactor Plan

**Ngày:** 2026-05-26
**Phạm vi:** toàn bộ `services/` (backend Python + UI), ~470 file Python
**Bối cảnh:** vừa hoàn thành chuẩn hoá LLM gateway (`LLMService`) — báo cáo này dùng cùng phương pháp để tìm các duplicate/anti-pattern còn lại.

---

## Critical — fix ngay (security + bypass auth)

### C1. Path traversal trong upload endpoint
- **File:** [services/api/app.py:577](../../services/api/app.py)
- **Vấn đề:** `file.filename` được ghép thẳng vào `folder / file.filename` không sanitize. Client gửi `filename="../../../etc/passwd"` có thể ghi đè file ngoài `UPLOAD_DIR/<user>/<id>/`.
- **Impact:** arbitrary file write trên pod API.
- **Fix:**
  - `Path(file.filename).name` để bỏ component path.
  - Reject empty / `..` / hidden file.
  - Validate content-type whitelist.
  - Thêm size limit (route `/v1/teams` đã có `_MAX_FILE_SIZE = 10MB` ở [routes_teams.py:55](../../services/api/routes_teams.py) — dùng cùng hằng số).

### C2. CORS quá rộng + `allow_credentials=True`
- **File:** [services/api/app.py:195-201](../../services/api/app.py)
- **Vấn đề:** `allow_methods=["*"]` + `allow_headers=["*"]` + `allow_credentials=True` là anti-pattern. Bất kỳ origin được listed nào có thể gửi credentialed cross-origin với bất kỳ method/header. Default fallback list là dev origin.
- **Fix:**
  - Liệt kê method cụ thể: `["GET", "POST", "PUT", "DELETE", "PATCH"]`.
  - Liệt kê header: `["Authorization", "Content-Type", "X-Request-Id"]`.
  - Fail-fast nếu env `AGENTOPS_CORS_ORIGINS` không set ở prod.

### C3. `AGENTOPS_DEV_AUTH` default = True + JWT secret hardcoded
- **File:** [services/api/config.py:18](../../services/api/config.py), [services/api/auth.py:118-135](../../services/api/auth.py)
- **Vấn đề:** Pydantic default `dev_auth: bool = True` và `dev_jwt_secret = "dev-secret-do-not-use-in-prod-xx"`. Nếu Helm misconfig (env không set hoặc set sai), API sẽ accept HS256 dev tokens với secret đã commit vào source → **bypass auth toàn hệ thống**.
- **Fix:**
  - Bỏ default cho `dev_auth` — ép phải set env tường minh.
  - Refuse boot nếu `DEV_AUTH=1` AND `ENVIRONMENT in {prod, staging}`.
  - Refuse boot nếu `dev_jwt_secret == "dev-secret-do-not-use-in-prod-xx"` AND `DEV_AUTH=1`.
  - Xoá hằng số khỏi source — phải đến từ env.

### C4. WebSocket auth hardcode roles 2 nơi
- **File:** [services/api/app.py:1111](../../services/api/app.py), [services/api/app.py:3572](../../services/api/app.py)
- **Vấn đề:** Hardcode `["finance.tax_lead", "platform.admin"]` lặp 2 chỗ và **không gọi qua `require_role`** → skip closed-set validation từ `VALID_ROLES`. Thêm role mới phải sửa 2 chỗ.
- **Fix:** Tách helper `_ws_require_roles(*allowed)` dùng chung. Validate role thuộc `VALID_ROLES`.

---

## High — nên fix sớm (architecture)

### H1. `services/api/app.py` 3937 dòng, 92 endpoints
- **File:** [services/api/app.py](../../services/api/app.py)
- **Vấn đề:** vi phạm SoC. Khó review, khó test, merge conflict liên tục.
- **Plan tách (theo cụm endpoint):**
  | Router mới | Endpoints | LOC ước tính |
  |---|---|---|
  | `routes_recording.py` | `/v1/agents/*/recordings/*` (11) — block 3162-3656 | ~500 |
  | `routes_runs.py` | `/runs*` (13) | ~600 |
  | `routes_workflows.py` | `/workflows*` (12) | ~500 |
  | `routes_sessions.py` | `/sessions*` (6) | ~250 |
  | `routes_agents.py` | `/agents*` (6) | ~300 |
  | `routes_inbox.py` | `/inbox*` (8) | ~350 |
  | `routes_templates.py` | `/templates*` (8) | ~300 |
  | `routes_ai.py` | `/ai/*` (4) | ~300 |
  | `routes_policies.py` | `/policies*` + `/approvals*` (6) | ~250 |
- **Mục tiêu:** `app.py` < 400 dòng, chỉ còn bootstrap + lifecycle + include_router.
- **Pattern tham khảo:** [routes_teams.py](../../services/api/routes_teams.py), [routes_builder_v3.py](../../services/api/routes_builder_v3.py).

### H2. Duplicate Anthropic health-check
- **File:** [services/runtime/agents/router.py:69-82](../../services/runtime/agents/router.py)
- **Vấn đề:** sao chép gần nguyên văn `LLMService.health_check` ([llm_service.py:352-371](../../services/runtime/ai/llm_service.py)). Cùng URL/header/timeout/status code. Fork **sau khi** đã centralize LLM.
- **Fix:** `router.py` gọi `LLMService().health_check()`. Xoá nhánh duplicate.

### H3. Duplicate S3 client instantiation 6 chỗ
- **Files:**
  - [services/api/app.py:142](../../services/api/app.py)
  - [services/api/app.py:160](../../services/api/app.py)
  - [services/runtime/browser_worker.py:101](../../services/runtime/browser_worker.py)
  - [services/runtime/activities/tax.py:169](../../services/runtime/activities/tax.py)
  - [services/runtime/activities/_s3.py:19](../../services/runtime/activities/_s3.py)
  - [services/api/teams_storage.py:36](../../services/api/teams_storage.py)
- **Vấn đề:** Mỗi nơi lặp `boto3.client("s3", endpoint_url=..., ...)`. Rotate creds hoặc đổi region phải sửa 6 chỗ.
- **Fix:** Tạo `services/infra/s3_client.py` với 2 hàm:
  ```python
  def s3_internal() -> boto3.client: ...  # internal endpoint
  def s3_presign() -> boto3.client: ...   # public endpoint for presigned URL
  ```
- **Pattern:** y hệt `LLMService` — 1 gateway, mọi caller đi qua.

### H4. Hardcoded production URLs rải rác
- **Files:**
  - [services/domain/tax_reconciliation/bi_client.py:9](../../services/domain/tax_reconciliation/bi_client.py) — `BI_BASE = "https://bi.fptshop.com.vn"`
  - [services/domain/tax_reconciliation/einvoice/portal.py:19](../../services/domain/tax_reconciliation/einvoice/portal.py) — `PORTAL_ORIGIN`
  - [services/domain/tax_reconciliation/cqt_client.py:11](../../services/domain/tax_reconciliation/cqt_client.py) — `BASE_URL`
  - [services/domain/tax_reconciliation/chains/fptshop.py:43-44](../../services/domain/tax_reconciliation/chains/fptshop.py)
  - [services/domain/tax_reconciliation/chains/longchau.py:60-61](../../services/domain/tax_reconciliation/chains/longchau.py)
- **Vấn đề:** không qua env hoặc tenant config → không thể chuyển sang staging mà không sửa code.
- **Fix:** chuyển vào `tenant_config` (per-tenant) hoặc env nhóm `AGENTOPS_EXTERNAL_*` (global default).

### H5. `os.environ.get(...)` rải rác — 103 chỗ, 44 env vars
- **Vấn đề:** `Settings` ([config.py:17](../../services/api/config.py)) chỉ cover ~15 vars. Còn lại đọc trực tiếp khắp codebase: `LLM_MODEL_*`, `ANTHROPIC_API_KEY`, `BROWSER_WORKER_INTERNAL_TOKEN`, `OTEL_*`, `AGENTOPS_BROWSER_*`, `FRTAI_PORTAL_*`, `REDIS_URL`, v.v.
- **Fix:**
  - Extend `Settings` để cover **toàn bộ** env vars.
  - Thêm CI guard (grep) cấm `os.environ.get` ngoài `config.py` / `llm_service.py` model-constant block.
  - Document env vars trong `docs/devops-deployment/`.

### H6. `get_run_agent_work` 255 dòng
- **File:** [services/api/app.py:1330-1585](../../services/api/app.py)
- **Vấn đề:** endpoint dài nhất, gộp DB query + serialization + filtering + grouping. Khó test, khó review.
- **Fix:** tách thành service class `RunAgentWorkService` với các method nhỏ: `_fetch_runs`, `_serialize_artifacts`, `_filter_by_role`, `_group_by_step`.

### H7. JWT decode without verification
- **File:** [services/api/auth.py:163](../../services/api/auth.py)
- **Vấn đề:** `jwt.decode(..., options={"verify_signature": False})` để lấy profile. Logic đúng (token vừa lấy từ Keycloak trusted) nhưng pattern dễ bị copy nhầm sang chỗ khác.
- **Fix:** thêm comment block giải thích lý do; hoặc decode bằng JWKS luôn cho nhất quán.

### H8. `_store._conn()` / `_exec` / `_fetchall` gọi 122 lần ở API layer
- **Files:** [services/api/app.py:256](../../services/api/app.py) và nhiều nơi.
- **Vấn đề:** tên có `_` = private theo convention Python nhưng cả `routes_*.py` đều dùng. Chỉ có repo layer cho 3 entity (`tasks`, `workflow_drafts`, `policy_decisions`); còn lại SQL trộn trong endpoint.
- **Fix:** mở rộng `services/repos/` cho `workflows`, `agents`, `workflow_schedules`, `runs`, `sessions`, `inbox_items`. Ẩn `_store._*` thành module-internal.

---

## Medium — kỹ thuật nợ

### M1. 182 `except Exception` nuốt lỗi
- **Ví dụ:** [services/api/app.py:88-117](../../services/api/app.py) — 4 migration step đều `try/except Exception: warning`. Khi migration phase 4B thất bại, API vẫn boot và endpoint inbox sẽ 500 lúc query thay vì fail-fast.
- **Fix:** distinguish "migration đã apply" (idempotent, OK) vs "lỗi thực sự" (fail boot).

### M2. LLM retry không có jitter
- **File:** [services/runtime/ai/llm_service.py:261](../../services/runtime/ai/llm_service.py)
- **Vấn đề:** `time.sleep(min(2 ** attempt * 0.5, 4.0))` — deterministic backoff → thundering-herd khi circuit cùng reopen.
- **Fix:** `+ random.uniform(0, 0.5)`.

### M3. Circuit breaker per-process in-memory
- **File:** [services/runtime/ai/llm_service.py:91-121](../../services/runtime/ai/llm_service.py)
- **Vấn đề:** 3 API pod → 3 breaker riêng, threshold thực tế = 5×3. Pod restart = reset.
- **Fix:** chuyển sang Redis-backed (đã có `REDIS_URL`).

### M4. OTel default endpoint giả định k8s namespace
- **File:** [services/api/app.py:54-57](../../services/api/app.py)
- **Vấn đề:** default `http://otel-opentelemetry-collector.ho-agentops-infra:4317`. Local dev / unit test không có cluster sẽ retry và spam log.
- **Fix:** default `None` → tắt OTel; chỉ enable nếu env set.

### M5. 2 rate limiter song song
- **Files:** [services/api/routes_teams.py:30-49](../../services/api/routes_teams.py) (in-memory dict), [services/api/middleware/rate_limiter.py:42](../../services/api/middleware/rate_limiter.py) (Redis-backed).
- **Vấn đề:** multi-pod thì in-memory không enforce thực sự.
- **Fix:** chuyển `routes_teams` sang dùng `RateLimiter` chung.

### M6. Migration chạy mỗi lần boot
- **File:** [services/api/app.py:88-117](../../services/api/app.py)
- **Vấn đề:** idempotent nhưng vẫn chạy `ensure_*` 4 lần mỗi boot. 10 pod khởi động đồng thời = contention.
- **Fix:** chuyển sang Helm pre-install/upgrade hook.

### M7. Không có Prometheus metrics
- **Vấn đề:** `prometheus_client` 0 kết quả. Chỉ có `_LLM_INVOCATION_COUNT` dict private + OTel span. Không expose `/metrics`.
- **Fix:** thêm `prometheus_fastapi_instrumentator`. Expose: request count/latency/error, LLM token usage, breaker state, DB pool stats.

### M8. SQLite fallback còn sót
- **File:** [services/runtime/session_vault.py:81-117](../../services/runtime/session_vault.py)
- **Vấn đề:** vi phạm rule "no SQLite shortcut" trong project memory.
- **Fix:** xoá nhánh SQLite hoàn toàn — Postgres bắt buộc.

### M9. Sleep cố định không backoff
- **File:** [services/runtime/browser_session.py:80-103](../../services/runtime/browser_session.py)
- **Vấn đề:** `await asyncio.sleep(1.5/2.0/1.0)` không có jitter/giới hạn retry rõ.
- **Fix:** dùng `tenacity` hoặc helper retry với exponential backoff.

---

## Low — nice-to-have

- **L1.** `_health_cache` module-level mutable không lock — [llm_service.py:142](../../services/runtime/ai/llm_service.py). Impact thấp.
- **L2.** `SEED_USERS` password cleartext `"demo"` — [auth.py:48-100](../../services/api/auth.py). Chỉ active khi DEV_AUTH=1 nhưng nên hash.
- **L3.** Mock function quá dài: `_mock_compose` 390 dòng [team_composer.py:127](../../services/runtime/ai/team_composer.py), `_mock_analyze` 174 dòng [job_analyzer.py:128](../../services/runtime/ai/job_analyzer.py). Tách thành fixture JSON.
- **L4.** `LLMResponse` frozen, `complete_with_tool` tạo bản copy chỉ để thêm `tool_input` — [llm_service.py:317-325](../../services/runtime/ai/llm_service.py). Có thể thêm field optional vào `complete()` luôn.

---

## Tổng kết

### Điểm mạnh
- `LLMService` refactor mới rất sạch — verified chỉ còn 1 `messages.create` ngoài (là health-check `httpx`).
- Auth `VALID_ROLES` closed-set enforce ở import time — pattern tốt.
- UI có `lib/api.ts` centralized, `tsconfig.json` strict mode, dùng React Query.
- Test marker system (`real`, `network`, `security`, `requires_pgvector`) thiết kế bài bản, default skip `real`.
- Redactor + injection_defense dùng nhất quán ở các AI feature lớn.

### Điểm yếu
- `app.py` 3937 dòng — khối khó refactor; recording-studio nên tách trước.
- Config fragment: `Settings` vs 44 `os.environ.get` rải rác; 6 chỗ tạo S3 client trùng.
- 2 booby trap nguy hiểm prod: `dev_auth=True` default + JWT secret hardcode trong source.
- CORS + upload validation lỏng — **exploitable**, không phải nợ kỹ thuật xa.
- Observability thiếu Prometheus metric → khó alert.

---

## Roadmap đề xuất

### Sprint 1 — Security hardening (1-2 ngày) ⚡
1. C1 — fix path traversal `/uploads`
2. C2 — siết CORS
3. C3 — fail-fast `DEV_AUTH=1` ở prod, xoá JWT secret hardcoded
4. C4 — đồng nhất WS auth helper

### Sprint 2 — Infra centralization (1-2 ngày)
1. H3 — `services/infra/s3_client.py` (pattern LLMService)
2. H5 — mở rộng `Settings` cover toàn bộ env vars + CI guard
3. H2 — bỏ duplicate health-check trong router.py
4. H4 — chuyển hardcoded URLs sang env/tenant config

### Sprint 3 — Tách `app.py` (3-5 ngày)
Thứ tự ưu tiên (theo cụm khó tách nhất → dễ nhất):
1. `routes_recording.py` (block mới, ít coupling)
2. `routes_ai.py` (đã có pattern qua LLMService)
3. `routes_inbox.py`, `routes_templates.py`
4. `routes_runs.py`, `routes_workflows.py`, `routes_sessions.py`, `routes_agents.py`
5. `routes_policies.py`

Mỗi router xong → chạy full test → commit riêng.

### Sprint 4 — Observability + quality (2-3 ngày)
1. M7 — Prometheus metrics
2. M3 — Redis-backed circuit breaker
3. M5 — đồng nhất rate limiter
4. M6 — chuyển migration sang Helm hook
5. M1 — phân loại lỗi migration boot
6. H8 — mở rộng repo layer

### Sprint 5 — Cleanup (1 ngày)
- M2, M4, M8, M9, L1-L4

---

## Phụ lục — Tham chiếu pattern

### Pattern "1 gateway, mọi caller đi qua" (đã áp dụng thành công cho LLM)

```
caller → Gateway.method(feature=..., tier=...)
              │
              ├── routing/tier lookup
              ├── retry + circuit breaker
              ├── audit/OTel
              └── single API call
```

Áp dụng tiếp cho:
- **S3** → `S3Gateway` (H3)
- **Temporal** → `TemporalGateway`
- **Redis** → `RedisGateway`
- **Keycloak** → `KeycloakGateway` (đã có 1 phần ở `auth.py`)
- **External HTTP** (BI, CQT, e-invoice portal) → mỗi domain 1 gateway, đọc URL từ tenant config (H4)

### Pattern "env qua Settings, không qua os.environ.get rải rác"

```python
# services/api/config.py
class Settings(BaseSettings):
    # LLM
    llm_model_light: str = "claude-haiku-4-5-20251001"
    llm_model_standard: str = "claude-sonnet-4-6"
    llm_model_heavy: str = "claude-opus-4-7"
    anthropic_api_key: str  # required

    # Infra
    redis_url: str
    s3_endpoint_internal: str
    s3_endpoint_presign: str

    # Observability
    otel_endpoint: str | None = None

    # External
    bi_base_url: str
    portal_origin: str
    cqt_base_url: str

    model_config = SettingsConfigDict(env_prefix="AGENTOPS_", ...)
```

Caller:
```python
from services.api.config import get_settings
settings = get_settings()
client = boto3.client("s3", endpoint_url=settings.s3_endpoint_internal, ...)
```

CI guard:
```bash
# Prevent os.environ.get outside config.py
git diff --name-only HEAD~1 | xargs grep -l "os\.environ\.get\|os\.getenv" \
  | grep -v "services/api/config.py" \
  && exit 1
```
