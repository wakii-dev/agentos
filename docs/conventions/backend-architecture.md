# Backend Architecture Convention

> Single source of truth cho mọi công việc BE trong `services/api/`, `services/runtime/`, và `infra/helm/`.
> Plan gốc: [roadmap-reset-master-plan.html](../plans/roadmap-reset-master-plan.html) §5 Stream B (W2.1-A)
> SDD: [roadmap-reset-master-sdd.html](../design/roadmap-reset-master-sdd.html) §W2.1-A
> Audit-based per LOCK-3: mọi pattern dưới đây được codify từ code đang chạy, không phải aspirational.

---

## 1. Stack & Versions (pinned)

Pinned floor versions hiện đang chạy. Latest stable column được Context7-verified ngày 2026-05-20 (qua `resolve-library-id`). Convention layer KHÔNG bump major mà không có ADR.

| Library | Floor (`services/requirements.txt`) | Latest stable (Context7) | Status | Purpose |
|---------|-------------------------------------|--------------------------|--------|---------|
| `fastapi` | `>=0.110` (line 1) | `0.128.0` | OK, allow upgrade in W2.x | HTTP framework, DI, validation |
| `starlette` | `>=0.37.2,<0.39` (line 2) | tracks FastAPI | OK | ASGI primitives, middleware base |
| `uvicorn[standard]` | `>=0.27` (line 3) | OK | OK | ASGI server (prod via `uvicorn services.api.app:app`) |
| `pydantic` | `>=2.5` (line 6) | 2.x | OK | Request/response models (v2 API) |
| `pydantic-settings` | `>=2.5` (line 7) | 2.x | OK | Env-driven Settings (`services/api/config.py:17`) |
| `pyjwt[crypto]` | `>=2.8` (line 5) | 2.x | OK | JWT decode/encode + Keycloak JWKS |
| `psycopg[binary]` | `>=3.2` (line 12) | `3.2.10` | OK — v3 API current | Postgres driver (sync, dict_row factory) |
| `temporalio` | `>=1.7` (line 13) | 1.x current | OK | Workflow + worker SDK |
| `boto3` | `>=1.35` (line 14) | 1.x | OK | S3/MinIO client |
| `opentelemetry-sdk` | `>=1.27` (line 15) | 1.x | OK | OTLP tracer provider |
| `opentelemetry-exporter-otlp` | `>=1.27` (line 16) | 1.x | OK | OTLP gRPC exporter |
| `opentelemetry-instrumentation-fastapi` | `>=0.48b0` (line 17) | 0.48b+ | OK | Auto-instrumentation of FastAPI app |
| `httpx` | `>=0.27` (line 10) | OK | OK | Outbound HTTP (Keycloak ROPC, integrations) |
| `cryptography` | `>=42.0` (line 11) | OK | OK | Session vault encryption |
| `pandas` | `>=2.0` (line 8) | 2.x | OK | Upload preview, tax workbook ops |
| `polars` | `>=1.32` (line 25) | 1.x | OK | Optional perf backend (`extras=[polars]`) |
| `pytest-timeout` | `>=2.3` (line 20) | OK | OK | Test runner (pytest implicit via these plugins) |
| `pytest-rerunfailures` | `>=14.0` (line 21) | OK | OK | Flaky-test rerun |
| `playwright` | `==1.59.0` (line 22) | 1.x | OK | Browser session capture (`services/runtime/browser_session.py`) |

**Rule:** Không upgrade major version mà không có ADR. Khi touching code, prefer the existing API (no migration to deprecated patterns). Patch/minor OK.

✅ Correct — pin in `requirements.txt`:
```text
fastapi>=0.110
psycopg[binary]>=3.2
temporalio>=1.7
```

❌ Anti-pattern — unbounded `>=0` or wildcard:
```text
fastapi          # no version floor → CI flakes on breaking minor
temporalio>=0    # essentially "anything" → workflow contract drift
```

---

## 2. FastAPI patterns

### 2.1 Dependency injection (`Depends(...)`)

Mọi endpoint nhạy cảm phải declare auth qua `Depends(current_principal)` hoặc `Depends(require_permission("<key>"))`. Source-of-truth: [`services/api/auth.py:173-242`](../../services/api/auth.py).

✅ Correct — Bearer-gated endpoint:
```python
# services/api/app.py:186-189
@app.get("/auth/me")
async def auth_me(p: Principal = Depends(current_principal)) -> dict:
    return {"username": p.username, "email": p.email, "name": p.name,
            "roles": p.roles, "groups": p.groups}
```

✅ Correct — role-gated mutation endpoint:
```python
# services/api/app.py:304-309
@app.post("/runs")
async def start_run(
    req: RunRequest,
    p: Principal = Depends(require_role("finance.tax_lead", "finance.operator",
                                        "platform.admin")),
) -> dict:
    ...
```

❌ Anti-pattern — mutation/sensitive endpoint without auth gate (illustrative; the historical `GET /api/inbox` gap was closed by Wave 1 Stream A 2026-05-20, commit `ed5c516`):
```python
# Anti-pattern — DO NOT ship a sensitive endpoint without auth dep
@app.get("/api/inbox")
async def get_inbox() -> list[dict]:
    # ❌ no Depends(current_principal) — would be caught today by
    #    scripts/check-be-auth.mjs (be-checks CI gate) + empty allowlist
    ...
```

**Rule:** Mọi route mutate state PHẢI có `require_permission("<key>")`. Read-only routes có thể dùng `current_principal` only. Routes hoàn toàn thiếu auth = blocked by `scripts/check-be-auth.mjs` (CI gate) — allowlist is empty (Wave 1 P4 closed all 9 historical gaps; see ADR-0006 §Gap closure 2026-05-20).

### 2.2 Response models / Pydantic v2

Request bodies dùng `BaseModel` (Pydantic v2). Optional fields dùng `X | None = None` (PEP 604), không `Optional[X]`.

✅ Correct:
```python
# services/api/app.py:421-427
class ApprovalDecision(BaseModel):
    status: str  # approved | rejected
    comment: str | None = None
    reason_category: str | None = None
    reason_note: str | None = None
```

❌ Anti-pattern — pre-PEP-604 typing in new code:
```python
from typing import Optional
class ApprovalDecision(BaseModel):
    comment: Optional[str] = None   # legacy; mixed style in repo
```

**Rule:** Response = `dict` hoặc explicit `list[dict]` annotation. Không return `BaseModel` instance trực tiếp trừ khi có serializer reason — vì historical bodies trong repo đều `-> dict`.

### 2.3 Error envelope

FastAPI mặc định raise `HTTPException(status_code, detail)`; client nhận `{"detail": "<string>"}`. Toàn bộ `services/api/app.py` follow shape này — KHÔNG có custom error envelope.

✅ Correct — codify the actual shape:
```python
# services/api/app.py:218
raise HTTPException(404, "workflow not found")

# services/api/app.py:339
raise HTTPException(500, f"failed to start workflow: {exc}")
```
→ Response: `{"detail": "workflow not found"}` với HTTP 404.

❌ Anti-pattern — invent envelope not in repo:
```python
return {"error": {"code": "WF_404", "message": "..."}, "ok": False}  # KHÔNG dùng — không có endpoint hiện tại trả format này; sẽ break client expecting `detail`.
```

**Rule:** Status code phải semantic — `400` validation, `401` missing/invalid auth, `403` role denied, `404` resource not found, `409` conflict (e.g. `approval already decided` — see `app.py:440`), `500` unexpected. Detail = single human-readable string. Khi nào cần structured error → ADR + breaking change.

### 2.4 Endpoint naming + nesting depth

- Path nesting tối đa 3 levels (e.g. `/api/templates/{tid}/drafts/{did}/publish` — `app.py:1256`).
- Mix `/runs/...` (legacy) và `/api/runs/...` (newer) tồn tại — convention: **new endpoints phải dùng `/api/` prefix**. Legacy paths giữ nguyên cho backward-compat.
- Verbs trong path = `cancel`, `decide`, `revoke`, `capture`, `publish`, `validate`, `dry-run` (POST sub-resource).
- IDs dùng `{noun_id}` style: `{run_id}`, `{approval_id}`, `{artifact_id}`, `{session_id}`, `{wf_id}`, `{tid}`, `{did}`, `{invocation_id}`.

✅ Correct — new endpoint:
```python
@app.get("/api/runs/{run_id}/audit")    # 3 levels
@app.post("/api/templates/{tid}/drafts")  # 3 levels
```

❌ Anti-pattern:
```python
@app.get("/runs/{run_id}/steps/{step_id}/approvals/{approval_id}/comments")  # 5 levels — refactor to query params
```

**Rule:** Nesting > 3 → flatten với query params hoặc separate endpoint.

---

## 3. Temporal activity patterns

Source-of-truth: [`services/runtime/worker.py`](../../services/runtime/worker.py), [`services/runtime/workflow.py`](../../services/runtime/workflow.py), [`services/runtime/activities/__init__.py`](../../services/runtime/activities/__init__.py).

### 3.1 Registration

Activities đăng ký qua decorator pattern + worker wrap.

✅ Correct — activity registration trong `activities/`:
```python
# services/runtime/activities/__init__.py:8-15
REGISTRY: dict[str, ActivityFn] = {}

def register(name: str):
    def deco(fn: ActivityFn) -> ActivityFn:
        REGISTRY[name] = fn
        return fn
    return deco
```

Worker tự động wrap toàn bộ `REGISTRY` qua `@activity.defn(name=...)`:

```python
# services/runtime/worker.py:36-45
for name, fn in REGISTRY.items():
    def _make(name=name, fn=fn):
        @activity.defn(name=name)
        async def _wrapped(payload: dict) -> dict:
            ...
```

❌ Anti-pattern — module-level `@activity.defn` (collides với Temporal sandbox restrictions, breaks workflow determinism check):
```python
# DO NOT DO THIS at module top-level inside activities/
from temporalio import activity

@activity.defn
async def fetch_tax_sources(ctx, **kwargs):
    ...
```

**Rule:** Activity functions trong `activities/*.py` PHẢI dùng `@register("name")` decorator. Wrap with `@activity.defn` chỉ trong `worker.py`.

### 3.2 Lazy imports

External libs nặng (boto3 → urllib3 → http.client) phải lazy-import bên trong function, không top-level. Lý do: Temporal sandbox restrict dynamic class creation tại import time.

✅ Correct — pattern verified at [`services/runtime/activities/_s3.py:17-25`](../../services/runtime/activities/_s3.py):
```python
def _client():
    import boto3  # lazy: keep top-level clean for Temporal sandbox
    return boto3.client("s3", ...)
```

❌ Anti-pattern — top-level boto3 import in an activity module:
```python
import boto3  # ❌ breaks Temporal workflow sandbox loading

def _client():
    return boto3.client("s3")
```

**Rule:** Mọi top-level import trong `services/runtime/activities/*.py` PHẢI là stdlib hoặc small pure-Python lib. Boto3, anthropic, playwright, langgraph → lazy-import inside functions.

### 3.3 Activity input/output dataclasses

Activities nhận `payload: dict` và trả `dict`. Internal "context" keys dùng underscore prefix (`_run_id`, `_inputs`, `_approval_id`, `_correlation_id`) — Temporal-side workflow code pops trước khi forward.

✅ Correct — input/output:
```python
# services/runtime/worker.py:40-48
async def _wrapped(payload: dict) -> dict:
    run_id = payload.pop("_run_id", None)
    workspace = payload.pop("_workspace", None) or ...
    initiator = payload.pop("_initiator", None)
    task_id = payload.pop("_task_id", None) or name
    ...
```

❌ Anti-pattern — positional args in `@activity.defn`:
```python
@activity.defn
async def fetch_tax(run_id: str, workspace: str, initiator: str):  # ❌ — breaks payload-dict contract; workflow.py always passes 1 dict.
    ...
```

**Rule:** Activities signature = `async def f(payload: dict) -> dict`. Underscore-prefixed keys = framework metadata, không expose ra DSL inputs.

### 3.4 Retry policy

Defaults verified at [`services/runtime/workflow.py:30-39`](../../services/runtime/workflow.py):

| Class | Retry policy |
|-------|--------------|
| External portal fetch (`fetch_tax_sources`, `fetch_cqt_sources`, `fetch_bi_source`, `fetch_einvoice_sources`) | `initial_interval=2min`, `maximum_interval=15min`, `maximum_attempts=3`, `non_retryable=[PermissionError, ValueError]` |
| Default (all other activities) | `maximum_attempts=3` |

Timeouts verified at [`services/runtime/workflow.py:102-117`](../../services/runtime/workflow.py):

| Activity class | `start_to_close_timeout` | `heartbeat_timeout` |
|----------------|--------------------------|---------------------|
| BI fetch (`fetch_bi_source`) | 2 hours | 90 min |
| CQT fetch (`fetch_tax_sources`, `fetch_cqt_sources`) | 1 hour | 10 min |
| Other external fetch | 30 min | 10 min |
| Default | 10 min | 30s |

✅ Correct — explicit policy per activity class:
```python
result = await workflow.execute_activity(
    activity_name, resolved,
    start_to_close_timeout=_activity_timeout(activity_name),
    heartbeat_timeout=_heartbeat_timeout(activity_name),
    retry_policy=_retry_policy_for(activity_name),
)
```

❌ Anti-pattern — no retry policy, no timeout (Temporal will use server defaults that may not match):
```python
await workflow.execute_activity("fetch_bi_source", payload)  # ❌ — will timeout at server default (~10s)
```

**Rule:** Long-running external fetches PHẢI declare timeout > 10min và set `non_retryable_error_types` cho fail-fast cases (auth, validation).

### 3.4 Workflow versioning & determinism (`RunWorkflow`)

`RunWorkflow` ([`services/runtime/workflow.py`](../../services/runtime/workflow.py)) is replayed by Temporal: when a worker recovers an in-flight workflow it re-executes the workflow body and the produced command sequence MUST match the recorded history. Any change to the workflow body that alters that sequence (reordering activities, adding/removing a step, changing args, changing branch order) breaks replay of workflows already running → **non-determinism error**.

**Rule:** Any behavioral change to the `RunWorkflow` body MUST be gated with `workflow.patched(...)` (Context7-verified current SDK API, temporalio 1.27.2 — `workflow.patched` / `workflow.deprecate_patch` are the supported mechanism). Never edit the body in place when in-flight workflows could be replaying the old logic.

✅ Pattern — introduce a new code path under a patch marker so old executions still replay the old branch:
```python
if workflow.patched("run-workflow-add-precheck-v1"):
    # NEW logic — only taken by new executions + by replays that recorded the patch
    await workflow.execute_activity("precheck", resolved, start_to_close_timeout=...)
# ... existing logic continues unchanged
```
Once every workflow recorded with the old code has completed, retire the branch with `workflow.deprecate_patch("run-workflow-add-precheck-v1")`, then later delete the marker.

❌ Anti-pattern — editing the body directly (breaks replay of in-flight runs):
```python
# was: load → steps loop ; now inserting a new activity before the loop without a patch
await workflow.execute_activity("precheck", ...)  # ❌ in-flight replays diverge → non-determinism
```

Also keep the body deterministic: use only `workflow.*` time/random APIs (`workflow.now()`, `workflow.random()`, `workflow.uuid4()`) — never `datetime.now()`, `time.time()`, `random.*`, `uuid.uuid4()` directly (the Temporal sandbox flags most of these, but the rule is the contract).

**Guard:** [`services/tests/test_run_workflow_replay.py`](../../services/tests/test_run_workflow_replay.py) replays a recorded history fixture against the current `RunWorkflow` with `temporalio.worker.Replayer` and AST-scans the body for non-deterministic calls. A body change that breaks replay fails this test — add the `workflow.patched` guard and re-record the fixture (`_regenerate_fixture()` in that file). A SECOND fixture (`run_workflow_frontier_history.json`, re-recorded via `_regenerate_frontier_fixture()`) proves the **parallel-frontier** path replays deterministically — re-record it whenever the frontier scheduler changes.

**Active patch markers** (each gated by a `workflow.patched(...)` call — the per-run scheduling/guard switches are decided once near the top of `run()`; the per-step enforcement switches are evaluated inside `_execute_step` and the SDK memoizes each id's result on its first call, so a marker is recorded at most once per id regardless of call site; legacy behaviour kept byte-for-byte in the else-branch / pre-patch path):
- `shared-guard-evaluator-v1` — compound-correct shared guard evaluator.
- `governance-policy-quorum-v1` / `governance-gate-enforce-v1` — governance enforcement parity.
- `per-node-invocation-id-v1` — per-node `_task_id` threading.
- `fail-loud-missing-ref-v1` — fail-loud on a missing required `${ref}` (ai_generated branch).
- `fetch-queue-routing-v1` (MR-N / P1-9) — routes a fetch step to the dedicated fetch queue (`task_queue` from the loaded def's `_fetch_task_queue`, stamped by the `load_workflow_def` activity, NOT from `os.environ` in the body). Empty queue name → `task_queue=None` → default queue (today's behaviour), so the gate is inert until fetch-split is enabled.
- `intra-run-parallel-frontier-v1` (MR-N / P1-3) — schedules independent steps concurrently on the `depends_on` frontier via `asyncio.gather` (command-issue order = gather start order = deterministic); barrier steps (approval / governance_gate) run one-at-a-time after each parallel batch drains. The else-branch is the verbatim legacy linear loop. Per-step dispatch is shared by both paths via the `_execute_step` helper (a pure code move — the recorded command stream is unchanged).

---

## 4. Postgres conventions

Source-of-truth schema: [`services/runtime/migrations.py`](../../services/runtime/migrations.py).

### 4.1 Migration framework

Repo dùng **idempotent raw SQL** (`CREATE TABLE IF NOT EXISTS`), KHÔNG alembic. Schema apply qua `services/runtime/migrations.apply(conn)` cho Postgres (`migrations.py:436-442`) và `apply_sqlite(conn)` cho SQLite (`migrations.py:455-464`). Postgres-specific DDL (Phase 4A) sống tại `services/runtime/migrations/phase4/postgres.sql`.

✅ Correct — new table:
```python
# Append to POSTGRES_SCHEMA list in migrations.py:
"""
CREATE TABLE IF NOT EXISTS my_new_table (
    id BIGSERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW()
)
""",
"CREATE INDEX IF NOT EXISTS idx_my_new_table_name ON my_new_table(name)",
```

❌ Anti-pattern — alembic-style migration file or destructive `DROP TABLE` (production tables hold tenant data):
```sql
-- ❌ DO NOT add destructive DDL to migrations.py
DROP TABLE IF EXISTS approvals;
```

**Rule:** All DDL idempotent (`IF NOT EXISTS`). Column additions = `ALTER TABLE my_table ADD COLUMN IF NOT EXISTS …`. Destructive changes (drop column, rename) require an ADR + multi-step migration plan.

### 4.2 Schema style

- Tables `snake_case` plural where it reads natural (`runs`, `approvals`, `audit_events`, `agent_invocations`), singular for "1 row per concept" (`runs` plural because many).
- Primary keys: TEXT IDs với prefix (`run_<hex16>`, `approval_<hex>`, `draft_<hex12>`) hoặc `BIGSERIAL` cho append-only logs.
- Foreign keys: `<table>(<table>_id)` — e.g. `run_steps.run_id REFERENCES runs(run_id)`.
- Indexes: `idx_<table>_<col>` (e.g. `idx_run_steps_run`, `idx_approvals_status`). Verified at `migrations.py:76-80`.
- JSON columns: `JSONB` (Postgres), `TEXT` (SQLite) — adapter pattern in `store.py:190-196` via `psycopg.types.json.Json`.

✅ Correct — schema:
```sql
CREATE TABLE IF NOT EXISTS run_steps (
    id BIGSERIAL PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES runs(run_id),
    step_id TEXT NOT NULL,
    status TEXT NOT NULL,
    outputs_json JSONB,
    started_at TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_run_steps_run ON run_steps(run_id);
```

❌ Anti-pattern — camelCase, no FK, no index:
```sql
CREATE TABLE RunSteps (
    Id SERIAL,
    RunId TEXT,           -- ❌ no FK, no index
    OutputsJson TEXT      -- ❌ TEXT for JSON in Postgres
);
```

### 4.3 Connection pooling

Repo uses **per-call connection** (no pool), threadlocal RLock. Verified at [`services/runtime/store.py:144-163`](../../services/runtime/store.py):

```python
@contextmanager
def _conn(self) -> Iterator[Any]:
    with self._lock:
        if self.dialect == "sqlite":
            con = sqlite3.connect(self.db_path)
            ...
        else:
            import psycopg
            from psycopg.rows import dict_row
            con = psycopg.connect(self.dsn, row_factory=dict_row)
            try:
                yield con
                con.commit()
            finally:
                con.close()
```

Single-process API (1 replica per pod, scale by `replicaCount` in Helm). Postgres connections counted at the Postgres side; HPA min/max replicas tuned per workload.

❌ Anti-pattern — keep a long-lived `psycopg.Connection` as singleton without lock (race on commit):
```python
_conn = psycopg.connect(DSN)  # ❌ shared across threads without RLock — data race
```

**Rule:** Khi load > 50 RPS sustained → introduce `psycopg_pool.ConnectionPool` (ADR required). Cho hiện tại pattern per-call OK.

---

## 5. Auth & RBAC

→ ADR-0006 RBAC matrix is the source-of-truth: [docs/roadmap/decisions/0006-rbac-matrix.md](../roadmap/decisions/0006-rbac-matrix.md).

### 5.1 5 authoritative roles

From [`services/api/auth.py:23-52`](../../services/api/auth.py):

| Role | Description | Source |
|------|-------------|--------|
| `platform.admin` | Cross-cutting admin; superset on every gated endpoint | `auth.py:50` |
| `finance.tax_lead` | Senior finance ops: start runs, manage sessions, publish | `auth.py:28` |
| `finance.operator` | Performs finance work: previews, runs | `auth.py:28` |
| `finance.approver` | Decides approvals only | `auth.py:35` |
| `finance.auditor` | Read-only audit access | `auth.py:42` |

**Rule:** Closed set. Adding a role requires an ADR (extend ADR-0006). FE role names PHẢI exactly match these strings (current FE gap with `admin.platform` reverse-ordered username vs `platform.admin` role — see ADR-0006 §Identified Gaps [P1]).

### 5.2 `require_permission` pattern

> Lưu ý: các ví dụ `require_role` bên dưới là mã lịch sử v2; hàm đã bị xoá (TD-1008).

✅ Correct — real endpoint:
```python
# services/api/app.py:430-435
@app.post("/approvals/{approval_id}/decide")
async def decide(
    approval_id: str,
    body: ApprovalDecision,
    p: Principal = Depends(require_role("finance.approver", "platform.admin")),
) -> dict:
    ...
```

✅ Correct — multi-role allow:
```python
# services/api/app.py:307-309
p: Principal = Depends(require_role("finance.tax_lead", "finance.operator",
                                    "platform.admin")),
```

❌ Anti-pattern — manual role check in handler body:
```python
@app.post("/runs/{run_id}/cancel")
async def cancel(run_id: str, request: Request):
    # ❌ — manual claim parsing skips token verification path
    token = request.headers.get("authorization", "").replace("Bearer ", "")
    if "platform.admin" not in jwt.decode(token, ...)["roles"]:
        raise HTTPException(403)
```

**Rule:** Only `Depends(require_permission("<key>"))` for HTTP gating. WebSocket auth (where `Depends` unavailable) uses `principal.has_any(["..."])` after manual decode — pattern at [`services/api/app.py:742-755`](../../services/api/app.py); the role allowlist MUST mirror the closest HTTP endpoint.

### 5.3 Download token query (`?t=`) pattern

For GET-only download endpoints where the SPA cannot attach a `Authorization: Bearer` header to a raw `<a href>` click, use `current_principal_or_token` which also accepts `?t=<JWT>`. Source-of-truth: [`services/api/auth.py:199-234`](../../services/api/auth.py).

✅ Correct — limited to download GETs:
```python
# services/api/app.py:496-498
@app.get("/runs/{run_id}/source-files/{filename}")
async def download_source_file(run_id: str, filename: str,
                                p: Principal = Depends(current_principal_or_token)):
    ...
```

❌ Anti-pattern — `?t=` shortcut on a mutation endpoint or SSE:
```python
@app.post("/runs", dependencies=[Depends(current_principal_or_token)])  # ❌ — token leaks to nginx access log on every POST
@app.get("/api/approvals/stream", dependencies=[Depends(current_principal_or_token)])  # ❌ — long-lived stream URL with token in query string (ADR-0005 §Authorization explicitly bans this)
```

**Rule:** `?t=` allowed ONLY on GET download endpoints. New endpoints using `current_principal_or_token` require an ADR addition.

---

## 6. Logging

→ ADR-0004 telemetry: [docs/roadmap/decisions/0004-telemetry-infrastructure.md](../roadmap/decisions/0004-telemetry-infrastructure.md).

### 6.1 Logger setup

Source-of-truth: [`services/api/app.py:30-32`](../../services/api/app.py).

✅ Correct — module-level logger named via dotted path:
```python
# services/api/app.py:30-32
logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s | %(name)s | %(levelname)s | %(message)s")
logger = logging.getLogger("agentops.api")

# services/runtime/worker.py:14
logger = logging.getLogger("agentops.worker")

# services/runtime/activities/_s3.py:14
logger = logging.getLogger(__name__)
```

❌ Anti-pattern — `print()` for runtime info:
```python
print(f"started run {run_id}")  # ❌ no level, no trace correlation, no JSON
```

**Rule:** Every module emits via `logging.getLogger("agentops.<area>")` or `__name__`. No `print()` in production code paths.

### 6.2 Structured fields & correlation

Per ADR-0004, structured logs MUST carry `trace_id` + `span_id` when emitted inside a span. Span context manager at [`services/runtime/observability.py:16-25`](../../services/runtime/observability.py):

```python
@contextmanager
def span(name: str, **attributes) -> Iterator[None]:
    tracer = get_tracer("ho-agentops")
    if tracer is None:
        yield
        return
    with tracer.start_as_current_span(name) as current:
        for key, value in attributes.items():
            current.set_attribute(key, value)
        yield
```

✅ Correct — wrap risky/long ops:
```python
# services/api/app.py:159-162
@app.middleware("http")
async def trace_requests(request, call_next):
    with span("agentops.api.request", method=request.method, path=request.url.path):
        return await call_next(request)
```

❌ Anti-pattern — log without correlation:
```python
logger.info("uploading to s3")          # ❌ no run_id, no key
logger.info("upload done")              # ❌ which one? for whom?
```

**Rule:** Inside a request/activity/run handler, log entries SHOULD include at least `run_id` (when present), `actor`/`principal`, and the trace/span IDs (auto-injected by `opentelemetry-instrumentation-logging` per ADR-0004). Pending: add the log-injection package per ADR-0004 implementation tasks.

---

## 7. Secret handling

### 7.1 Env var naming

All secrets/config flow through env vars prefixed `AGENTOPS_*`. Pydantic-Settings config: [`services/api/config.py:42`](../../services/api/config.py) sets `env_prefix="AGENTOPS_"`.

✅ Correct examples:
- `AGENTOPS_DB_URL`
- `AGENTOPS_TEMPORAL_HOST`
- `AGENTOPS_KEYCLOAK_ISSUER`, `AGENTOPS_KEYCLOAK_JWKS_URL`, `AGENTOPS_KEYCLOAK_AUDIENCE`
- `AGENTOPS_S3_ENDPOINT`, `AGENTOPS_S3_EXTERNAL_URL`, `AGENTOPS_S3_BUCKET`, `AGENTOPS_S3_ACCESS_KEY`, `AGENTOPS_S3_SECRET_KEY`
- `AGENTOPS_DEV_AUTH`, `AGENTOPS_DEV_JWT_SECRET`
- `AGENTOPS_FPTCHAT_*` (8 vars per `config.py:67-74`)
- `AGENTOPS_CORS_ALLOWED_ORIGINS`
- `OTEL_EXPORTER_OTLP_ENDPOINT`, `OTEL_SERVICE_NAME` (no `AGENTOPS_` prefix — convention from OTel SDK itself)
- `BROWSER_WORKER_INTERNAL_TOKEN` (internal callback token, `app.py:1363`)

❌ Anti-pattern — bare or lowercase secret names:
```bash
DB_PASSWORD=foo            # ❌ no prefix, collides with k8s defaults
agentops_token=foo         # ❌ pydantic-settings ignores due to env_prefix mismatch
```

**Rule:** All app config vars `UPPER_SNAKE` and prefixed `AGENTOPS_*` (except telemetry which uses OTel-native names). Boolean envs accept `"1"/"0"` or `"true"/"false"`.

### 7.2 Sealed secrets / External Secrets Operator (ESO)

Per [docs/devops-deployment/secrets-architecture.md](../devops-deployment/secrets-architecture.md): Vault is single source of truth; ESO syncs to Kubernetes `Secret` resources; pods consume via `envFrom: secretRef`. ESO refresh interval = 1h; Reloader triggers rolling restart on secret change.

✅ Correct — Helm chart references secret via `envFrom`:
```yaml
# infra/helm/agentops-api/templates/deployment.yaml:26-30
envFrom:
  - configMapRef:
      name: {{ .Release.Name }}-config
  - secretRef:
      name: {{ .Release.Name }}-secret
```

❌ Anti-pattern — commit a secret value to git:
```yaml
# infra/helm/agentops-api/values.yaml — ❌
secrets:
  AGENTOPS_S3_SECRET_KEY: "real-prod-secret-here"
```

**Rule:** Production secrets MUST originate from Vault → ESO → k8s Secret. Helm `values.yaml` may carry dev placeholders (e.g. `"minioadmin12345"` for local k3d), but ANY production override values file MUST come from a `values.local.yaml` not in git. See §7.3.

### 7.3 `values.local.yaml` gitignored

Verified [`.gitignore:23`](../../.gitignore) excludes `infra/helm/**/values.local.yaml`.

✅ Correct — local overrides:
```bash
# infra/helm/agentops-api/values.local.yaml (gitignored)
secrets:
  AGENTOPS_S3_SECRET_KEY: "<real-secret-from-vault>"
  AGENTOPS_FPTCHAT_BOT_TOKEN: "<bot-token>"

helm upgrade --install agentops-api infra/helm/agentops-api \
  -f infra/helm/agentops-api/values.yaml \
  -f infra/helm/agentops-api/values.local.yaml
```

❌ Anti-pattern — commit `values.prod.yaml` with real values:
```bash
git add infra/helm/agentops-api/values.prod.yaml  # ❌ if it carries real secrets
```

**Rule:** Layering = `values.yaml` (committed defaults) → `values.<env>.yaml` (env-specific NON-secret overrides, committed) → `values.local.yaml` (per-developer secret override, NOT committed; gitignore).

### 7.4 NO SQLite / filesystem / dev-JWT shortcuts in prod

Per global memory [`feedback_local_infra`](../../.kiro/) Local infra uses Helm/k8s; no SQLite/filesystem/dev-JWT shortcuts even during dev — Helm cluster is always running.

✅ Correct — production env vars in [`infra/helm/agentops-api/values.yaml:14-22`](../../infra/helm/agentops-api/values.yaml):
```yaml
env:
  AGENTOPS_DEV_AUTH: "0"
  AGENTOPS_DB_URL: "postgresql://agentops:agentops@postgres-postgresql.ho-agentops-infra.svc.cluster.local:5432/agentops"
  AGENTOPS_KEYCLOAK_JWKS_URL: "http://keycloak.ho-agentops-infra.svc.cluster.local/realms/ho-agentops/protocol/openid-connect/certs"
```

❌ Anti-pattern — fall back to local SQLite in prod path:
```python
# ❌ — wouldn't happen if AGENTOPS_DB_URL is set, but never recommend SQLite "for dev"
_db_target = os.environ.get("AGENTOPS_DB_URL") or "sqlite:///./dev.db"  # ❌ ban locally
```

**Rule:** `AGENTOPS_DEV_AUTH=0` and `AGENTOPS_DB_URL=postgresql://...` for any non-test run. SQLite is acceptable ONLY in `pytest` execution. The dev JWT secret (`config.py:29`) is a placeholder — in any deploy `AGENTOPS_DEV_JWT_SECRET` MUST come from ESO.

---

## 8. Helm conventions

### 8.1 Chart structure

Source-of-truth: [`infra/helm/`](../../infra/helm/) — four chart directories:

```
infra/helm/
├── agentops-api/      ← FastAPI app chart
├── agentops-worker/   ← Temporal worker + browser-worker chart
├── agentops-ui/       ← React SPA chart
└── bootstrap/         ← Infra dependencies (postgres, keycloak, minio, temporal, otel) via values/*.values.yaml
```

Each app chart layout (verified for `agentops-api`):
```
agentops-api/
├── Chart.yaml         ← apiVersion v2, name, version, appVersion
├── values.yaml        ← committed defaults
└── templates/
    ├── deployment.yaml
    ├── service.yaml
    ├── ingress.yaml
    ├── configmap.yaml
    ├── secret.yaml
    ├── hpa.yaml
    ├── pdb.yaml
    ├── networkpolicy.yaml
    ├── minio-external-svc.yaml
    └── minio-ingress.yaml
```

✅ Correct — new k8s resource = new file in `templates/`, gated by `{{ if .Values.<feature>.enabled }}`:
```yaml
# infra/helm/agentops-api/templates/networkpolicy.yaml:1
{{- if .Values.networkPolicy.enabled }}
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
...
{{- end }}
```

❌ Anti-pattern — stuff multiple resources into one file:
```yaml
# templates/all.yaml — ❌ — diffs hard, helm upgrade churn
apiVersion: apps/v1
kind: Deployment
---
apiVersion: v1
kind: Service
---
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
```

### 8.2 Values layering

Three-tier per §7.3: `values.yaml` (defaults, committed) → `values.<env>.yaml` (env overrides, committed) → `values.local.yaml` (secret overrides, gitignored).

### 8.3 NetworkPolicy

All app charts ship NetworkPolicy (default-deny with explicit allows). Verified at [`infra/helm/agentops-api/templates/networkpolicy.yaml`](../../infra/helm/agentops-api/templates/networkpolicy.yaml):

- Ingress: from same-namespace pods + `ho-agentops-infra` namespace + ingress-controller namespace.
- Egress: to `ho-agentops-infra` namespace + UDP/TCP :53 (DNS).

✅ Correct — namespace-scoped traffic with DNS escape:
```yaml
egress:
  - to:
      - namespaceSelector:
          matchLabels:
            kubernetes.io/metadata.name: ho-agentops-infra
  - to:
      - namespaceSelector: {}
    ports:
      - protocol: UDP
        port: 53
      - protocol: TCP
        port: 53
```

❌ Anti-pattern — open egress to internet from app pods:
```yaml
egress:
  - {}   # ❌ allows all outbound — defeats the policy
```

### 8.4 Pod Security Admission (PSA)

Namespace `ho-agentops` labeled `pod-security.kubernetes.io/enforce=restricted` per [docs/devops-deployment/workload-security.md:259-272](../devops-deployment/workload-security.md). This requires: non-root user, drop ALL capabilities, read-only rootfs, seccomp `RuntimeDefault`.

✅ Correct — `securityContext` block in Deployment template (TODO: currently missing in `agentops-api/templates/deployment.yaml` — see §12 anti-pattern matrix):
```yaml
securityContext:
  runAsNonRoot: true
  runAsUser: 1000
  fsGroup: 1000
containers:
  - name: api
    securityContext:
      allowPrivilegeEscalation: false
      readOnlyRootFilesystem: true
      capabilities:
        drop: ["ALL"]
      seccompProfile:
        type: RuntimeDefault
```

❌ Anti-pattern — root container in restricted namespace (will be rejected at admission):
```yaml
securityContext:
  runAsUser: 0    # ❌ — PSA restricted will reject
```

**Rule:** Every new pod spec MUST include `securityContext` matching PSA restricted. Current `agentops-api/templates/deployment.yaml` lacks the block — flagged as [P1] in §12.

---

## 9. SSE

→ ADR-0005 SSE contract: [docs/roadmap/decisions/0005-sse-contract.md](../roadmap/decisions/0005-sse-contract.md).

### 9.1 Status (W2-B closed 2026-05-20)

**BE side is SHIPPED.** `grep -n "event-stream\|EventSourceResponse" services/api/app.py` returns ≥3 hits (one per endpoint). FE consumers (`services/ui/src/lib/sse.ts`, `services/ui/src/hooks/useSSE.ts`) connect via `@microsoft/fetch-event-source` and gracefully fall back to polling on auth/network errors.

Implementation references:

- `services/api/sse_bus.py` — in-process pub-sub bus (publish / publish_sync / subscribe), bounded per-subscriber queues (256), per-topic replay ring (128 envelopes).
- `services/api/app.py` "── SSE ──" block — 3 `EventSourceResponse` handlers, role-gated via `Principal.has_any(...)`.
- `services/runtime/store.py::Store.audit` — best-effort `publish_sync` fan-out hook (run-scoped + global topics).

### 9.2 Envelope shape (BE → FE)

Each SSE `data:` line MUST be a single JSON object:

```json
{
  "event": "<event_name>",
  "data": { /* event-specific payload */ },
  "ts": "<ISO8601 UTC, trailing Z, millisecond precision>",
  "run_id": "<optional, present on run-scoped envelopes>",
  "trace_id": "<optional, from OpenTelemetry span>"
}
```

✅ Correct — wire format (captured from shipped endpoint):
```
id: 1
event: run.succeeded
data: {"event":"run.succeeded","data":{"status":"succeeded","actor":"system","run_id":"run_abc"},"ts":"2026-05-20T08:00:00.123Z","run_id":"run_abc"}

: ping

```
(blank-line terminator; `: ping` is an invisible heartbeat comment — not delivered to `onmessage`)

❌ Anti-pattern — raw text or HTML in `data:`:
```
event: update
data: <p>Approved!</p>      ← ❌ — clients expect JSON object
```

### 9.3 Endpoint catalog

| Endpoint | Auth | Role allow-set | Events |
|----------|------|----------------|--------|
| `GET /api/approvals/stream` | `Depends(current_principal)` | `finance.approver`, `finance.tax_lead`, `platform.admin` | `approval.created`, `approval.approved`, `approval.rejected` + heartbeat |
| `GET /api/runs/stream` | `Depends(current_principal)` | `finance.tax_lead`, `finance.operator`, `finance.approver`, `finance.auditor`, `platform.admin` | `run.created` + `run.<status>` transitions + heartbeat |
| `GET /api/runs/{run_id}/events` | `Depends(current_principal)` | whoever may read the run (`GET /runs/{run_id}`), no role on top | run-scoped: `run.*`, `step.*`, `approval.*`, `artifact.*`, audit events + heartbeat |

### 9.4 Heartbeat & reconnect

- **Heartbeat:** every **25 s** via `EventSourceResponse(ping=25, ping_message_factory=...)` returning `ServerSentEvent(comment="ping")` — chosen to stay under common 30 s proxy idle timeouts. Comments are NOT delivered to `EventSource.onmessage`, so React Query cache invalidations never fire on heartbeats.
- **Reconnect / replay:** the **run-scoped endpoint** honours `Last-Event-ID` against the per-topic replay ring (128 envelopes; `sse_bus.py::REPLAY_BUFFER_SIZE`). The two **global streams** (`/runs/stream`, `/approvals/stream`) drop missed events on reconnect — FE invalidates the `['runs']` / `['approvals']` query cache on the next data event.
- **Auth:** Bearer header via `@microsoft/fetch-event-source` polyfill. The `?t=` query token shortcut is FORBIDDEN per ADR-0005 §Authorization lines 89-91 (long-lived stream URL would leak the JWT into proxy access logs).

✅ Correct (shipped):
```python
from sse_starlette import EventSourceResponse, ServerSentEvent

@app.get("/api/approvals/stream")
async def sse_approvals_stream(
    request: Request, p: Principal = Depends(current_principal),
) -> EventSourceResponse:
    if not p.has_any(list(_SSE_APPROVAL_ROLES)):
        raise HTTPException(403, ...)
    return EventSourceResponse(
        _drain_subscription(request, TOPIC_APPROVALS_GLOBAL),
        ping=_SSE_HEARTBEAT_SECONDS,
        ping_message_factory=_sse_heartbeat_factory,
        headers={"X-Accel-Buffering": "no", "Cache-Control": "no-store"},
    )
```

❌ Anti-pattern — accept `?t=` on a stream:
```python
@app.get("/api/runs/stream")
async def runs_stream(p = Depends(current_principal_or_token)):  # ❌ banned per ADR-0005
    ...
```

### 9.5 Pub-sub fan-out

`services/api/sse_bus.py` is an **in-process** bus — single uvicorn worker only. Multi-process or HA deployments MUST swap it for Postgres `LISTEN/NOTIFY` or Redis pub-sub; the public interface (`publish`, `publish_sync`, `subscribe`) is intentionally narrow so the swap is contained. Subscriber queues are bounded (256) with oldest-drop on overflow — slow consumers never back-pressure publishers.

---

## 10. Telemetry

→ ADR-0004: [docs/roadmap/decisions/0004-telemetry-infrastructure.md](../roadmap/decisions/0004-telemetry-infrastructure.md).

### 10.1 OTel SDK init

Source-of-truth: [`services/api/app.py:35-67`](../../services/api/app.py).

```python
def _init_otel() -> None:
    """Initialize OTLP tracer provider. Guarded with try/except so tests run without OTel installed."""
    try:
        from opentelemetry import trace
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
        from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter

        endpoint = os.environ.get(
            "OTEL_EXPORTER_OTLP_ENDPOINT",
            "http://otel-opentelemetry-collector.ho-agentops-infra:4317",
        )
        service_name = os.environ.get("OTEL_SERVICE_NAME", "ho-agentops-api")
        resource = Resource.create({"service.name": service_name})
        provider = TracerProvider(resource=resource)
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint, insecure=True)))
        trace.set_tracer_provider(provider)
        ...
    except ImportError:
        logger.info("OTel not installed; skipping tracer init")
```

Called at import time (`app.py:67`). FastAPI auto-instrumented at `app.py:137-144`:

```python
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
FastAPIInstrumentor.instrument_app(app)
```

### 10.2 OTLP exporter target

- Default: `otel-opentelemetry-collector.ho-agentops-infra:4317` (cluster-internal gRPC).
- Override: `OTEL_EXPORTER_OTLP_ENDPOINT`.
- Insecure (in-cluster) — TLS handled at ingress, not collector-app channel.

✅ Correct — service.name resource attribute set per service:
```python
service_name = os.environ.get("OTEL_SERVICE_NAME", "ho-agentops-api")
resource = Resource.create({"service.name": service_name})
```

❌ Anti-pattern — hard-code endpoint to a public host:
```python
OTLPSpanExporter(endpoint="https://api.honeycomb.io")  # ❌ — bypasses cluster collector + Ceph S3 backend
```

### 10.3 Span naming convention

Tracer name = `"ho-agentops"` (verified at `services/runtime/observability.py:18`). Span names use `agentops.<area>.<action>` lowercase dot-separated.

✅ Correct:
```python
# services/api/app.py:161
with span("agentops.api.request", method=request.method, path=request.url.path):
    ...

# tracer name from observability.py:
tracer = get_tracer("ho-agentops")
```

❌ Anti-pattern — CamelCase or trailing verbs:
```python
with span("APIRequestHandler"):              # ❌ — not dot-namespaced
with span("agentops.api.handle_request_v2"): # ❌ — embed version into span — break dashboards
```

**Rule:** Span attributes use dot-namespaced keys (`sse.event`, `sse.endpoint`, `http.method`, `run.id`). Sampler default = `parentbased_traceidratio` at 10% in prod (per ADR-0004).

---

## 11. Testing

Source-of-truth: [`services/tests/`](../../services/tests/), [`services/conftest.py`](../../services/conftest.py), [`services/tests/conftest.py`](../../services/tests/conftest.py).

### 11.1 Structure

```
services/
├── conftest.py              ← anyio backend fixture, sys.path bootstrap
└── tests/
    ├── conftest.py          ← auto_approve_governance fixture
    ├── _helpers/            ← test utilities
    ├── fixtures/            ← test data
    ├── contract/            ← cross-system contract tests (test_phase4_postgres.py)
    └── test_*.py            ← per-feature test files
```

### 11.2 Unit / integration / e2e split

| Tier | Pattern | Examples | Runner |
|------|---------|----------|--------|
| Unit | Pure-Python functions, no I/O | `test_ma0_schemas.py`, `test_dsl.py` | `pytest services/tests/` |
| Integration (in-process) | `fastapi.testclient.TestClient` against `app`, SQLite store | `test_download_token_auth.py:8-9`, `test_auth.py`, `test_builder_endpoints.py` | `pytest services/tests/` |
| Integration (Postgres) | Real psycopg connection, gated by `AGENTOPS_DB_URL` env | `services/tests/contract/test_phase4_postgres.py:13` | `pytest -m contract` |
| E2E | Live workflows + browser sessions | `test_acceptance_e2e.py`, `test_live_e2e.py`, `test_browser_*.py` | manual / nightly |

✅ Correct — TestClient pattern:
```python
# services/tests/test_download_token_auth.py:1-9
from fastapi.testclient import TestClient
from services.api.app import app

def test_download_without_token_401():
    c = TestClient(app)
    r = c.get("/artifacts/1/download")
    assert r.status_code == 401
```

❌ Anti-pattern — global app mutation that leaks across tests:
```python
def test_one():
    app.state.token = "x"   # ❌ — pollutes next test
```

### 11.3 Fixtures

Top-level fixtures from `services/conftest.py:18-20`:

```python
@pytest.fixture
def anyio_backend():
    return "asyncio"
```

Test-specific from `services/tests/conftest.py:21-32`:

```python
@pytest.fixture
def auto_approve_governance(monkeypatch):
    """Make Executor._handle_governance_gate return succeeded immediately."""
    async def _passthrough(self, step, ctx):
        return {"status": "succeeded", "effect": "allow"}
    monkeypatch.setattr(_ex.Executor, "_handle_governance_gate", _passthrough)
    yield
```

**Rule:** Shared fixtures in `conftest.py` at the narrowest scope. Test data → `services/tests/fixtures/`. NO real network calls in unit/integration tests — use `monkeypatch` or `pytest-httpx`.

### 11.4 Coverage expectation

- Unit + in-process integration: aim ≥80% on `services/api/` and `services/runtime/` core modules.
- Every bug fix MUST add a regression test.
- Every new endpoint MUST have at least: 1 happy-path test + 1 401/403 test + 1 4xx validation test.
- Contract tests (`tests/contract/`) gated by env presence — skip when `AGENTOPS_DB_URL` is sqlite.

---

## 12. Anti-patterns matrix

| Anti-pattern | Severity | Fix | Enforcement |
|--------------|----------|-----|-------------|
| Endpoint mutating state without `require_permission("<key>")` | P0 | Add `Depends(require_permission("<key>"))` per ADR-0006 matrix | Code review + new `test_rbac_matrix.py` (per ADR-0006 §Tests) |
| `?t=` query token accepted on non-download endpoint or SSE stream | P0 | Use `current_principal` only; remove `current_principal_or_token` | Code review; SSE explicit ban per ADR-0005 |
| Top-level `import boto3` in `services/runtime/activities/*.py` | P0 | Lazy-import inside function (see `_s3.py:18`) | Temporal worker fails to load → CI catches |
| ~~4 endpoints missing `Depends(current_principal)`~~ — **CLOSED 2026-05-20 (Wave 1 Stream A, commit `ed5c516`)**; allowlist `scripts/.be-checks-allowlist.json` now empty | (historical) | n/a — guard now `scripts/check-be-auth.mjs` CI gate | `check-be-auth.mjs` blocks regression |
| ~~`agentops-api/templates/deployment.yaml` missing `securityContext`~~ — **CLOSED 2026-05-20 (Wave 1 Stream E, commit `ca94d0a`)**; Pod + container `securityContext` shipped (runAsNonRoot, drop ALL, readOnlyRootFilesystem) | (historical) | n/a — review §8.4 example before any new chart | Helm template / pre-deploy review |
| ~~Hardcoded `minioadmin12345` in `agentops-api/values.yaml`~~ — **CLOSED 2026-05-20 (Wave 1 Stream E, commits `ca94d0a` + `0572b9d`)**; secret pulled via ESO `ExternalSecret` (external-secrets.io/v1) at `templates/externalsecret-minio.yaml` | (historical) | n/a — never reintroduce plaintext creds in any `values.yaml` | secret-scanner pre-commit |
| Manual JWT decode + role check in handler body (bypasses `current_principal` verification) | P1 | Use `Depends(require_permission("<key>"))` | Code review |
| `print()` for runtime info in production paths | P2 | Use `logger.info(...)` from module-level `getLogger("agentops.<area>")` | grep gate in CI |
| Top-level `from temporalio import activity` then `@activity.defn` at module level in `activities/*.py` | P2 | Register via `@register("name")` in REGISTRY; wrap in `worker.py` | Worker fails to start sandbox check |
| `typing.Optional[X]` in new code (mixed style in repo) | P3 | Use `X \| None` (PEP 604) | Code review; align with `app.py:421-427` style |
| New endpoint at nesting depth > 3 | P3 | Flatten via query params | Code review |
| New SQL using `Postgres-only` syntax without sqlite equivalent | P2 | Add `SQLITE_*_SCHEMA` parallel block in `migrations.py` | Tests fail (sqlite path) |
| `psycopg.connect()` outside `Store._conn()` (long-lived singleton without lock) | P2 | Use `Store._conn()` context manager | Code review; race-condition test |
| Adding new env var without `AGENTOPS_` prefix (or OTel-native) | P2 | Rename; ensure pydantic-settings picks it up via `env_prefix` | Settings test |
| `values.local.yaml` accidentally committed | P0 | Already gitignored (`.gitignore:23`); pre-push hook | Pre-commit hook check |
| ~~SQLite fallback when `AGENTOPS_DB_URL` unset~~ — **CLOSED 2026-05-20 (Wave 1 Stream H, commit `ae3cdf3`)**; `services/api/app.py` now fails fast with `SystemExit("AGENTOPS_DB_URL must be set")`; tests pin an ephemeral SQLite URL via `services/tests/conftest.py` | (historical) | n/a — production cannot boot without explicit `AGENTOPS_DB_URL` | SystemExit at process boot |
| Workflow / activity without timeout + retry policy | P1 | Use `_activity_timeout()` + `_retry_policy_for()` helpers from `workflow.py:30-117` | Code review; Temporal sandbox check |

### Deviation process

Nếu cần deviate từ convention:
1. Tạo ADR addition tại `docs/roadmap/decisions/NNNN-title.md`.
2. Tag `[backend-architecture]`.
3. Get approval từ Technical Architect.
4. Update this convention doc nếu permanent change.

---

## References

- Plan: [docs/plans/roadmap-reset-master-plan.html](../plans/roadmap-reset-master-plan.html) §5 Stream B (W2.1-A)
- SDD: [docs/design/roadmap-reset-master-sdd.html](../design/roadmap-reset-master-sdd.html) §W2.1-A
- ADR-0002 — Approval reason schema: [docs/roadmap/decisions/0002-approval-reason-schema.md](../roadmap/decisions/0002-approval-reason-schema.md) (cross-cut: shapes `ApprovalDecision` body fields in §2.2)
- ADR-0004 — Telemetry infrastructure: [docs/roadmap/decisions/0004-telemetry-infrastructure.md](../roadmap/decisions/0004-telemetry-infrastructure.md) (primary: §6, §10)
- ADR-0005 — SSE contract: [docs/roadmap/decisions/0005-sse-contract.md](../roadmap/decisions/0005-sse-contract.md) (primary: §9)
- ADR-0006 — RBAC matrix: [docs/roadmap/decisions/0006-rbac-matrix.md](../roadmap/decisions/0006-rbac-matrix.md) (primary: §5, §12)
- DevOps hub: [docs/devops-deployment/README.md](../devops-deployment/README.md), [secrets-architecture.md](../devops-deployment/secrets-architecture.md), [workload-security.md](../devops-deployment/workload-security.md), [observability-stack.md](../devops-deployment/observability-stack.md), [observability-standard.md](../devops-deployment/observability-standard.md)
- Sibling conventions: [frontend-architecture.md](./frontend-architecture.md), api-contract.md (W2.1-B), ux-design-system.md (W2.1-C)
- Code evidence cited inline above:
  - `services/api/app.py` (1481 lines — endpoints, OTel init, auth wiring)
  - `services/api/auth.py` (243 lines — 5 roles, `require_role`, `current_principal_or_token`)
  - `services/api/config.py` (103 lines — pydantic-settings, env prefix)
  - `services/runtime/worker.py` (185 lines — Temporal worker, activity wrap)
  - `services/runtime/workflow.py` (323 lines — RunWorkflow, retry + timeout policy)
  - `services/runtime/observability.py` (26 lines — `span()` helper)
  - `services/runtime/migrations.py` (464 lines — Postgres + SQLite schema)
  - `services/runtime/store.py` (451 lines — dialect dispatch, `_conn()`)
  - `services/runtime/activities/_s3.py` (40 lines — lazy boto3 pattern)
  - `services/requirements.txt` (25 lines — pinned floor versions)
  - `infra/helm/agentops-api/{Chart.yaml,values.yaml,templates/*.yaml}`
