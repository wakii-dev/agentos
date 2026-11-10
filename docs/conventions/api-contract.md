# API Contract Convention

> Single source of truth cho HTTP / SSE / WebSocket interface giữa `services/ui` (FE)
> và `services/api` (BE). Audit-based: codify pattern đang thực sự chạy
> trong `services/api/app.py` + `services/api/auth.py` + `services/api/routes_notification.py`.
> Không aspirational — bất kỳ deviation nào với pattern hiện tại phải có ADR.
>
> ADRs khoá: [ADR-0002](../roadmap/decisions/0002-approval-reason-schema.md) ·
> [ADR-0005](../roadmap/decisions/0005-sse-contract.md) ·
> [ADR-0006](../roadmap/decisions/0006-rbac-matrix.md).
> Pair convention: [backend-architecture.md](backend-architecture.md) (BE shape) ·
> [frontend-architecture.md](frontend-architecture.md) §6 (FE data fetching).

---

## 1. Scope & Stack

| Layer | Choice | Version | Evidence |
|-------|--------|---------|----------|
| HTTP framework | FastAPI | `>=0.110` | `services/requirements.txt:1` |
| ASGI server | uvicorn[standard] | `>=0.27` | `services/requirements.txt:2` |
| Schema | Pydantic v2 | `>=2.5` | `services/requirements.txt:3` |
| App title | `HO AgentOps API` | `0.1.0` | `services/api/app.py:134` |
| Auth library | PyJWT + Keycloak JWKS | RS256 prod, HS256 dev | `services/api/auth.py:145-170` |
| OTel | `opentelemetry-instrumentation-fastapi` | `>=0.48b0` | `services/api/app.py:137-144` |

**Rule:** Không bump FastAPI / Pydantic major version mà không có ADR. Pin exact versions trong W2.x telemetry sprint (deferred per ADR-0004 §39, ADR-0005 §127).

### Base URL & path prefixing — current reality

> **Important:** the API does NOT have a single base prefix. The codebase has two
> generations of routes living side-by-side. Convention going forward: **new
> routes MUST use the `/api/...` prefix**. Bare-prefix legacy routes are frozen.

| Generation | Prefix | Examples | Evidence |
|------------|--------|----------|----------|
| Legacy (S1–S12) | _(none)_ | `/health`, `/runs`, `/approvals`, `/sessions`, `/workflows`, `/uploads`, `/artifacts`, `/audit`, `/auth/*` | `services/api/app.py:165-707` |
| Modern (S13+) | `/api/...` | `/api/runs/{id}/contributions`, `/api/inbox`, `/api/templates/*`, `/api/agents`, `/api/capabilities`, `/api/internal/*` | `services/api/app.py:814-1480` |
| Mounted router | `/api/notifications/*` | Notifications portal endpoints | `services/api/routes_notification.py:19` |

✅ New endpoints: `@app.get("/api/<resource>")` or `APIRouter(prefix="/api/<feature>")`.
❌ Do not add new routes at bare path (`/runs/...`). The existing bare routes are kept for FE compatibility but are closed to extension.

**Rule:** Each new endpoint MUST land under `/api/`. The two-generation split SHOULD be eliminated by W4.x via deprecation aliases (out of scope of this convention; tracked in Pillar 04).

---

## 2. Response Envelope

**Audit verdict:** The API returns **raw JSON values** (object or array) directly — there is NO standard `{data, meta, error}` wrapper. FastAPI serializes the function's return value via Pydantic / `jsonable_encoder`.

```python
# services/api/app.py:165-167 — raw object
@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}

# services/api/app.py:348-350 — raw array
@app.get("/runs")
async def list_runs(p: Principal = Depends(current_principal)) -> list[dict]:
    return _store.list_runs()
```

```jsonc
// ✅ Real shape of GET /runs (truncated)
[
  {"run_id": "run_abc123", "workflow_id": "po_workflow", "status": "running",
   "started_at": "2026-05-20 15:10:00", "initiator": "finance.lead"},
  {"run_id": "run_def456", "workflow_id": "po_workflow", "status": "succeeded",
   "started_at": "2026-05-20 14:55:00", "finished_at": "2026-05-20 15:02:00",
   "initiator": "finance.lead"}
]

// ❌ FORBIDDEN — do NOT wrap in {data: ...} / {result: ...}
{"data": [...], "meta": {...}}
```

**Rule:**
- Read endpoints return the resource directly (object) or a list of resources (array).
- Mutation endpoints return either the affected resource OR a small `{status, <id>}` confirmation object (see §4 status codes for which is required).
- Timestamps in `/runs/*` responses are converted to GMT+7 strings (`%Y-%m-%d %H:%M:%S`) by `_convert_timestamps_to_local` (`services/api/app.py:366-384`). Other endpoints return ISO 8601 UTC strings unchanged. **This is inconsistent reality — flagged as smell §11.**
- Do NOT add a wrapper convention now: it would require touching every callsite + FE `lib/api.js`. If a wrapper is ever introduced, version it under `/api/v2/`.

### Field naming

Mixed in current code: `run_id`, `started_at` (snake_case) are the norm in BE; FE expects exactly these via `lib/api.js`. ADR-0002 explicitly requires `reason_category` / `reason_note` to remain snake_case across the wire (no camelCase transform in `services/ui/src/lib/api.ts`).

**Rule:** Wire format = **snake_case** for all field keys, including timestamps. FE does NOT auto-transform.

---

## 3. Pagination

**Audit verdict:** Pagination is **mostly absent** today. List endpoints return the full collection unbounded; only `/audit` accepts `limit`.

| Endpoint | Pagination | Evidence |
|----------|------------|----------|
| `GET /runs` | none (returns full list) | `services/api/app.py:348-350` |
| `GET /approvals` | filter only (`?status=`) | `services/api/app.py:415-418` |
| `GET /sessions` | none | `services/api/app.py:668-687` |
| `GET /audit` | `?limit=<int>` (default 200) | `services/api/app.py:1081-1085` |
| `GET /api/inbox` | none | `services/api/app.py:925-967` |
| `GET /api/notifications/recent` | implicit | `services/api/routes_notification.py:93` |

**Rule (going forward):** New list endpoints MUST support cursor pagination with these query params + envelope:

```
GET /api/<resource>?cursor=<opaque>&limit=<int (default 50, max 200)>
```

```jsonc
{
  "items": [ /* resources */ ],
  "next_cursor": "eyJpZCI6Im1maGoxfX0",   // null when no more
  "has_more": true
}
```

- `next_cursor` is opaque (base64-encoded JSON of last-id + sort fields) — never expose row IDs raw.
- Legacy endpoints stay as-is until W4 backfill.
- DO NOT introduce offset pagination (`?page=`, `?offset=`) — known to be unstable under writes; cursor only.

❌ FORBIDDEN: `?page=`, `?offset=`, `?per_page=`. Names are reserved to fail loudly if someone tries.

**Bounded admin/auditor read carve-out (ADR-0007):** A narrow set of in-house read endpoints — currently `GET /api/templates/{tid}/drafts`, `GET /api/inbox/tasks`, `GET /api/policies/decisions` — MAY use offset pagination when the result set is bounded (`page_size` clamped to 200) and the endpoint is auth-gated to lead/approver/auditor/admin. Each carve-out MUST have an entry in `scripts/.be-checks-allowlist.json` with `rule="be-pagination/forbidden-param"` + an ADR reference + 60-day expiry. See `docs/roadmap/decisions/0007-bounded-admin-pagination.md`.

---

## 4. Error Codes

### HTTP status code matrix

| Status | Meaning | When BE emits | Evidence |
|--------|---------|---------------|----------|
| `200 OK` | Success with body | default for `@app.get/post/put` returning a value | n/a |
| `201 Created` | Resource created | **NOT used today** — POST `/runs` returns 200 with `{run_id}` | `services/api/app.py:340,345` |
| `204 No Content` | Success without body | **NOT used today** — `DELETE /api/templates/{tid}/drafts/{did}` returns 200 with `{status,id}` | `services/api/app.py:1238-1253` |
| `302 Found` | Redirect (download presign) | artifact + source-file downloads redirect to MinIO presigned URL | `services/api/app.py:512, 549` |
| `400 Bad Request` | Validation failure (manual `HTTPException`) | invalid inputs e.g. empty `cqt_files` | `services/api/app.py:253-255` |
| `401 Unauthorized` | Missing / invalid bearer or query token | `auth.py:178, 183, 216, 222` | `services/api/auth.py` |
| `403 Forbidden` | Permission check failed | `require_permission` rejects (problem `PERMISSION_DENIED`) | `services/api/auth.py` (`require_permission`) |
| `404 Not Found` | Resource missing | `_store.get_run() → None` etc. | `services/api/app.py:218, 357, 526, 570, 1191` |
| `409 Conflict` | State invariant violated | approval already decided, draft already published, session revoked | `services/api/app.py:440, 649, 1213, 1272` |
| `422 Unprocessable Entity` | FastAPI Pydantic validation failure (automatic) | client sent malformed JSON / wrong type | FastAPI default |
| `500 Internal Server Error` | uncaught / Temporal start failure | `services/api/app.py:339` | `services/api/app.py` |
| `503 Service Unavailable` | Keycloak unreachable | login proxy timeout | `services/api/auth.py:108-109` |
| WS `4001` | unauthorized (WebSocket close code) | session WS without valid token | `services/api/app.py:749` |
| WS `4003` | forbidden (WebSocket close code) | session WS with wrong role | `services/api/app.py:754` |
| WS `4004` | not found (WebSocket close code) | session WS for revoked / missing session | `services/api/app.py:760` |

### Body shape

**Audit verdict:** BE uses FastAPI's default error shape: `{"detail": "<string>"}`. There is NO RFC 7807 (`type`/`title`/`status`/`detail`) compliance, and no machine-readable `error_code` field.

```jsonc
// ✅ Real BE error (FastAPI default — both manual HTTPException and Pydantic 422)
{"detail": "run not found"}

// ✅ Real 422 (FastAPI auto) — array under detail
{"detail": [
  {"type": "missing", "loc": ["body", "username"], "msg": "Field required",
   "input": {"password": "demo"}}
]}

// ❌ NOT used — do not implement these without an ADR
{"error": {"code": "RUN_NOT_FOUND", "message": "...", "trace_id": "..."}}
{"type": "about:blank", "title": "Not Found", "status": 404, ...}  // RFC 7807
```

**Rule:**
- Keep `{detail: <string|list>}` envelope — change requires ADR (FE `lib/api.js` normalizes off this exact shape).
- Use `raise HTTPException(<status>, "<message>")` consistently; messages SHOULD be lower-case, short, no trailing period.
- Custom error codes (`error_code`, `error_id`) are **not currently emitted** — flagged as a gap; introduce via ADR if observability needs require it. Until then, `trace_id` propagates through OTel + structured logs (see `backend-architecture.md` §"Observability").

### Mutation response shape

| Pattern | Example endpoints | Shape |
|---------|-------------------|-------|
| Resource created (return id) | `POST /runs` | `{"run_id": "<id>"}` (line 340, 345) |
| Resource created (return full) | `POST /api/templates/{tid}/drafts` | full draft object (line 1145) |
| Decision / status change | `POST /approvals/{id}/decide` | full approval with `status, decided_by, comment, reason_category, reason_note` (line 450-453) |
| Lifecycle action | `POST /runs/{id}/cancel`, `POST /sessions/{id}/revoke`, `DELETE /api/templates/{tid}/drafts/{did}` | `{"status": "<verb>", "<entity_id_field>": "<id>"}` (line 411, 717, 1253) |
| Internal callback | `POST /api/internal/agent-invocations/{id}/progress` | `{"status": "ok"}` (line 1399) |

**Rule:** When creating a non-trivial resource, return the full object (matches `POST /api/templates/{tid}/drafts`). For state-changing operations on existing resources, return `{"status": "<verb>", "<id_field>": "<value>"}` — the FE invalidates by id, so the response must carry the id back.

---

## 5. REST Naming

### Resource pluralization

Endpoints use **plural nouns** for collections: `/runs`, `/approvals`, `/sessions`, `/uploads`, `/workflows`, `/artifacts`, `/api/templates`, `/api/agents`. Single-resource health endpoints use the singular: `/health`, `/healthz`. Stick with the plural convention for any new resource.

### Nesting depth — **max 2 levels**

```
✅ /api/runs/{run_id}/contributions             # services/api/app.py:814
✅ /api/runs/{run_id}/agent-work                # app.py:832
✅ /api/runs/{run_id}/audit                     # app.py:971
✅ /runs/{run_id}/source-files/{filename}       # app.py:496 (2 levels, file is a leaf)
✅ /api/templates/{tid}/drafts/{did}/publish    # app.py:1256 (action on nested resource)
❌ /api/runs/{run_id}/contributions/{cid}/comments/{kid}  # 4 levels → flatten
```

Beyond 2 levels of `/{id}` segments, flatten via query params or a separate top-level resource.

### Verb endpoints (action vs RPC)

The codebase mixes REST-pure verbs with action sub-resources. Reality:

| Style | Example | Evidence | Verdict |
|-------|---------|----------|---------|
| REST verb on collection | `POST /runs` (create), `GET /runs` (list), `GET /runs/{id}` (read) | app.py:304, 348, 353 | ✅ canonical |
| Action sub-resource (verb in path) | `POST /runs/{id}/cancel`, `POST /sessions/{id}/revoke`, `POST /api/templates/{tid}/drafts/{did}/publish`, `POST /approvals/{id}/decide` | app.py:387, 708, 1256, 430 | ✅ accepted — use when the action is not a simple state set |
| Custom server actions | `POST /api/templates/{tid}/validate`, `POST /api/templates/{tid}/dry-run`, `POST /uploads/preview` | app.py:1292, 1341, 246 | ✅ accepted for read-only computations that are too heavy for GET |

**Rule:**
- For CRUD: use REST verbs (`POST /<plural>`, `GET /<plural>`, `GET /<plural>/{id}`, `PUT /<plural>/{id}`, `DELETE /<plural>/{id}`).
- For "state machine transitions" (cancel a run, decide an approval, publish a draft): use `POST /<plural>/{id}/<verb>` (action sub-resource). Never PATCH for these.
- For "expensive read with body" (server-side validation, previews): `POST /<plural>/{id}/<noun>` is acceptable since GET cannot carry the request body.
- ❌ Don't introduce `/rpc/...` or JSON-RPC.

### kebab vs snake in path segments

- Path segments: **kebab-case** when multi-word (`/agent-work`, `/source-files`, `/dry-run`, `/test-send`, `/escalation-groups`, `/role-overrides`).
- Path parameters: snake_case Python identifiers (`{run_id}`, `{approval_id}`, `{session_id}`, `{tid}`, `{did}`, `{invocation_id}`).

---

## 6. SSE Event Format → per [ADR-0005](../roadmap/decisions/0005-sse-contract.md)

> **Status (W2-B closed 2026-05-20):** BE handlers SHIPPED. Implementation refs:
> `services/api/sse_bus.py` (pub-sub fan-out) + `services/api/app.py` "── SSE ──"
> block (3 endpoints). FE consumes via `services/ui/src/lib/sse.ts` polyfill.

### Endpoint catalog (3)

| Endpoint | Auth | Role allow-set | Events emitted |
|----------|------|----------------|----------------|
| `GET /api/approvals/stream` | `Depends(current_principal)` (Bearer header) | `finance.approver`, `finance.tax_lead`, `platform.admin` | `approval.created`, `approval.approved`, `approval.rejected` + heartbeat |
| `GET /api/runs/stream` | `Depends(current_principal)` (Bearer header) | `finance.tax_lead`, `finance.operator`, `finance.approver`, `finance.auditor`, `platform.admin` | `run.created`, `run.<status>` transitions + heartbeat |
| `GET /api/runs/{run_id}/events` | `Depends(current_principal)` (Bearer header) | same as `/api/runs/stream` | run-scoped: `run.*`, `step.*`, `approval.*`, `artifact.*`, audit events + heartbeat |

### Wire format — real response

Captured from the shipped endpoint (`GET /api/runs/run_abc/events`, single
`run.succeeded` event followed by a heartbeat comment):

```
id: 1
event: run.succeeded
data: {"event":"run.succeeded","data":{"status":"succeeded","actor":"system","run_id":"run_abc"},"ts":"2026-05-20T08:00:00.123Z","run_id":"run_abc"}

: ping

```

Notes on the wire bytes:

- Line separator is `\r\n` (sse-starlette default — RFC 8895 compliant).
- A heartbeat is an **SSE comment line** (`: ping\r\n\r\n`), NOT a data event.
  Browsers do not deliver comments to `onmessage`, so React Query cache is not
  invalidated by heartbeats — only `data:` lines trigger FE refetches.
- `id:` is a per-topic monotonic integer; the client echoes it as
  `Last-Event-ID` on reconnect (run-scoped endpoint replays from the
  in-process ring buffer; see `sse_bus.py::REPLAY_BUFFER_SIZE`).

### Envelope (mandatory inside `data:`)

```jsonc
{
  "event": "<event_name>",       // MUST match the `event:` line
  "data":  { /* event-specific payload (must be JSON object) */ },
  "ts":    "<ISO 8601 UTC, trailing Z, millisecond precision>",
  "run_id":   "<optional>",      // present on every run-scoped envelope
  "trace_id": "<optional>"       // OTel trace id for log↔trace pivot (W4+)
}
```

**Rules (enforced):**

- Implementation MUST use `sse_starlette.EventSourceResponse` with
  `ping=25` and a `ping_message_factory` that returns
  `ServerSentEvent(comment="ping")` (heartbeat is invisible to clients).
- Heartbeats fire every **25 s** — chosen to stay under common 30 s proxy
  idle limits without spamming the wire.
- The run-scoped endpoint MUST honour the `Last-Event-ID` header
  (in-process replay buffer = 128 envelopes per topic; see
  `sse_bus.py::REPLAY_BUFFER_SIZE`). The two global streams (`/runs/stream`,
  `/approvals/stream`) DROP missed events on reconnect — FE re-invalidates
  the `['runs']` / `['approvals']` query cache on any data event.
- **Auth:** Bearer header via `@microsoft/fetch-event-source` polyfill
  (`services/ui/src/lib/sse.ts`). The `?t=<token>` query shortcut is
  FORBIDDEN for SSE — long-lived streams would leak tokens into proxy
  access logs (§8 + ADR-0005 §Authorization lines 89-91).

❌ FORBIDDEN: WebSockets for these flows (rejected as A1 in ADR-0005). WS
reserved for `/sessions/{session_id}/browser` only (`services/api/app.py`
search `websocket_endpoint`).

---

## 7. Idempotency

**Audit verdict:** No endpoint accepts an `Idempotency-Key` header today.

```
$ grep -rn "Idempotency-Key\|idempotency_key" services/api/
# → 0 matches
```

For now, FE de-duplicates at the mutation layer (TanStack Query `useMutation`'s built-in retry/dedupe). Mutation endpoints that are not naturally idempotent (`POST /runs`, `POST /approvals/{id}/decide`) rely on:

- BE state checks: `/decide` rejects with 409 if `appr.status != "pending"` (`app.py:439-440`).
- FE preventing double-submit: button disabled while mutation pending.

### Recommended pattern (future, per ADR)

When introduced (W4+), new mutation endpoints SHOULD accept:

```
POST /api/<resource>
Idempotency-Key: <client-generated UUID v4>
Content-Type: application/json
```

- Server caches `(idempotency_key, principal.username) → (status, body)` for 24 h.
- Replay returns the cached response with `Idempotency-Replay: true` response header.
- Conflicting body for same key returns `409 Conflict` (`{"detail":"idempotency key reused with different payload"}`).

**Rule:** Until that ADR lands, idempotency is implicit (state-machine checks + 409). Do NOT silently swallow duplicate POSTs.

---

## 8. Auth

> Source of truth for roles: [ADR-0006](../roadmap/decisions/0006-rbac-matrix.md). This section is **transport-level only** — what credentials the client sends.

### Bearer token (default — 41/45 routes)

```
Authorization: Bearer <jwt>
```

- Dev (`AGENTOPS_DEV_AUTH=1`): HS256 signed via `JWT_DEV_SECRET`, issued by `POST /auth/login` from `SEED_USERS` (`services/api/auth.py:23-87`).
- Prod (`AGENTOPS_DEV_AUTH=0`): RS256 signed by Keycloak; verified via JWKS (`services/api/auth.py:154-170`). `POST /auth/login` proxies to Keycloak ROPC token endpoint (`auth.py:90-127`).
- Token TTL: 8 hours dev (`auth.py:85`); Keycloak realm config in prod.
- Roles claim resolution (`services/api/auth.py::_extract_roles`): the **union** (order-preserving, de-duplicated) of `claims["roles"]` (dev token) + `claims["realm_access"]["roles"]` (Keycloak realm roles) + `claims["resource_access"][KEYCLOAK_AUDIENCE]["roles"]` (Keycloak client roles of the API audience); a missing/non-list source contributes nothing, so no roles ⇒ `[]` (default DENY).

### Query-token (`?t=<jwt>`) — **download endpoints only**

Whitelisted via `current_principal_or_token` (`services/api/auth.py:199-234`):

| Endpoint | Why query token? |
|----------|------------------|
| `GET /runs/{run_id}/source-files/{filename}` | Browser `<a href>` download — cannot set headers |
| `GET /artifacts/{artifact_id}/download` | Same |

```
GET /artifacts/42/download?t=<jwt>
→ 302 Redirect: https://s3.agentops.test/<bucket>/<key>?X-Amz-...
```

**Rule:**
- ❌ FORBIDDEN to add `?t=` to any new endpoint without an ADR.
- ❌ FORBIDDEN for SSE (per ADR-0005 §"Authorization" — leaks token in proxy logs).
- Same JWT TTL as Bearer; no separate token type.

### WebSocket auth

`/sessions/{session_id}/browser` uses query-param `?token=<jwt>` (not `?t=`), validated manually via `_ws_authenticate` (`services/api/app.py:722-739`). Closes with code `4001`/`4003`/`4004` on auth failure (§4 status table). New WS endpoints MUST follow this pattern, NOT cookie / Bearer.

### Internal-only endpoints

`POST /api/internal/agent-invocations/{id}/progress|finish` (`services/api/app.py:1386, 1402`) verify a shared secret in `Authorization: Bearer <BROWSER_WORKER_INTERNAL_TOKEN>` (`app.py:1366-1371`). This is a **separate auth scheme** from user JWTs.

**Rule:** Any future `/api/internal/*` endpoint MUST use this shared-secret scheme and MUST NOT accept user JWTs.

### Cookie sessions

❌ Not used. The API is fully stateless / token-based.

### Per-endpoint role gates → ADR-0006

The full endpoint × role matrix lives in [ADR-0006 §"Endpoint → role matrix"](../roadmap/decisions/0006-rbac-matrix.md). Summary:

- Mutating routes use `Depends(require_permission("<key>"))`.
- Read-only routes use `Depends(current_principal)`.
- 4 endpoints currently lack ANY auth (`/api/runs/{id}/contributions`, `/api/runs/{id}/agent-work`, `/api/inbox`, `/api/runs/{id}/audit`) — **flagged as [P1] gap in ADR-0006 §"Identified Gaps"**. Convention: new endpoints MUST NOT ship without an explicit `Depends(...)`.

---

## 9. CORS

**Audit verdict** — `services/api/app.py:146-156`:

```python
_cors_origins = os.environ.get(
    "AGENTOPS_CORS_ALLOWED_ORIGINS",
    "http://localhost:3000,http://localhost:5173"
).split(",")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in _cors_origins if o.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
```

| Setting | Value | Notes |
|---------|-------|-------|
| `allow_origins` | env `AGENTOPS_CORS_ALLOWED_ORIGINS` (CSV), defaults `localhost:3000`, `localhost:5173` | Helm chart populates prod hostnames |
| `allow_credentials` | `True` | Required because FE attaches `Authorization` header |
| `allow_methods` | `*` | GET/POST/PUT/DELETE all allowed |
| `allow_headers` | `*` | Includes `Authorization`, `Content-Type`, `Last-Event-ID` |
| `expose_headers` | _(default, none)_ | If we ever need `Idempotency-Replay`, add it here |

**Rule:**
- Origins MUST be configured per env via `AGENTOPS_CORS_ALLOWED_ORIGINS`. NEVER set `allow_origins=["*"]` because `allow_credentials=True` requires explicit origins per CORS spec.
- Never relax `allow_credentials` to `False` — FE needs it for the SSE polyfill (passes `Bearer` from JS).
- New custom response headers (e.g., `Idempotency-Replay`) MUST be added to `expose_headers` to be readable from JS.

---

## 10. Versioning Policy

**Audit verdict:** The API has NO version segment in the path today. The `app.version="0.1.0"` (`app.py:134`) feeds the OpenAPI doc only.

### Decision

**Stability tiers (declared, not yet enforced):**

| Tier | Path prefix | Stability promise |
|------|-------------|-------------------|
| Stable v1 | `/api/<resource>/...` | Breaking changes require deprecation window + ADR |
| Internal | `/api/internal/...` | NO stability promise; may change between releases |
| Legacy | `/<resource>/...` (bare prefix) | Frozen; will be deprecated in W4 deprecation sweep |
| Experimental | n/a today | Use header `X-Aops-Experimental: true` on the client side when introduced |

### Breaking-change definitions

| Change | Breaking? | Required process |
|--------|-----------|------------------|
| Add a new optional response field | ❌ No | None |
| Add a new endpoint | ❌ No | None |
| Add a new optional request field | ❌ No | None |
| Add a new event in the SSE catalog | ❌ No | (per ADR-0005 §"Neutral") |
| Make an optional request field required | ✅ Yes | ADR + 90-day deprecation alias |
| Remove or rename a response field | ✅ Yes | ADR + 90-day deprecation alias |
| Change a HTTP status code | ✅ Yes | ADR + clear changelog row |
| Rename / remove an event name in SSE | ✅ Yes | ADR superseder, per ADR-0005 §"Neutral" |
| Rename a role string used by `require_permission` | ✅ Yes | ADR amending ADR-0006 |

### Deprecation timeline rule

- New endpoint with old behavior → add new endpoint, return `Deprecation: true` + `Sunset: <RFC 3339 date>` headers on old one for **90 days minimum**.
- Field-level deprecation: keep old + new in response for ≥90 days; emit `X-Aops-Deprecation: <field>=<reason>` response header (consumed by FE telemetry).
- For SSE event renames: emit BOTH old and new event for ≥90 days; ADR notes the cutover date.

### Path versioning vs header

**Choice: path versioning** (`/api/v2/...`) when v1 ever needs to break. Why not headers? Browser tools, Postman, curl all work with paths; headers require explicit config and are easy to forget.

❌ FORBIDDEN: Accept-Version header, custom `X-API-Version` request header, query-param `?v=`.

---

## 11. Endpoint Family Catalog (with real JSON examples)

Below: representative requests + responses captured from the codebase. Schemas are reverse-engineered from Pydantic models + `_store` return types; field types match Python type hints where present.

### 11.1 Runs

#### `POST /runs` — start a workflow run

Auth: `Depends(require_permission("<key>"))` (`app.py:307-308`).

```jsonc
// Request — services/api/app.py:299-302
{
  "workflow_id": "tax_reconciliation_v2",
  "inputs": {
    "cqt_files": ["uploads/finance.lead/up_abc/file1.xlsx"],
    "bi_file": "uploads/finance.lead/up_abc/bi.xlsx",
    "month": "2026-04"
  }
}

// Response 200
{"run_id": "run_5fa2b0c1d3e4"}

// Errors
// 404: workflow not found
// 500: failed to start workflow: <reason>
```

#### `GET /runs/{run_id}` — single run with nested data

Auth: `Depends(current_principal)`. Timestamps in GMT+7 (`app.py:366-384`).

```jsonc
// Response 200 (truncated)
{
  "run_id": "run_5fa2b0c1d3e4",
  "workflow_id": "tax_reconciliation_v2",
  "workflow_version": "1.0.0",
  "status": "succeeded",
  "started_at": "2026-05-20 15:10:00",
  "finished_at": "2026-05-20 15:18:42",
  "initiator": "finance.lead",
  "steps":      [ /* run_steps rows */ ],
  "artifacts":  [ /* artifacts rows */ ],
  "audit":     [ /* audit rows */ ],
  "approvals": [ /* approvals rows for this run */ ]
}
```

#### `POST /runs/{run_id}/cancel` — lifecycle action

```jsonc
// Response 200
{"status": "cancelled", "run_id": "run_5fa2b0c1d3e4"}

// 400 if status not in ("running","awaiting_approval")
{"detail": "cannot cancel run in status 'succeeded'"}
```

#### `GET /api/runs/{run_id}/events` — SSE stream → §6

### 11.2 Approvals

#### `GET /approvals?status=pending`

```jsonc
// Response 200
[
  {"approval_id": "appr_abc", "run_id": "run_xyz", "step_id": "review_step",
   "approver_role": "finance.approver", "status": "pending",
   "created_at": "2026-05-20T08:00:00+00:00", "comment": null}
]
```

#### `POST /approvals/{approval_id}/decide` — per [ADR-0002](../roadmap/decisions/0002-approval-reason-schema.md)

Auth: `require_permission("<key>")`.

```jsonc
// Request — app.py:421-427
{
  "status": "approved",
  "comment": null,
  "reason_category": "compliance",
  "reason_note": "Matches vendor master and PO line items."
}

// Response 200 — full approval row
{
  "approval_id": "appr_abc",
  "status": "approved",
  "decided_by": "finance.approver",
  "decided_at": "2026-05-20 15:30:00",
  "comment": "[compliance] Matches vendor master and PO line items.",
  "reason_category": "compliance",
  "reason_note": "Matches vendor master and PO line items."
}

// 409 if already decided
{"detail": "already decided: approved"}
```

**Rule (ADR-0002):**
- `reason_category` MUST be one of `compliance | risk | data_quality | process_exception | other`.
- `reason_note` SHOULD be ≥10 chars (FE-enforced). BE accepts shorter but logs a warning.
- Both fields snake_case across the wire; no camelCase transform.

### 11.3 Agents (catalog read)

#### `GET /api/agents`

```jsonc
// Response 200 — services/api/app.py:1426-1443
[
  {
    "agent_id": "ai_mapping_agent",
    "display_name": "AI Mapping Agent",
    "kind": "ai",
    "family": "mapping",
    "capabilities": ["map.columns"],
    "risk_level": "medium",
    "version": "1.0.0",
    "status": "active",
    "owner_role": "finance.tax_lead"
  }
]
```

#### `GET /api/agents/{agent_id}` — same shape, single object; 404 with `{"detail":"agent not found"}` if missing.

#### `GET /api/capabilities`

```jsonc
[{"name": "map.columns", "agent_count": 2}, {"name": "reconcile.tax", "agent_count": 1}]
```

### 11.4 Health / Version

#### `GET /health`, `GET /healthz`

```jsonc
{"status": "ok"}
```

Both are unauthenticated. Liveness only — does not probe DB / Temporal / MinIO. (See `backend-architecture.md` §"Health & probes" for the readiness story.)

#### Version endpoint

❌ **GAP:** there is no `GET /version` endpoint today. The app version is exposed only via `/docs` (OpenAPI). **Action:** track as a Pillar 04 backlog item to add `GET /api/version` returning `{"name":"HO AgentOps API","version":"0.1.0","git_sha":"...","build_time":"..."}`. Do not invent the endpoint here; the convention reserves the path.

### 11.5 Templates / Drafts (Workflow Builder)

#### `POST /api/templates/{tid}/drafts`

```jsonc
// Request — services/api/app.py:1090-1095
{"name": "PO Workflow v2 draft", "nodes": [], "edges": [], "metadata": {}}

// Response 200 — full draft
{
  "id": "draft_a1b2c3d4e5f6",
  "owner": "finance.lead",
  "name": "PO Workflow v2 draft",
  "status": "draft",
  "created_at": "2026-05-20T15:00:00+07:00",
  "updated_at": "2026-05-20T15:00:00+07:00"
}
```

#### `POST /api/templates/{tid}/dry-run`

```jsonc
// Response 200 — services/api/app.py:1341-1358
{
  "success": true,
  "total_steps": 3,
  "traces": [
    {"step_id": "n1", "step_type": "fetch", "label": "Fetch CQT",
     "status": "simulated", "duration_ms": 120,
     "output_preview": "Mock output for Fetch CQT"}
  ]
}
```

---

## 12. Anti-patterns & Known Smells

These are real issues in the current codebase. **DO NOT replicate them in new code.** Each is tracked for cleanup in the cited stream/ADR.

| Smell | Evidence | Owner / cleanup |
|-------|----------|-----------------|
| ~~4 endpoints lack ANY auth~~ — **CLOSED 2026-05-20 (Wave 1 Stream A, commit `ed5c516`)**: all 4 retrofitted with a role gate (then `require_role`, since replaced by `Depends(require_permission("<key>"))`; TD-1008); allowlist `scripts/.be-checks-allowlist.json` `entries=[]`; `scripts/check-be-auth.mjs` CI gate blocks regression | (historical) | guard = `check-be-auth.mjs` CI gate |
| Mixed `/api/` vs bare-prefix routes (two generations) | app.py:165-707 (bare) vs app.py:814-1480 (`/api/...`) | Pillar 04 W4.x deprecation sweep |
| Timestamps in `/runs/*` returned as GMT+7 strings, all other routes return ISO UTC | `_convert_timestamps_to_local` (app.py:366-384) | Pick one (recommend ISO UTC + FE localizes). ADR required. |
| `POST /runs` returns 200 not 201 | app.py:340, 345 | Cosmetic; not breaking. Next breaking ADR may align. |
| No `Idempotency-Key` support anywhere | §7 audit | Tracked; introduce via ADR before any payment-like endpoint |
| No `GET /api/version` endpoint | §11.4 | Pillar 04 backlog |
| Manual `principal.has_any([...])` for WebSocket auth | app.py:752 | ADR-0006 §"Implementation Tasks" — extract `_require_roles_ws` helper |
| ~~FE references roles that don't exist in BE token claims~~ — **CLOSED 2026-05-20 (Wave 3 Stream C, commits `37ede7c`, `82662cd`, `c51723c`, `06e1d11`)**: `workflow.publish` + `builder.finance` + `builder.tax` added to BE `VALID_ROLES` + Keycloak realm-export; FE renamed `admin.platform` → `platform.admin` (grep returns 0 hits in `services/ui/src/`) | (historical) | ADR-0006 §Gap closure 2026-05-20 |
| FastAPI default error `{"detail": ...}` — no machine-readable `error_code` | §4 | Acceptable for now; revisit only if FE i18n needs it |
| `_store._conn()` / `_store._exec()` private accessors used in routes | app.py:817, 836, 1136 etc. | Pillar 04 cleanup — move queries into `Store` public methods |

---

## 13. Documentation discoverability

- OpenAPI / Swagger UI: `GET /docs` (FastAPI default), `GET /redoc`. Always reflects the running code.
- OpenAPI JSON: `GET /openapi.json`. SHOULD be checked into `docs/` snapshots once stable (out of scope here).
- Every new endpoint MUST add a docstring on the route handler (FastAPI surfaces it in the OpenAPI `description`). Examples: `services/api/app.py:474-480`, `app.py:1126`.

**Rule:** No endpoint ships without a one-paragraph docstring. The docstring is the FE↔BE contract negotiation surface — it MUST cover (a) auth required, (b) request body shape (or "no body"), (c) response shape, (d) error conditions.

---

## 14. Change process

1. Propose change → open a [Pillar 04 task](../roadmap/pillars/04-agent-runtime-and-governance.html) referencing this convention.
2. If the change is breaking (per §10 table): add an ADR to `docs/roadmap/decisions/`.
3. Update this convention in the same PR as the code change. Convention drift > 1 PR is forbidden.
4. Update `services/ui/src/lib/api.ts` (or `api.js`) in the same PR for any new endpoint or response shape change.
5. Tag PR with `area:api-contract` so the convention-keeper review is auto-requested.

---

## References

- [ADR-0002 — Approval reason schema](../roadmap/decisions/0002-approval-reason-schema.md)
- [ADR-0005 — SSE contract](../roadmap/decisions/0005-sse-contract.md)
- [ADR-0006 — RBAC matrix](../roadmap/decisions/0006-rbac-matrix.md)
- [backend-architecture.md](backend-architecture.md) — service-layer shape, persistence, observability
- [frontend-architecture.md §6](frontend-architecture.md#6-data-fetching) — FE consumer side
- Pillar 04 — [docs/roadmap/pillars/04-agent-runtime-and-governance.html](../roadmap/pillars/04-agent-runtime-and-governance.html)
- Code: `services/api/app.py`, `services/api/auth.py`, `services/api/routes_notification.py`
