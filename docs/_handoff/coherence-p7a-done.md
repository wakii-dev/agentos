# Coherence P7a — split app.py debt — DONE (no commit)

> Branch `harden/uc10-succeed`. Mechanical, behavior-preserving move. **STOPPED before commit/push** per task.

## What & why
`services/api/app.py` was **1036 LOC** (> 500 guardrail) — an ASSEMBLY file hosting ~600 LOC of
inline route handlers. Extracted the inline endpoints into cohesive `routes_*.py` routers
(`APIRouter`, `include_router`'d like the existing routers) and moved the import-time boot wiring +
the approval-signal reconciler to a pure `_app_bootstrap.py` helper. `app.py` is now a **458 LOC**
thin entrypoint (FastAPI create + lifespan + middleware + singletons + signal helpers + router
assembly). No logic / path / auth / response change.

## Modules extracted (each < 500 LOC)
| Module | LOC | Endpoints / contents |
|---|---|---|
| `services/api/routes_auth.py` | 58 | `POST /auth/login`, `GET /auth/me`, `LoginRequest` |
| `services/api/routes_uploads.py` | 83 | `POST /uploads`, `POST /uploads/preview`, `UploadPreviewRequest` |
| `services/api/routes_approvals.py` | 100 | `GET /approvals`, `POST /approvals/{id}/decide`, `ApprovalDecision` |
| `services/api/routes_audit_inbox.py` | 69 | `GET /audit`, `GET /inbox` |
| `services/api/routes_policies.py` | 58 | `GET /policies`, `/policies/decisions`, `/policies/decisions/{id}` |
| `services/api/routes_internal.py` | 93 | `POST /internal/agent-invocations/{id}/progress` & `/finish` + 2 bodies |
| `services/api/routes_streams.py` | 90 | SSE `/runs/{id}/events`, `/approvals/stream`, `/runs/stream` + `_authorize`/`_subscriber_tenant` |
| `services/api/_app_bootstrap.py` | 247 | `init_otel`, `bootstrap_store`, `seed_registries`, `signal_reconciler_loop` (no router) |

## What STAYS in app.py (assembly + test-pinned)
- Singletons `_store` / `_executor` / `_temporal_client`; `_get_temporal_client`; `get_store` / `get_executor`.
- Shared signal helpers `_deliver_approval_signal` + `_signal_workflow_approve` — kept verbatim using the
  module globals because the app-level no-wedge tests monkeypatch `app._store` / `app._get_temporal_client` /
  `app.get_require_temporal` / `app._signal_workflow_approve` and call `app._deliver_approval_signal(...)` directly.
- `_lifespan`, FastAPI create + OTel/Prometheus instrumentation + CORS + `_TraceMiddleware`,
  the trivial `/health` + `/healthz` probes, the router include block, `_sort_routes_static_first()`.
- `bus` and `WORKSPACE_DIR` imports kept (test-pinned: `app.bus.signal`, `app.WORKSPACE_DIR`).
- The reconciler moved to `_app_bootstrap` but resolves the app singletons lazily via `from . import app`
  (resolution byte-identical to the original inline loop); `_lifespan` starts it unchanged.

## EXIT GATE evidence (by command)

### #1 — LOC (each < 500)
```
458 services/api/app.py        (was 1036)
 58 services/api/routes_auth.py
 83 services/api/routes_uploads.py
100 services/api/routes_approvals.py
 69 services/api/routes_audit_inbox.py
 58 services/api/routes_policies.py
 93 services/api/routes_internal.py
 90 services/api/routes_streams.py
247 services/api/_app_bootstrap.py
```

### #2 — Route-table identity (HEAD vs after)
Dumped `sorted((r.path, tuple(sorted(r.methods))) for r in app.routes)` from the live app.
- BEFORE (HEAD, unmodified app.py): **246 routes** → `tmp/route_before.txt`
- AFTER (post-split + post-fix): **246 routes** → `tmp/route_after.txt` / `tmp/route_after2.txt`
- `diff tmp/route_before.txt tmp/route_after.txt` → **EMPTY (identical)**. No endpoint added/removed/renamed.
- Method set per path identical; the static-first sort runs after all includes so matching precedence is unchanged.

### #3 — full route/auth/approval/upload/policy/stream/internal/audit/inbox suite
`pytest -k "auth or upload or approval or policy or audit or inbox or stream or internal or app or route" -p no:cacheprovider -o addopts='' -q`
- First post-split run surfaced 4 failed + 6 errors — ALL in 3 white-box files (symbols moved modules) +
  one real tenant-gate regression. Fixed (see below); the 3 files re-run **39 passed / 0 failed**.
- Full re-run: **1162 passed, 19 skipped, 0 failed** (exit 0). (Prior run 1152 passed + the 10 fixed = 1162.)

### #4 — broad regression (teams / coherence / runs / workflow)
`pytest -k "teams or coherence or runs or workflow" -p no:cacheprovider -o addopts='' -q`
→ **458 passed, 2 skipped, 0 failed**.

## Fixes applied during verification (all behavior-preserving)
1. **Real regression** — `sse_run_events` (and `decide`) must resolve the run store for the tenant gate via
   `from .routes_runs import _get_store` exactly as the original app.py (the cross-tenant tests patch
   `routes_runs._get_store`). An early "use the local store" simplification 404'd `test_run_events_403_cross_tenant`;
   reverted to the verbatim path. (`decide` aliases it `_runs_get_store` to avoid a local-shadow `UnboundLocalError`.)
2. **§5.3 white-box patch targets follow the moved symbol** (assertions unchanged):
   - `test_gating_sse_approvals_tenant` → calls `routes_streams._drain_subscription`.
   - `test_sse_streams.fast_heartbeat` → patches `routes_streams._SSE_HEARTBEAT_SECONDS`.
   - `test_ma3a_router` → patches `routes_uploads.build_upload_preview`.

## SDD
`docs/design/teams-wizard-coherence.html` — appended **Stage P7a** section (Design / File Changes /
Boundary shape / Verification), matching the existing stage style.

## Scope check vs task
- [x] Inline handlers extracted into cohesive `routes_*.py` routers, `include_router`'d in app.py.
- [x] app.py < 500 (458) and every new module < 500.
- [x] EXACT route paths/methods/auth deps/response shapes preserved (route table identical, 246==246).
- [x] SSE endpoints moved verbatim (StreamingResponse/event-bus behaviour unchanged).
- [x] No new dependency, no new endpoint, generic tier.
- [x] SDD Stage P7a appended.
- [x] Exit gates #1–#4 satisfied.
- [x] No commit / no push (stopped here).
