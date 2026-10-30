# kb-learning-loop — stage 1 · trace (T-1) done

> Spec: `docs/specs/kb-learning-loop.html` (T-1, unblocks R-1) · Owner: KhoiPD@fpt.com · 2026-10-29
> Harness component: 6 Observability (+ 7 Orchestration: the cascade order, unchanged).

## What changed

The KB cascade now carries ONE structured `TurnTrace` per turn. Every stage runs inside
`trace.stage(NAME)` (visit order + wall time); every exit calls `trace.stop(stage, reason)`
BEFORE its frame door; `kb_turn_trace.tracing` copies the terminal `done` tier/verdict onto it.
No behaviour change: same frames, same order, same DB writes, same seams.

| File | Change |
|---|---|
| `services/runtime/ai/kb_turn_trace.py` | NEW — `TurnTrace` dataclass, recorders, `to_dict()` (redaction-safe), `trace_of`, `tracing`, `note_faq_candidates`, `STAGE_*` names. JSON shape in the module docstring. |
| `services/runtime/ai/kb_answer_evidence.py` | NEW — the post-retrieval stages (admission → section pick → scope resolution → evidence gate → branch → conflict → table plan → compose), moved verbatim out of `kb_answer._turn_body`, plus `stop_refuse`. Owns `REASON_NO_HITS`, `REASON_WEAK_EVIDENCE`, `REASON_OPEN_CONFLICT`, `REASON_SECTION_NO_EVIDENCE` (re-exported by `kb_answer`). |
| `services/runtime/ai/kb_answer.py` | `_turn_body` traced (guard → closing smalltalk → rewrite → scope → intent → FAQ → cache → retrieval), hands off to `kb_answer_evidence.evidence_stages`; `run_kb_turn` wraps the cascade in `trace_mod.tracing` (between `recording` and `shielding`). Seams kept: `kb_answer.conflict_gate`, `kb_answer.min_rrf_score` (passed to the evidence stages at call time), `_turn_body`, `_guard_input`, `_guard_context`, `check_input`. 500 → 433 lines. |
| `services/runtime/ai/kb_answer_stages.py` | `t1_faq` notes FAQ hit/score/near-exact/served/pinned ids + retrieval scope ids; `compose` notes the compose outcome, `compose_stream` wall time and the stop. 490 lines. |
| `services/runtime/ai/kb_answer_progressive.py` | unchanged (the compose outcome is read in `stages.compose`). |
| `services/tests/test_kb_turn_trace.py` | NEW — 18 tests (8 pure, 10 cascade on PG). |

## Contract for stage 2 (T-2, `kb_unanswered.diagnosis`)

- Read the trace with `from services.runtime.ai import kb_turn_trace; kb_turn_trace.trace_of(turn)`
  (attribute name `turn.trace`, `TRACE_ATTR`). It always exists (attached on first use).
- **Every `kb_unanswered` row is written inside `kb_answer_frames.refuse`, and the cascade sets
  `trace.stop` (+ `trace.redaction`) before calling it.** So the writer can persist
  `trace_of(turn).to_dict()` inside `refuse` (or `store.log_unanswered` given the turn). Pinned by
  `test_no_hits_trace_is_complete_at_the_backlog_write`, `test_verify_failed_…`, `test_open_conflict_…`
  (they snapshot the trace AT the `log_unanswered` call).
- At write time `stop.tier`/`stop.verdict` are still `null` (they come from the `done` frame,
  which is built after the row). Persist the row's own `stopped_at_tier` / `reason` columns
  alongside — `refuse` already passes them.
- Nuance: when the ask-back budget turns a `needs_scope`/`needs_clarify` into the
  `ask_back_limit` refusal (inside `kb_answer_frames`), `stop` still names the stage that wanted
  to ask (e.g. `scope_resolution`/`needs_scope`); the row's `reason` column says `ask_back_limit`.
- `to_dict()` JSON shape: see the `kb_turn_trace` module docstring (`"v": 1`). No JSON-Schema file
  was added: the repo keeps no schema files next to runtime code (`contracts/` is for API
  contracts); T-2 should derive the column's JSON Schema from that docstring when it adds the
  migration.
- Redaction safety: every string leaf must match `^[A-Za-z0-9_:.\-/]{0,64}$` or it becomes
  `"<dropped>"`; the question appears only as `chars`/`words`/`sha12`.

### Stop stages (`stop.stage`) and their reasons

| stage | reason |
|---|---|
| `guard_input` | `guard_blocked` |
| `closing_smalltalk` | `smalltalk` |
| `rewrite` | `rewrite_invalid` / `rewrite_unsure` |
| `scope` | `needs_scope` (named > 1 scope) |
| `intent` | `smalltalk`, `action_not_supported`, `router_out_of_scope` |
| `faq` | `faq_verbatim`, `needs_scope` |
| `cache` | `cache_hit` |
| `admission` | admission reason (`no_lexical_support`, off-topic follow-up, …) |
| `section_pick` | `section_no_evidence` |
| `scope_resolution` | `needs_scope`, `no_retrieval_hits` |
| `evidence_gate` | `needs_clarify` (topics), `evidence_below_threshold` |
| `branch` | `needs_clarify` |
| `conflict` | `open_conflict` |
| `compose` | `answered`, `composer_no_answer`, `guard_blocked`, verifier reason |
| `kill_switch` / `infra` | (from the `done` tier: `paused` / busy) |

## Gaps (not in T-1's files)

- `faq.nearest` (top-3 FAQ ids + similarity) is `null`: those rows are read inside
  `kb_answer_router.find_faq`. Wiring = one call `kb_turn_trace.note_faq_candidates(turn, rows)`
  there (needs the turn or a callback passed down) — for whoever owns `kb_answer_router.py` in
  stage 2.
- `backends.rerank` = `applied` / `not_applied` (off **or** degraded) / `skipped`. Telling off
  from degraded per turn belongs to R-6 (rerank agent).

## Test file touched outside the new one

- `services/tests/test_kb_contact_routing.py::test_no_refusal_call_site_hands_a_hit_pool_to_the_contact_lookup`
  is a static pin that counts `resolve_contact` calls per FILE; the three calls (evidence gate,
  open conflict, clarify) moved with the stages, so the entry `kb_answer.py: 3` became
  `kb_answer_evidence.py: 3`. The assertion itself is unchanged.

## Exit gate evidence (2026-10-29, PG :5434)

`pytest services/tests/test_kb_*.py test_faq_clean.py test_guard_surfaces.py -n 4` on the shared
worktree (other stage-1 agents' edits present): **7 failed, 6208 passed, 5 skipped**. None in a
trace-owned file:

| Failing test | Cause |
|---|---|
| `test_kb_openapi_route_coverage` ×2 (`every_registered…`, `a_removed…`) | red on clean `origin/ci` d27b281e (detached worktree, since removed); now also lists `/kb/quality/health` (rerank agent) |
| `test_guard_surfaces::test_input_only_surfaces_make_no_model_call[intent]` | red on clean `origin/ci` (`intent/slot_model.py`) |
| `test_kb_retire_status::test_every_reader…` | green on clean ci; names `knowledge/fact_conflict_reconcile.py` (reconcile) + `knowledge/tenant_vocabulary.py` (redact) |
| `test_kb_settings_readers::test_rerank_budget…` | green on clean ci; `_Recorder` has no `model_id` — `rerank_adapters.py` (rerank) |
| `test_kb_conflict_reconcile::test_plan_writes_nothing…` | the reconcile agent's new test |
| `test_kb_contact_routing::test_no_refusal_call_site…` | mine (stage move) — fixed as above; rerun green |

Rerun after the fix: `test_kb_contact_routing.py test_kb_turn_trace.py test_kb_synonyms.py
test_kb_v2_port_schema.py` → **96 passed**. `test_kb_turn_trace.py` = 18 passed.
ruff clean on all trace files. Budgets: `kb_answer.py` 433, `kb_answer_evidence.py` 210,
`kb_answer_stages.py` 490, `kb_answer_progressive.py` 397 (unchanged), `kb_turn_trace.py` 372,
`test_kb_turn_trace.py` 297.
