# enterprise-scale-25k — Stage 1 · agent **E1-bp** (T-7 backpressure) — DONE

> Per-agent handoff fragment (8 agents run Stage 1 in parallel → each writes its own
> `-stage-1-<agent>-done.md` to avoid write-conflict; orchestrator aggregates into
> `enterprise-scale-25k-stage-1-done.md`). Owner: KhoiPD@fpt.com.

## Scope delivered (R-13 / T-7)

End-to-end backpressure as a **two-layer bound** (harness Orchestration tier):

| Layer | Where | Bounds | Slot held for | On exhaustion |
|---|---|---|---|---|
| **OUTER** admission (new) | `services/api/admission.py` | concurrent **turns** = `settings.admission_max_inflight` (64) | the WHOLE SSE stream | bounded FIFO wait `admission_queue_wait_s` (8 s) → `TurnRejected` → polite **"Em đang bận"** frame (verdict `abstained`, tier `busy`), **never 503** |
| **INNER** LLM concurrency (TD-0313) | `services/runtime/ai/llm_concurrency.py` | concurrent **LLM calls** = `settings.llm_max_concurrency` (8) | one guard/compose/output call | bounded wait → `LLMUnavailableError` → refusal |

`admission_max_inflight ≥ llm_max_concurrency` by design (64 ≥ 8): a turn makes its ≤3 LLM calls sequentially, so turns past the inner bound simply **wait on the LLM semaphore**, not rejected at the door. The door only rejects when > 64 turns are in-flight at once. Admission waiting is **pure asyncio** (yields the loop) ⇒ `/healthz` never starved (R-13 "event loop không đói").

## Files changed (all within my FILES column; routes_kb_chat NOT touched — E1-quota owns)

- **NEW** `services/api/admission.py` (450 LOC) — the admission controller + typed rejection + busy-frame helper + metrics.
- `services/runtime/ai/llm_concurrency.py` (+ wait histogram, capacity-math doc; no behaviour change) — 184 LOC.
- **NEW** `services/tests/test_admission.py` (13 tests).
- `services/tests/test_llm_concurrency.py` (+2 wait-observability tests, +1 import).

**No new settings needed** (Stage 0 already added `admission_max_inflight`, `admission_queue_wait_s`). **No new library** → Context7 N/A (asyncio / threading / prometheus_client / concurrent.futures all already in use; Python 3.12.13).

## API for Stage-2 wiring (E2-int wires `/kb/chat`)

```python
from services.api import admission
# copy is a property of the SURFACE (spec: "câu chữ là thuộc tính của bề mặt")
from services.runtime.ai import kb_persona
```

Public surface (all re-exported in `admission.__all__`):

| Symbol | Kind | Contract |
|---|---|---|
| `await acquire_admission(surface) -> AdmissionSlot` | async | admit one turn; raises `TurnRejected` if no slot in `wait_s`. Acquire on the event loop. |
| `admit_turn(surface)` | async CM | `async with admit_turn(s) as slot:` — holds for the block; raises `TurnRejected` on entry. |
| `acquire_admission_sync(surface)` / `admit_turn_sync(surface)` | sync | same bound from a worker thread (bridges to the SAME semaphore when the loop runs; standalone fallback with no loop). |
| `AdmissionSlot.release()` | — | idempotent, thread-safe; release when the stream ends. |
| `TurnRejected(Exception)` | — | `.surface`, `.waited_s`. Translate to a busy frame — **never a 503**. |
| `busy_event(reply, *, turn_id="", **extra) -> {"event":"done","data":{...}}` | — | terminal frame: `reply` (surface copy), `verdict="abstained"` (== `kb_answer_frames.VERDICT_ABSTAINED`), `tier="busy"`, `turn_id`. |
| `current_inflight()` / `current_queue_depth()` / `max_inflight()` / `queue_wait_s()` | — | introspection (dashboards / capacity). |

### Recommended wiring (reject BEFORE opening a DB connection; release in the stream `finally`)

```python
@router.post("/kb/chat")
async def kb_chat(body, request, p=Depends(require_permission("kb.read"))):   # quota Depends stays as E1-quota adds it
    tenant_id = tenant_of(p)
    turn_id = f"kbt_{uuid.uuid4().hex[:12]}"

    # T-7/R-13: admit the turn (bounded concurrent turns). Rejected → busy frame on
    # a 200 SSE stream (NOT a 503). Acquired on the loop before any DB/LLM work.
    try:
        slot = await admission.acquire_admission("kb_chat")
    except admission.TurnRejected:
        async def _busy():
            fr = admission.busy_event(kb_persona.GUARD_BUSY_REPLY, turn_id=turn_id)
            yield _sse_frame(fr["event"], {k: fr["data"].get(k) for k in DONE_FIELDS})
        return StreamingResponse(_busy(), media_type="text/event-stream",
                                 headers={"X-Accel-Buffering": "no", "Cache-Control": "no-store"})

    cm = kb_turn_connection(); conn = cm.__enter__()
    try:
        events = await asyncio.to_thread(_prepare_turn, conn, p, tenant_id, body, turn_id)
    except BaseException:
        cm.__exit__(None, None, None); slot.release(); raise

    async def _stream():
        try:
            async for frame in _event_stream(events, request, turn_id=turn_id):
                yield frame
        finally:
            cm.__exit__(None, None, None)
            slot.release()                     # release when the stream ends (success/disconnect/error)
    return StreamingResponse(_stream(), media_type="text/event-stream",
                             headers={"X-Accel-Buffering": "no", "Cache-Control": "no-store"})
```

Notes for Stage 2:
- **Quota (E1-quota, 429) vs admission (busy) are independent & composable.** Quota is a per-tenant/user HTTP rate limit (hard, as a `Depends`); admission is process concurrency backpressure (soft degrade). A rejected turn creates **no** conversation row (nothing was done) — the busy `done` frame is NOT persisted; the FE just renders `reply`.
- Alternative: `async with admission.admit_turn("kb_chat"):` **inside** the stream generator — simpler, but opens the DB conn before rejecting. The handler-level acquire above is preferred.
- Generic for every conversational surface (teams_chat etc.): pass that surface's own busy copy to `busy_event` (e.g. `surface_copy.builder_busy()`), not the KB copy.

## Metrics (for E1-ops T-8 SLO dashboards)

- `agentops_admission_inflight` (gauge) · `agentops_admission_queue_depth` (gauge)
- `agentops_admission_wait_seconds` (histogram) — turn wait distribution
- `agentops_admission_rejected_total{surface}` (counter) — **R-6 "busy" budget**: should be < 1% of turns at target peak, **0** at steady
- `agentops_admission_max_inflight` (gauge) — configured limit
- **NEW** `agentops_llm_concurrency_wait_seconds{feature}` (histogram) — inner LLM-slot wait (TD-0313 observability gap closed)

## Boundary shapes verified (§8.5)

1. `busy_event` → `routes_kb_chat` `done` frame: `verdict="abstained"` **ties to canonical** `kb_answer_frames.VERDICT_ABSTAINED` (asserted in test); keys ⊂ `DONE_FIELDS` (missing → `None` via `data.get`). `tier="busy"` is new (no existing tier reused).
2. `settings.admission_max_inflight` / `admission_queue_wait_s` → confirmed present (`kb_serving_settings.KbServingSettings`), reachable via `settings` (MRO `Settings→DatasetSettings→KbServingSettings`); asserted in test.
3. `agentops_llm_concurrency_wait_seconds` histogram → read back via `REGISTRY.get_sample_value(..._count)` in test.

## Exit gate (commands run)

```
bash tmp/pgtest.sh services/tests/test_admission.py services/tests/test_llm_concurrency.py -n0 -ra
  → 20 passed in 22.24s
bash tmp/pgtest.sh services/tests/test_ai_gateway.py services/tests/test_kb_guard_wiring.py services/tests/test_chat_agent.py -n0
  → 46 passed in 41.87s   (llm_concurrency consumers — no regression)
scripts/lint-guardrails.sh --staged   → ALL CLEAN
.venv/bin/ruff check <4 files>        → All checks passed!
```

Sizes: admission.py 450 / llm_concurrency.py 184 / test_admission.py 346 / test_llm_concurrency.py 269 — all within budget.

## Not done here (by design / out of scope)
- Wiring into `/kb/chat` (Stage 2, E1-quota owns the file).
- E2E through kind + perf (S3/F1 count 0×503, busy<R-6) → Stage 2/4 (E2-perf).
- `agentops-api/values*.yaml` env for the knobs if non-default at scale → E1-ops/deploy (defaults 64/8 s are safe).
