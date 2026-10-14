# kb-platform-wave2 — Stage 2 · S2-cachewire — DONE (2026-10-11)

> Wired the Stage-1 verified-answer cache + singleflight into the KB cascade; T-3
> invalidation; T-7 FAQ promote; R-14 metric. Spec `docs/specs/llm-cache-and-serving.html`
> T-1,T-2,T-3,T-4,T-5,T-7 → ✅ (Reviewer Log Pass 2). No commit.

## Files changed (only S2-cachewire's slice — no overlap with S2-entitywire)
| File | LOC | Change |
|---|---|---|
| `services/runtime/ai/kb_answer_cache.py` | 269 | **NEW** orchestration: `cache_read`, `emit_hit`, `compose_singleflight`, `cache_write`, `note_hit` (promote counter), `ComposeOutcome`, `cache_scope_id`. |
| `services/runtime/knowledge/faq_promote.py` | 104 | **NEW** T-7 `promote_cached_question` (candidate via `faq_gate.verify_spans` + `faq_store`). Split from faq_publish for the 500-LOC budget. |
| `services/runtime/ai/kb_answer_stages.py` | 492 | `compose` split → `_compose_once(...)→ComposeOutcome` (shareable) + thin per-caller emitter; singleflight + cache write; `_output_block_frame`. |
| `services/runtime/ai/kb_answer.py` | 457 | `_turn_body`: cache READ after T1 FAQ miss (section/mock bypass), before retrieval; pass `cache_scope`/`cache_eligible` to compose; re-export `TIER_CACHE`. |
| `services/runtime/ai/kb_answer_frames.py` | 402 | + `TIER_CACHE="T2_cache"`. |
| `services/runtime/knowledge/metrics.py` | — | + `"T2_cache"` in `ANSWER_TIERS`. |
| `services/runtime/knowledge/supersede.py` | 244 | T-3 evict in `apply_date_supersede` (retired docs) + `record_doc_date_conflict` (both docs). |
| `services/runtime/knowledge/source_store.py` | 425 | T-3 evict in `archive_document`. |
| `services/runtime/knowledge/faq_publish.py` | 455 | T-3 evict of document subjects in `record_value_conflict` (promote moved out to faq_promote.py). |
| `services/tests/test_kb_answer_cache_wiring.py` | 460 | **NEW** 9 tests (PG lane, FakeRedis, composer double). |
| `docs/specs/llm-cache-and-serving.html` | — | T-1,T-2,T-3,T-4,T-5,T-7 rows ✅ + Reviewer Log Pass 2. |

## Frame contract (precise — the cache↔frame boundary)
On a **hit**, `kb_answer_cache.emit_hit` yields exactly:
```
{"event":"delta","data":{"text": <reply>}}
{"event":"done","data":{reply, verdict:"answered", tier:"T2_cache", intent,
    scope|null, scope_options[], citations[], contact, turn_id, conversation_id,
    message_id, standalone_question|null, clarify_options[]}}
```
- NO `tool_call` (nothing retrieved) — this is the only frame-vocabulary difference vs a fresh T2 (which emits `tool_call, delta, done`). Both answered paths are `delta + done` for the answer itself.
- `reply`/`citations`/`scope`/`contact`/`intent` are byte-identical to the original T2 answer (stored in `CachedAnswer`); `turn_id`/`message_id`/`conversation_id` are THIS turn's own (per-caller, not the leader's). Verified by `test_repeat_question_served_from_cache`.
- Built through the one `kb_answer_frames.emit_done` door → same assistant-row persistence + `kb_answer_tier_total{tier="T2_cache",verdict="answered"}` metric.
- FE does NOT branch on `tier` (verified: no `.tier` in `services/ui*/`); `verdictLabel("answered")` returns null ⇒ renders identically to a fresh answer. Safe.

## API added (Stage 3/4 may consume)
- `kb_answer_cache`: `cache_scope_id(requested)->int|None`, `cache_read(turn,*,scope_id)->CachedAnswer|None`, `emit_hit(turn,hit,*,scope_id)->Iterator[frame]`, `compose_singleflight(turn,*,scope_id,compute)->ComposeOutcome`, `cache_write(turn,outcome,*,scope_id,resolution)`, `note_hit(turn,hit,*,scope_id)`; `ComposeOutcome(kind,reply,citations,contact,cited_chunk_ids,reason)` with `to_json`/`from_json`; kinds `ANSWERED|NO_ANSWER|VERIFY_FAILED|GUARD_BLOCKED`.
- `faq_promote.promote_cached_question(conn,tenant_id,*,question,document_id,section_path,actor="cache-promote")->int|None`; `PROMOTE_SOURCE="cache-promote"`.

## Decisions (recorded)
- Cache key `scope_id` = pre-retrieval `requested` scope (stable read↔write); stored display `scope` = resolved. Open-question cross-scope safety is enforced by the per-asker ACL re-check, not the key.
- Compose refactored (not a parallel path): `_compose_once` returns a shareable outcome (no per-caller fields); singleflight shares it; each caller emits its own frame. Compose is non-streaming (single held delta+done), so behaviour is byte-preserved — 36 cascade + 12 guard-wiring tests green.
- Provenance `cache-promote` on `kb_faq.published_by` (NOT `origin` — CHECK-constrained to generated/manual); candidate status keeps the human/governance review in the loop (no auto-publish). Promote reuses `faq_gate.verify_spans` (no 2nd publish path), span re-derived the `faq_gen` way, SAVEPOINT-isolated.
- Invalidation hooks are belt-and-suspenders: `answer_cache.get` revalidates `kb_document.version`+`md5(text)`+`status='ready'` on every hit, so a superseded/archived cited doc is `stale` even if a hook is missed.

## Exit gate
`bash tmp/pgtest.sh services/tests/test_kb_*.py services/tests/test_answer_cache*.py services/tests/test_singleflight*.py services/tests/test_guard_*.py -q -p no:cacheprovider` → **1 288 passed** (210s). `ruff` clean on all touched files; all ≤ 500 LOC. Trace: `test_repeat_question_served_from_cache` proves repeat ⇒ `T2_cache`, 0 new composer calls, identical citations/scope.

## Not in this slice (orchestrator)
- Ingress/kind E2E of the cache hit (Stage 3 · D agent).
- Pre-existing whole-repo guardrail BLOCKs in `spec_workflow.py` (1103>1098) + `intake_from_columns.py` (514>500) — NOT in this slice's diff; the pre-commit hook is `--staged` so they do not gate this slice. Flagged for the orchestrator.
- Did NOT edit `hybrid.py`/`search_tool.py`/`kb_ingest.py`/`kb_derive.py` (S2-entitywire owns them) or `faq_gate.py`/`faq_store.py`/`config*.py`.
