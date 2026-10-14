# kb-platform-wave2 — Stage 1 done (2026-10-11)

Per-agent detail: `kb-platform-wave2-stage-1-{cache,rewrite,entity}-done.md` (where written).

## Delivered
- **TD-0313** (S1-stab): root cause = no bound on concurrent blocking LLM calls (each KB turn 1–3 calls) → threadpool + GIL contention starve the single event loop → async `/health` misses liveness → SIGKILL. Fix: `ai/llm_concurrency.py` (BoundedSemaphore `llm_max_concurrency`, wait `llm_concurrency_wait_s` → LLMUnavailableError), applied once in `LLMService.complete` + stream wrapper. Metrics `agentops_llm_inflight_calls`, `agentops_llm_concurrency_rejected_total`. Orchestrator: `LLMService.complete(timeout=)` now forwarded to openai_compat (guard uses `guard_timeout_s`).
- **T-14** (S1-guard): block must name a policy category; unattributed ⇒ fail-closed `("block","unknown")`. Bake-off gemma4:e4b: held-out in 100%/0%, out 100%/0%; golden in 97.1%/0%. Prior 68 false-blocked HR questions → 2/68 (context-stripped teencode follow-ups).
- **Cache lib** (S1-cache): `ai/answer_cache.py` (+`_acl`, `_semantic`), `ai/singleflight.py`; API in stage-1-cache handoff. Semantic OFF by default.
- **Rewrite** (S1-rewrite): deterministic standalone gate + `(history-window, question)` cache (`ai/kb_rewrite_cache.py`). Golden: gate skips 0 (golden follow-ups all have markers), cache ~4–6%; context-blind keys proven wrong (767 cross-context serves) ⇒ not shipped. e4b vs 26b: both validator 100%, e4b ~1.6× faster.
- **Entity** (S1-entity): migration `kb_entity_layer.py` (kb_entity, kb_attribute_registry, kb_relation CHECK 8 predicates, kb_fact.subject_entity_id/attribute_key, kb_scope.parent_id), `knowledge/{entity_store,attribute_registry,fact_normalize}.py`, `served_facts` only mapped+published. Dry-run: 863 facts → 54 mapped / 439 junk / 370 unmapped; 153 conflicts → 74 fake + 39 real (+40 faq).
- **Label** (S1-label): relational share 1.04%, multi_hop 0% ⇒ AGE gate = stay on PG. UI `ScopeBanner` "Đang xem phạm vi: X" + "Bỏ chọn phạm vi" → `clear_scope:true`.

## Autonomous decisions (recorded per rules §1)
- Rewrite R-6 target "≥30% fewer calls" not reachable without a context-blind (wrong) key ⇒ keep the safe mechanisms, record the measured saving; regenerate a golden slice with standalone mid-thread questions + e4b A/B left as OQs in spec T-6.
- Guard: remaining 2/68 are context-stripped follow-ups — grounding guard with conversation context is an OQ (beyond T-14).

## Gate
`test_guard_* test_kb_* test_llm* test_answer_cache* test_singleflight* test_migration* test_ai_gateway test_config*` → **1,740 passed**; FE check:fe + vitest 108 passed.
