# Scan — RUN flow (create → start → monitor → run detail)

> Read-only stability/regression audit. No code changed. Scope: `routes_runs*.py`, `_runs_helpers.py`, `sse_bus.py`, `sse_drain.py`, `workflow.py`, `executor.py`, `dag_scheduler.py`, `store.py` (run/step methods), `RunNew.tsx`, `RunDetail.tsx`, `lib/api.ts`, `types/api.ts`, plus SSE consumers (`useAgentWork.ts`, `useSSE.ts`, `lib/sse.ts`) and the DB `chk_*` constraints.
> Verdict up-front: the run flow has been heavily hardened (terminal-state guard, dual-engine parity, fail-loud refs, tenant gates). **No P0/P1 found.** Remaining issues are P2/P3 — listed with concrete `file:line`.

## 1. Run status vocabulary (DB CHECK vs backend vs UI)

| Surface | Values | Source |
|---|---|---|
| **DB `chk_runs_status`** | `pending, running, awaiting_approval, succeeded, failed, cancelled` | `migrations/status_checks.py:64` |
| **DB `chk_run_steps_status`** | `running, succeeded, failed, skipped` (NO `pending`, NO `queued`) | `migrations/status_checks.py:68` |
| **Backend `RunStatus` enum** | `pending, running, awaiting_approval, succeeded, failed, cancelled` | `executor.py:51` |
| **DAGScheduler return** | `succeeded, waiting, failed, partial_failure` — `partial_failure`/`waiting` mapped to DB terminal in `_run_dag` (never persisted raw) | `dag_scheduler.py:171-176`, `executor.py:248-256` |
| **Backend node status** (agent-work) | `pending` (default) · `running/succeeded/failed/skipped` (run_steps) · `queued` (rerun invocation) | `_runs_helpers.py:548`, `routes_runs.py:462` |
| **UI run `RunStatus`** | `pending, running, **completed**, succeeded, failed, cancelled, awaiting_approval` | `types/api.ts:17` |
| **UI RunDetail `STATUS_MAP`** | `succeeded, completed, failed, cancelled, running, awaiting_approval, pending` | `RunDetail.tsx:30-32` |
| **UI Runs list `STATUS_MAP`** | `succeeded, completed, running, pending, awaiting_approval, failed, cancelled` | `Runs.tsx:51-59` |
| **UI `AgentStatus`** (node) | `pending, queued, running, succeeded, failed, skipped, cancelled` | `agent-work.ts:9-16` |
| **UI `TERMINAL_RUN_STATUSES`** | `succeeded, **completed**, failed, cancelled` | `agent-work.ts` |

Coverage verdict: UI covers **every** status the backend can emit (no missing-status gap). Two divergences: (a) `completed` exists only in the UI — backend never writes it (phantom); (b) node status `cancelled` is in the UI union but no backend node ever emits it.

Transitions (who writes):
- `create_run` inserts **`running`** directly (NOT `pending`) — `store.py:288`. So `pending` is dead vocabulary for the `runs` row (only used as a synthesized DAG-node default).
- `set_run_status` writes `awaiting_approval → running → {succeeded|failed}` — `executor.py`, `executor_governance.py:242/246/330/336`, workflow `set_run_status` activity `workflow.py:541`.
- Cancel route writes `cancelled` — `routes_runs.py:393`.
- **Terminal guard**: `set_run_status` UPDATE `WHERE status NOT IN (terminal) OR status=<new>` — a terminal row can't be clobbered to a *different* terminal (`store.py:319-345`); Temporal `CancelledError` caught first and NOT downgraded to failed (`workflow.py:1+`, except-CancelledError branch).

## 2. End-to-end flow + endpoint/SSE table

`RunNew.onStartRun` (`RunNew.tsx:300`) → `api.startRun` → `POST /runs` → tenant-scoped workflow lookup + R-2 stepless gate + session preflight/bind → Temporal `RunWorkflow` (or dev in-process `Executor`) → per step `step_started/step_finished` + `agent_invocations`/`contributions` → `store.audit` fan-out to `sse_bus` → `RunDetail` (`getRun` 5s poll) + `useAgentWork` (`GET /agent-work`, 5s poll + SSE invalidate) render DAG.

| Method · Path | Shape (response) | File |
|---|---|---|
| `POST /runs` | `{run_id}` ; 422 `{error:NOT_RUNNABLE}` ; 409 `{error:SESSION_EXPIRED|SESSION_REQUIRED}` ; 503 | `routes_runs.py:142` |
| `GET /runs` | `{items,page,page_size,total}` (tenant-scoped) | `routes_runs.py:300` |
| `GET /runs/{id}` | run row + `steps,artifacts,audit,approvals` (+ ts→GMT+7) | `routes_runs.py:319` |
| `POST /runs/{id}/cancel` | `{status,run_id}` ; 400 if not running/awaiting | `routes_runs.py:344` |
| `POST /runs/{id}/agents/{agent_id}/rerun` | `{invocation_id,status,agent_id}` or `{status:feature_disabled}` | `routes_runs.py:417` |
| `GET /runs/{id}/agent-work` | `{run_id,workflow,status,nodes,edges,phases,handoffs,trust_signals,domains,initiator}` | `routes_runs_views.py:130` |
| `GET /runs/{id}/contributions` / `/artifacts` / `/source-files` / `/audit` | lists | `routes_runs_views.py` |
| `POST /runs/cross-domain` | `{run_id,mode,persisted,...}` (L5, default-OFF→404) | `routes_runs_cross_domain.py:135` |
| **SSE** `GET /runs/{id}/events` | frame: `event=<event_type>`, `data=<full envelope json>`, `id=<seq>` | `app.py:854`, drain `sse_drain.py:38` |
| **SSE** `GET /runs/stream` | global runs firehose, tenant-filtered | `app.py:891` |
| **SSE** `GET /approvals/stream` | global approvals firehose, tenant-filtered | `app.py:879` |
| SSE envelope build | `{event,data,ts,run_id?,trace_id?,tenant?}` | `sse_bus.py:117` |

## 3. BOUNDARY SHAPE audit (producer → consumer)

| Producer → Consumer | Field / event | Issue | Sev | File:line (both sides) |
|---|---|---|---|---|
| `store.audit` SSE fan-out → `useAgentWork` | event-name filter | Backend publishes **all** audit events to the run topic (`step.started/succeeded/failed/skipped`, `approval.*`, `artifact.*`, `agent.transitioned`, `run.*`). Consumer invalidates **only** on `agent.transitioned` \|\| `run.*` → every `step.*`/`approval.*` frame is dropped; per-node liveness relies solely on the 5s poll. | **P2** | prod `store.py:772` → cons `useAgentWork.ts:40` |
| backend run vocab → FE `RunStatus` | `completed` | `completed` is in the FE union + both `STATUS_MAP`s + `TERMINAL_RUN_STATUSES`, but backend **never** emits it (`chk_runs_status` has no `completed`). Dead vocabulary → divergence risk. | P3 | prod `status_checks.py:64` → cons `types/api.ts:17`, `agent-work.ts`, `RunDetail.tsx:31`, `Runs.tsx:53` |
| `get_run_agent_work` → `AgentWorkResponse.initiator` | `initiator` | Backend hardcodes `"initiator": None`; FE type is `RunInitiator \| null` (object `{username,display_name}`), while `GET /runs/{id}` `initiator` is a **string**. Two shapes for one concept; the object form is always null (dead). | P3 | prod `routes_runs_views.py:238` → cons `agent-work.ts` (`RunInitiator`), `types/api.ts` (`Run.initiator?:string`) |
| `run_steps.error` → agent-work node `error` | `error` | Definition-derived node reads `error` **only** from the invocation overlay (`(overlay or {}).get("error")`), never from the `run_steps` fallback. An `ai_generated` node (no invocation row — FK rejects it) that FAILED has `node.error=None`; the per-node failure cause is invisible (run-level `run.error` still shows). | P3 | prod `_runs_helpers.py:555` (vs step-path `:596` which DOES read `rd["error"]`) → cons `RunDetail.tsx:178` (`failedNode.error`) |
| cancel route → DAG nodes | node `status` on cancel | `cancel_run` sets run `cancelled` but never finishes `run_steps`/`agent_invocations`; nodes stay `running`. UI `AgentStatus` has `cancelled` but no node emits it → a cancelled run shows nodes pulsing `running`. | P3 | prod `routes_runs.py:393` (no step update) → cons `agent-work.ts:9` |
| `list_approvals` row → FE `Approval.id` | `id` | FE `Approval` declares `id:string` ("same as approval_id"), backend `_approval_view` never sets `id` (only `approval_id`). Any consumer reading `a.id` gets `undefined`; RunDetail keys on `approval_id` so it's latent. | P3 | prod `store.py:_approval_view` → cons `types/api.ts` `Approval.id` |
| SSE envelope `event` ↔ FE `ev.event` | event name | **OK** — frame `event` = `event_type`, FE reads `ev.event`; snake_case both sides; `data` carries the full envelope (consumers don't parse it for runs). | — | `sse_drain.py:62` ↔ `lib/sse.ts:onmessage` |
| `GET /runs/stream`, `/runs/{id}/events` paths | route names | **OK** — `Runs.tsx`→`/api/runs/stream` (`app.py:891`), `useAgentWork`→`/api/runs/{id}/events` (`app.py:854`); ingress strips `/api`. No mismatch. | — | `app.py:854/891` ↔ `useAgentWork.ts:36`, `Runs.tsx:87` |

## 4. Error handling

- **Good**: Temporal `CancelledError` caught FIRST → not downgraded to `failed` (Hazard-2); store terminal-clobber guard (`store.py:319`); `_describe_failure` walks the Temporal `.cause` chain → typed `run.error` (`workflow.py:_describe_failure`); fail-loud `UnresolvedReferenceError` → non-retryable `ApplicationError` (else workflow-task retries forever); DAGScheduler re-raises control signals so reject/deny terminal labels match across engines (`dag_scheduler.py:_ControlSignal`).
- **Latent bug (dev path)**: in-process `Executor.start/run_sync` issue `c.execute("UPDATE runs SET workspace=? …")` with **`?`** placeholders on a raw psycopg connection (`executor.py:168,182`) — psycopg needs `%s`. Crashes on Postgres; masked by the SQLite `TestStore`. On Postgres it raises before `asyncio.create_task` → run row stuck `running`. Dev-only (prod requires Temporal) but exactly the "SQLite masks a prod bug" anti-pattern.
- **Fire-and-forget**: `asyncio.create_task(self._run(...))` (`executor.py:169`) — task exceptions are swallowed by the loop; `_run` wraps work in try/except → `failed`, so acceptable for the dev path.
- **Silent-ish excepts** (best-effort, justified but low-visibility): SSE fan-out failure logged at **DEBUG** only (`store.py:780`) → a broken bus is nearly invisible; `_convert_timestamps_to_local` `except: pass` (`_runs_helpers.py:60`); many contribution/tenant-lookup `except Exception → warning`.
- **SSE reconnect/drain**: backoff ladder + offline state (`lib/sse.ts`); `useSSE` 3-fail → 10s poll fallback; `useAgentWork` swallows SSE errors (5s poll covers). Replay via `Last-Event-ID` + 128-entry ring buffer (`sse_bus.py`). Gap: **in-process single-process bus only** (ADR-0005) — a process restart drops the buffer and multi-replica deploys break fan-out (documented, not yet addressed).
- **UI edge states**: RunDetail handles failed (categorized CTA banner), stepless (`NOT_RUNNABLE`), cancelled, awaiting_approval; RunNew surfaces 422/409 via `formatApiError`. Solid.

## 5. RunDetail.tsx / RunNew.tsx fragility

- `RunNew.tsx` = **852 LOC** (> 500 health guardrail) — wizard with generic/session-gated × live/upload branches, ~7 `useMemo`/`useCallback`, session-readiness + pending-recording gates. High branch complexity. **Split** (extract session-gate panel, file/mapping steps, payload builder). P2.
- `RunDetail.tsx` = **603 LOC** (> 500 guardrail) — 3 mutations, `isSteplessRun`/`failure`/`mapErrorToCta` memos, large JSX (hero + failure banner + DAG + approvals + report + audit). **Split** (extract FailureBanner, SteplessBanner, header). P2.

## 6. Tenant-scoping (end-to-end)

Solid and fail-closed on every run surface: `start_run` scopes the workflow lookup by `tenant_of(p)` (`routes_runs.py:163`); `list_runs` SQL-scopes by `tenant_id` (`store.py:list_runs`); `GET /runs/{id}` uses `_run_visible_to` (403); `cancel`/`rerun`/`agent-work`/`contributions`/`artifacts`/`source-files`/`audit` use `Depends(require_run_access)`; SSE `/runs/{id}/events` calls `_assert_run_tenant`; global firehoses tenant-filter via `_subscriber_tenant`. `create_run` stamps `runs.tenant_id` from server-authoritative `inputs["chain"]`. Documented soft spot: legacy chain-less runs (`tenant_id` NULL/'') are visible to all (cannot be isolated) — by design.

## 7. Top-5 prioritized risks

1. **[P2] In-process executor `?`-placeholder UPDATE crashes on Postgres** (`executor.py:168,182`) — masked by SQLite TestStore; on the Postgres dev fallback the run hangs in `running`. Replace with `store._exec` / `%s`.
2. **[P2] SSE `step.*`/`approval.*` run-topic frames ignored** by `useAgentWork.ts:40` — node liveness is 5s-poll-only despite the backend emitting granular events (`store.py:772`); wasted bus traffic + the "lights up live via SSE" comment overstates reality.
3. **[P2] `RunNew.tsx` (852) & `RunDetail.tsx` (603) exceed the 500-LOC health guardrail** — the most complex run-flow UIs; split before they accrete more.
4. **[P3] `completed` phantom run status** across FE (`types/api.ts:17`, both `STATUS_MAP`s, `TERMINAL_RUN_STATUSES`) never emitted by backend — dead vocabulary inviting divergence.
5. **[P3] Per-node failure cause dropped on the definition path** (`_runs_helpers.py:555` reads `error` only from the invocation overlay, not the `run_steps` fallback) → failed `ai_generated` nodes show no per-node error; plus cancelled-run nodes stuck `running` and the always-null `agent-work.initiator` (typed as an object).

---
P0: 0 · P1: 0 — highest severity is P2 (in-process `?`-placeholder Postgres crash, SSE step-event drop, two >500-LOC run-flow components).
