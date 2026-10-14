# enterprise-scale-25k — Stage 1 · E1-stream (T-14) DONE

> Agent **E1-stream**. Task **T-14** (OQ-9 b): progressive VERIFIED streaming of the T2 composer.
> Status: ✅ code + tests + FE + real-ollama TTFT measurement. No commit (orchestrator owns Stage 3).

## Files changed (only E1-stream's row — no overlap with siblings)
- `services/runtime/ai/kb_answer_progressive.py` **(new, 270 LOC)** — the streaming engine: accumulate → per-sentence verify → per-batch output-guard → emit; returns the terminal `ComposeOutcome`.
- `services/runtime/ai/kb_answer_verify.py` (337→473) — `stable_boundary`, `count_content_sentences`, `_closed_sentence_cut`/`_settle_cut`/`_retreat_before_open_list` (segmentation reuses the ONE verifier; `verify_answer` unchanged).
- `services/runtime/ai/kb_answer_stages.py` (499→378) — removed `_compose_once`; `compose` is now a thin `yield from kb_answer_progressive.stream_compose(...)` + cache_write + emit_done. (dropped dead imports.)
- FE `services/ui-v2/src/`: `lib/kbTypes.ts` (`KbProgress`), `lib/kbLabels.ts` (`progressLabel`, neutral VI chrome), `components/kb/useKbChat.ts` (handle `progress`, clear on done), `components/kb/ChatBubble.tsx` (status line), `pages/KbChat.tsx` (pass `progress`).
- Tests: **new** `services/tests/test_kb_progressive.py` (7) + unit tests in `test_kb_answer_verify.py` (5) + FE `pages/KbChat.test.tsx` (3). **Adapted** (single-delta → progressive contract): `test_kb_answer_cascade.py`, `test_kb_guard_wiring.py`, `test_kb_routes.py`, and the moved-boundary pointer in `test_guard_surfaces.py` (`kb_chat` output guard now in `kb_answer_progressive`).

## NEW SSE frame contract (answered T2 turn)
```
event: tool_call   {name:"knowledge.search", summary_vi:"Tìm trong kho văn bản"}   # = "searching"
event: progress    {stage:"found", count:<N hits>}
event: progress    {stage:"composing"}
event: progress    {stage:"checking"}            # once, before the first verified batch
event: delta       {text:<persona opener>}       # opener = its own first delta (once batch 1 passes)
event: delta       {text:<verified+guarded batch display, markers stripped>}   # 1..k batches
event: delta       {text:"\n\n"+<persona closer>}  # if closer non-empty
event: done        {reply, verdict:"answered", tier:"T2", citations[], ...}  # DONE_FIELDS unchanged
```
- Every `delta` carries ONLY text that passed the deterministic verifier AND `guard.check_output` (R-5). Markers never leak.
- Failure mid-stream (verify fail / guard block): emission STOPS, `done` is the existing refusal (`verify_failed` / "lỡ lan man") whose `reply` replaces the shown preview (FE already swaps text when `verdict != answered`). Already-shown sentences were verified+guarded, so nothing unverified is ever shown.
- `NO_ANSWER` token / leftover sentinel → no delta ever, `done` refusal — as before.
- Cache HIT path (`T2_cache`, `emit_hit`) UNCHANGED: single `delta` + `done`.
- Batch size = `settings.stream_guard_batch_sentences` (default 3).
- Progress frames pass through the existing route unchanged (`_sse_frame(name,data)`), filtered only for `done`. FE ignores unknown events, now labelled.

## Boundary note for orchestrator (both sides updated)
Output guard for `kb_chat` MOVED `kb_answer_stages` → `kb_answer_progressive`. `test_guard_surfaces.OUTPUT_GUARD_MODULES["kb_chat"]` updated to match (contract test green).

## TD for the ledger (do NOT let me edit shared TECHDEBT.md mid-DAG — orchestrator please add, next id after TD-0317)
`P2 · ai · T-14` — Live per-sentence streaming can't flow through `compose_singleflight` (singleflight's `compute` returns a value, not a generator), so `compose` no longer wraps the T2 compute in it. Cross-TIME dedup (verified-answer cache) is unchanged — the dominant win; only concurrent-identical-miss dedup within one compose window is lost (rare race → a few extra LLM calls, correctness intact). `compose_singleflight`/`singleflight` stay intact + unit-tested. Fix: a generator-aware singleflight (needs `singleflight.py`, owned by E1-redis). Status: Open.

## Exit gate — commands run (all green)
- `bash tmp/pgtest.sh services/tests/test_kb_*.py services/tests/test_guard_*.py -q -p no:cacheprovider` → **1324 passed** (after the `test_guard_surfaces` boundary pointer fix).
- cache/singleflight: `test_answer_cache*` + `test_singleflight` → 24 passed.
- FE (Node 20): `npm run check:fe` OK; `npx vitest run` → **17 files, 111 passed** (incl. 3 new progress tests).
- Secret scan (`scripts/secret-scan.sh` on the diff) → **CLEAN** (BLOCK=0 WARN=0). Code-health guardrails on staged diff → PASS (my files; the 5 WARN are `db_pool.py`, E1-data).
- LOC budgets: stages 378, verify 473, progressive 270 (all ≤ 500).

## TTFT measured (real ollama, `gemma4:26b-a4b`, `tmp/ttft_measure.py`)
4-sentence answer: first VERIFIED sentence releasable **11.96s (verified=True)** vs OLD buffered single-delta **12.86s** ⇒ first text shown **~0.9s earlier** (scales with answer length). Progress frames emit instantly (no model) so "first status < 1s" is met regardless of the laptop model's ~11.5s first-token (prod = vLLM/H100).

## Context7
No new library/framework introduced (pure Python stdlib `re` + existing `LLMService`/`guard`/`verifier`). Nothing to verify.
