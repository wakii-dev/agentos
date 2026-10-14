# kb-platform-wave2 — Stage 2 · S2-cachewire — PLAN (§13.1, before coding)

> Agent S2-cachewire. Deliver: T-1 wire, T-3 invalidation, T-5 singleflight, T-7 promote, R-14 metric.
> Reads: stage-1-done, stage-1-cache-done (PUBLIC API + WIRING CONTRACT), spec `llm-cache-and-serving.html`.

## Location (harness: Orchestration + Validation + Governance components)
Files to create/edit (ONLY these — conflict-checked vs S2-entitywire which owns
`kb_ingest.py`/`kb_derive.py`/`search_tool.py`/`hybrid.py`/`entity_*.py`):

| File | Change |
|---|---|
| `services/runtime/ai/kb_answer_frames.py` | + `TIER_CACHE="T2_cache"` const |
| `services/runtime/knowledge/metrics.py` | + `"T2_cache"` in `ANSWER_TIERS` |
| `services/runtime/ai/kb_answer_cache.py` | **NEW** — orchestration (read/emit_hit/singleflight/write/promote-counter); `kb_answer_stages.py` is 472/500 LOC so the wiring lives here |
| `services/runtime/ai/kb_answer_stages.py` | refactor `compose` → `_compose_once(...)→ComposeOutcome` + thin emitter; singleflight + cache write (via kb_answer_cache) |
| `services/runtime/ai/kb_answer.py` | `_turn_body`: cache READ after T1 miss (section_id None, not mock), before retrieve |
| `services/runtime/knowledge/supersede.py` | T-3 evict in `apply_date_supersede` (superseded docs) + `record_doc_date_conflict` (both docs) |
| `services/runtime/knowledge/source_store.py` | T-3 evict in `archive_document` |
| `services/runtime/knowledge/faq_publish.py` | T-7 `promote_cached_question` (candidate via gate.verify_spans) + T-3 evict document-subjects in `record_value_conflict` |
| `services/tests/test_kb_answer_cache_wiring.py` | **NEW** PG lane + FakeRedis + composer double |

## Canonical paths reused (no second path)
- Cache lib: `answer_cache.{get,put,evict_documents,lookup_key,normalize_question,CachedAnswer}` (S1-cache). Redis seam = `answer_cache._redis()` (ONE seam, patched in tests).
- Singleflight lib: `singleflight.singleflight(key, fn, wait_s, serialize, deserialize, redis)` (S1-cache).
- Done-frame + persistence + tier metric: `kb_answer_frames.emit_done` (ONE site; cache-hit reconstructs a `ScopeResolution` from `hit.scope`).
- Promote: `faq_gate.verify_spans` + `faq_store.{insert_faq,write_applicability,find_existing}` + `faq_gen.{first_sentence,section_body}` — same verification + writers as the ingest publish path (NOT `publish_derived`, which publishes + reconciles a whole doc).

## Boundary contracts (read both sides)
- cache ↔ done frame: `CachedAnswer.scope` == `resolution.scope.as_option()` ({id,label}); `.citations` == done `citations[]` (`citation_from_hit` shape). Replay reconstructs `ScopeRow(id,label,...)` → `as_option()` round-trips.
- key `scope_id` = `requested.scope.id or None` (pre-retrieval, same at read+write); stored display `scope` = resolved.
- ComposeOutcome ↔ singleflight: JSON round-trip (`to_json`/`from_json`); NO per-caller fields (turn_id/message_id) — those are added by each caller's `emit_done`.
- schema: `kb_faq.origin ∈ {generated,manual}` ⇒ provenance 'cache-promote' in `published_by`; `status='candidate'` valid; `kb_gate_log.decision` has no 'candidate' value ⇒ promote does NOT log_gate (candidate row + published_by is the record).

## Invariants honored
- Section-pinned (`section_id`) + clarify/needs_scope/refusal + mock ⇒ NO cache read/write.
- Write ONLY after Verifier + `check_output` pass AND verdict==answered (`verified_and_guarded=True`).
- Read re-does per-asker ACL (R-2) + source-version revalidation (R-3) inside `answer_cache.get`.
- Promote is best-effort, SAVEPOINT-isolated (never poisons the turn transaction), fail-safe.
- Correctness backstop: even without an evict hook, `get` revalidates doc status → a superseded/archived cited doc is `stale` on next read.
