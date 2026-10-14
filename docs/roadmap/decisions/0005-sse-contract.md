# ADR-0005 — SSE contract: endpoints, envelope, reconnect, heartbeat

**Status:** Accepted
**Auto-lock rationale (historical):** Single decision-maker (vendor.01@frt.vn) + audit-based: the FE already consumes 3 SSE endpoints via a typed client (`services/ui/src/lib/sse.ts:1-31`) + hook (`services/ui/src/hooks/useSSE.ts:1-65`) with exponential-reconnect + polling fallback. Backend handlers for these endpoints were **NOT yet implemented** in `services/api/app.py` at the time of the original lock — `grep -E "EventSource|StreamingResponse|event-stream"` over `services/api/` returned zero hits. This ADR codified the FE-side contract (which was real, shipped, and consumed by 3 pages) and **established the BE contract** that the Conformance Closure plan's Wave 2 (Stream B) then implemented. The BE-side gap was closed on 2026-05-20 (see "Gap closure 2026-05-20" subsection below); Status flipped from `Auto-locked-with-gap` to `Accepted` at P4 (Stream D) of the same plan.
**PM revisit deadline:** 2026-08-19 (90-day regular cycle, restored after gap closure)
**Date:** 2026-05-20
**Decider:** vendor.01@frt.vn
**Affected pillars / streams:** Pillar 03 (FE — S13 E4, S14/S15) · Pillar 04 (BE — production heartbeat fix, new SSE endpoints)
**Related plan(s):** `docs/plans/roadmap-reset-master-plan.html` §4 row D-005

---

## Context

The FE has shipped three SSE consumers (Approvals page, Runs list, RunDetail) but the BE has no `text/event-stream` handlers yet. The FE handles this gracefully — `useSSE.ts:42-48` falls back to polling after 3 failed retries — but production needs real streams to remove the 10s polling lag and to support the workflow builder (S14) + offline approvals (S15). This ADR locks the contract on both sides so the BE work in W3 can land without re-negotiating event names or envelope.

**Audit evidence — FE (real, shipped):**

- `services/ui/src/lib/sse.ts:1-31` — `connectSSE({url, onMessage, onError, signal})` wraps `@microsoft/fetch-event-source` (Microsoft SSE polyfill, supports Bearer headers, keeps connection open when tab hidden via `openWhenHidden: true`). Authorization header `Bearer ${localStorage.getItem('token')}`. AbortController-based teardown.
- `services/ui/src/hooks/useSSE.ts:1-65` — Reconnect strategy: increments retry counter on each `onerror`; after 3 errors switches `modeRef` to `'polling'` and starts `setInterval(invalidate, fallbackInterval)` (default `10_000` ms). On any successful message, resets retry counter.
- `services/ui/src/pages-next/Approvals.tsx:74` — `useSSE({ url: '/api/approvals/stream', queryKeys: [['approvals']], enabled: true })`
- `services/ui/src/pages-next/Runs.tsx:48` — `useSSE({ url: '/api/runs/stream', queryKeys: [['runs']], enabled: true })`
- `services/ui/src/pages-next/RunDetail.tsx:99-107` — `connectSSE({ url: '/api/runs/${id}/events', onMessage: () => qc.invalidateQueries({queryKey: ['run', id]}) })`

**Audit evidence — BE (gap):**

- `grep -rn "EventSourceResponse\|StreamingResponse\|text/event-stream" services/api/` → **zero matches**.
- `services/api/app.py` lists 41 routes (`@app.get`/`@app.post`/...) but none expose SSE. The 3 URLs the FE calls (`/api/approvals/stream`, `/api/runs/stream`, `/api/runs/{id}/events`) do not exist server-side.
- FE falls back to polling, so feature works, but with 10s lag and no heartbeat → connection state unobservable.

## Decision

The platform MUST implement Server-Sent Events on the following contract.

### Endpoints (BE — to implement in W3.x)

| Endpoint | Method | Auth | Emits | Closes when |
|----------|--------|------|-------|-------------|
| `GET /api/approvals/stream` | GET | Bearer (any role with `current_principal`) | `approval.created`, `approval.updated`, `approval.decided`, `heartbeat` | Client disconnects or session expires |
| `GET /api/runs/stream` | GET | Bearer (any role with `current_principal`) | `run.created`, `run.updated`, `run.completed`, `run.failed`, `heartbeat` | Client disconnects |
| `GET /api/runs/{run_id}/events` | GET | Bearer (any role with `current_principal`) | `run.step.started`, `run.step.completed`, `run.step.failed`, `run.audit.appended`, `run.approval.pending`, `heartbeat` | Run reaches terminal state OR client disconnects |

Implementation MUST use FastAPI `StreamingResponse(media_type="text/event-stream")` (or `sse-starlette.EventSourceResponse` if added). Per-endpoint async generator yields lines per SSE wire format:

```
event: <event_name>
data: <json envelope>
id: <monotonic event id>

```

(blank line terminator).

### Event envelope (BE → FE)

Each `data:` line MUST be a single JSON object:

```json
{
  "event": "<event_name>",
  "data": { /* event-specific payload */ },
  "ts": "<ISO8601 UTC>",
  "run_id": "<optional, if scoped>",
  "trace_id": "<optional, from OpenTelemetry span>"
}
```

The `event:` line and the `event` field inside `data:` MUST match. Including `event` inside the JSON envelope is intentional redundancy so consumers that only read `data` (e.g., raw curl, audit replay) still know the type.

### Heartbeat

Every connection MUST emit a `heartbeat` event at least every **25 seconds** (chosen to stay under common 30s proxy idle timeouts):

```
event: heartbeat
data: {"event":"heartbeat","ts":"2026-05-20T08:00:00Z"}
id: hb-<unix_ms>
```

FE MUST treat heartbeats as "stream alive" — explicitly reset `retriesRef` to 0 (currently only resets on data messages; add heartbeat to the reset path).

### Reconnection

- FE retries via `@microsoft/fetch-event-source` default backoff (1s initial, configurable). After 3 consecutive `onerror` callbacks, FE switches to polling fallback (10s interval, see `useSSE.ts:42-48`).
- BE SHOULD honour the `Last-Event-ID` request header on reconnect and replay missed events for `/api/runs/{id}/events` (other streams MAY drop missed events; consumers re-fetch on the React Query invalidation).

### Authorization

- Bearer token via `Authorization` header (provided by the fetch-event-source polyfill, NOT raw EventSource). Token from `localStorage.getItem('token')`.
- BE MUST authenticate via `Depends(current_principal)`. The query-param `?t=<token>` shortcut (used for downloads, see `auth.py:199-234`) MUST NOT be enabled for SSE — these streams are long-lived and would leak the token into proxy access logs.

### Span / log emission

- Each event emitted SHOULD be wrapped in a span (`tracer.start_as_current_span("sse.emit")` with attributes `sse.event=<name>`, `sse.endpoint=<path>`). If a parent span exists (e.g., the activity that triggered the event), continue it; otherwise start a new root span. The `trace_id` field in the envelope SHOULD carry the span's trace ID for log↔trace pivot in Grafana.

## Consequences

### Positive
- Removes 10s polling lag on approvals + runs lists.
- RunDetail timeline updates in real time during workflow execution.
- Workflow Builder (S14) gets a clear event taxonomy to subscribe to (run.step.* etc.).
- Heartbeat enables connection-state UI (toast on stream loss).

### Negative
- BE side requires per-endpoint async generators + Temporal event subscription (`/api/runs/{id}/events` needs to subscribe to Temporal workflow signals or poll the in-process `bus.signal` stream — non-trivial).
- 25s heartbeat × many concurrent clients × per-tenant streams = non-zero network overhead; mitigate via collector batching at FastAPI level.
- Bearer in `Authorization` header means SSE only works through the `@microsoft/fetch-event-source` polyfill (native `EventSource` does NOT support custom headers); FE already uses the polyfill.

### Neutral
- Event names use dot-namespacing (`run.step.started`) for grep-ability. They are NOT semantic versions — adding a new event is non-breaking, removing/renaming is breaking and needs an ADR superseder.

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | WebSockets | Bidirectional we don't need; SSE is HTTP/1.1 → works through corporate proxies + Cloudflare unchanged; Bearer header via polyfill is sufficient. WS adds reconnection complexity and auth-on-upgrade headaches. |
| A2 | Long polling | The current polling fallback. Acceptable as fallback, not as primary — defeats the whole point. |
| A3 | Pure GraphQL subscriptions | We don't have a GraphQL server. Net-new infrastructure to solve a solved problem. |
| A4 | Use Temporal's signal stream directly (proxy WS) | Tightly couples FE to Temporal internals; would break if we ever swap workflow engine. |

## Implementation Tasks

### Backend (`services/api/`) — **gap: not yet implemented**
- `services/api/app.py` (new section "── SSE ──") — Add `GET /api/approvals/stream`, `GET /api/runs/stream`, `GET /api/runs/{run_id}/events`. Each uses `StreamingResponse(media_type="text/event-stream")` or `sse-starlette.EventSourceResponse`.
- `services/api/bus.py` (existing in-process bus) — Extend to expose an async iterator subscription so SSE generators can `async for event in bus.subscribe(channel)`.
- `services/api/sse_format.py` (new) — Helper `format_sse(event_name, data, *, event_id=None, retry=None) -> bytes` returning the canonical multi-line wire format with envelope.
- `services/requirements.txt` — Consider adding `sse-starlette` (optional). Pin in W2.1 via Context7.
- Heartbeat: per-stream `asyncio.create_task(heartbeat_loop(queue))` emitting every 25s.
- Auth: `Depends(current_principal)` only; reject `?t=` query token explicitly.

### Frontend (`services/ui/src/`) — mostly already implemented
- `services/ui/src/lib/sse.ts:1-31` — Already correct. Add JSDoc citing this ADR. Add `onHeartbeat?: () => void` to options + reset retry counter on heartbeat.
- `services/ui/src/hooks/useSSE.ts:42-48` — Hook to `event: 'heartbeat'` messages and reset `retriesRef.current = 0`. Currently only resets on any `onmessage`, which works because `connectSSE` calls `onMessage` for heartbeats too — verify this stays true.
- `services/ui/src/components/composite/NotificationCenter.tsx` (if exists, else create in W3) — Single SSE subscriber that fans out to toast + badge. Avoid N independent connections per page.
- `services/ui/src/pages-next/RunDetail.tsx:99-107` — Already uses `connectSSE` directly; consider migrating to `useSSE` for consistent fallback.

### Tests
- `services/tests/test_sse_streams.py` (new) — Use `httpx.AsyncClient` to assert: (a) wire format matches `event:\ndata:\nid:\n\n`, (b) JSON envelope schema, (c) heartbeat every 25s, (d) 401 without Bearer, (e) `?t=` query-token rejected (compare with `/artifacts/{id}/download` which accepts it).
- `services/ui/src/__tests__/useSSE.test.tsx` (new) — Mock EventSource via `@microsoft/fetch-event-source` shim; assert retry-then-polling-fallback behaviour.

### Documentation
- `docs/conventions/api-contract.md` (W2.1 will create — explicitly waits for this ADR per plan §5 Stream B) — "SSE" section codifying the envelope + event taxonomy.
- `docs/devops-deployment/ingress-and-tls.md` — Ensure nginx / Cloudflare config disables buffering for `text/event-stream` (`proxy_buffering off;`, `X-Accel-Buffering: no`).

## Gap closure 2026-05-20

This subsection records the closure of the BE-side implementation gap flagged at the original auto-lock. Appended by P4 (Stream D — Allowlist retire + ADR close) of the **Conformance Closure** plan (`docs/plans/rbac-sse-gap-closure-plan.html`, PM-locked 2026-05-20) after Wave 2 (Stream B) landed all three SSE handlers, their pub-sub fan-out, ADR-0005 envelope shape, 25 s heartbeat, and `Last-Event-ID` replay (run-scoped only).

### What changed (Wave 2 · Stream B)

1. **3 SSE endpoints live** in `services/api/app.py` (SSE block at the file tail):
   - `GET /api/runs/{run_id}/events` — run-scoped lifecycle stream; honours `Last-Event-ID`.
   - `GET /api/approvals/stream` — global approvals fan-out.
   - `GET /api/runs/stream` — global runs fan-out.

   All three: `Depends(current_principal)` + `Principal.has_any(allow_set)` role gate. `?t=<token>` query shortcut intentionally **not** enabled (would leak the JWT into proxy access logs — see §Authorization above).

2. **In-process pub-sub bus** in `services/api/sse_bus.py` (NEW): `publish` (async) / `publish_sync` (callable from blocking code) / `subscribe(topic, last_event_id=None)` async context-manager. Bounded subscriber queue (`QUEUE_MAXSIZE=256`, oldest-drop on overflow). Per-topic replay ring buffer (`REPLAY_BUFFER_SIZE=128`) feeds `Last-Event-ID` replay. Single-process only — `uvicorn --workers 1` invariant flagged in `infra/helm/agentops-api/values.yaml` (W2-Review patch `979d02e`).

3. **Audit fan-out hook** in `services/runtime/store.py::Store.audit` (`store.py:357-385`): every audit row also fans out to the run-scoped topic + the matching global topic (`run.*` → `runs:global`, `approval.*` → `approvals:global`). Wrapped in `try/except` — bus failure can never break the audit write.

4. **Envelope per spec**: `{event, data, ts, run_id?, trace_id?}`; ISO-8601 UTC `ts` with trailing `Z`. Heartbeat = SSE comment line (`: ping\n\n`) every 25 s — does NOT produce a data event on the client. `_SSE_HEARTBEAT_SECONDS=25` constant + module-level patch point for tests.

5. **Test coverage** in `services/tests/test_sse_streams.py` (NEW): 11 cases — auth gates (401/403), envelope shape, both global streams receive published events, heartbeat fires within the interval, `Last-Event-ID` replay on the run-scoped endpoint, end-to-end `Store.audit → bus → subscriber`. Uses a real `uvicorn.Server` in a daemon thread for the streaming tests (ASGITransport-only would buffer the body).

6. **Conventions docs** updated with REAL examples: `docs/conventions/api-contract.md` §6 SSE + `docs/conventions/backend-architecture.md` §9 SSE.

7. **`sse-starlette` pinned** at `>=2.1.3,<3.0` in `services/requirements.txt` (Context7 confirmed 2.x is the current stable line; `EventSourceResponse` + `ping_message_factory` are the idiomatic current API).

### Verification

```
$ grep -nE "EventSourceResponse|event-stream" services/api/app.py
1525: from sse_starlette import EventSourceResponse, ServerSentEvent  # noqa: E402
1611: ) -> EventSourceResponse:
1639: ) -> EventSourceResponse:
1663: ) -> EventSourceResponse:

$ .venv/bin/pytest services/tests/test_sse_streams.py -ra --timeout=30
======================= 11 passed, 19 warnings in 6.18s ========================

$ node scripts/check-be-auth.mjs
[be-auth] OK — no NEW routes missing auth, no expired allowlist entries.
```

### Wave-2 commits (chronological)

- `b368703` feat(api/sse): in-process pub-sub bus for ADR-0005 fan-out
- `a55212d` feat(api): 3 SSE endpoints (runs/approvals/run-events) per ADR-0005
- `cf0a9b9` test(api/sse): envelope + heartbeat + Last-Event-ID + auth
- `744564c` docs(conventions): API §6 + BE §9 — real SSE examples
- `a626410` docs(design): SDD W2 subsection — Stream B closure
- `b26d2be` fix(api/sse): single datetime.now snapshot in _utc_now_iso (W2-Review)
- `979d02e` docs(helm/agentops-api): comment SSE single-replica invariant on replicaCount (W2-Review)
- `e2c1fc2` docs(design): SDD W2-Review subsection — senior review log (Opus 4.7)

See also the Wave 2 senior review log inside `docs/design/rbac-sse-gap-closure-sdd.html` `<section id="wave-2">` (verdict: APPROVED · 0 P0-P2).

## References

- Plan: `docs/plans/roadmap-reset-master-plan.html` §4 row D-005
- SSE spec: <https://html.spec.whatwg.org/multipage/server-sent-events.html>
- Polyfill: <https://github.com/Azure/fetch-event-source>
- Code evidence — FE: `services/ui/src/lib/sse.ts:1-31`, `services/ui/src/hooks/useSSE.ts:1-65`, `services/ui/src/pages-next/{Approvals,Runs,RunDetail}.tsx`
- Code evidence — BE gap: `grep -rn "event-stream" services/api/` = 0 hits
- Related ADRs: ADR-0004 (Telemetry — SSE handlers MUST emit spans), ADR-0006 (RBAC — endpoints use `current_principal`)
