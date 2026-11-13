# kb-v2-port S1 · T-6 — retrieval three-way merge (done, not committed)

> Spec `docs/specs/kb-v2-port.html` T-6 (R-4, R-19) · base `4588cb94` · v2 `a51e47ba` · v3 HEAD `ed33d6e` · 2026-10-21.
> Harness component: **Context** (retrieval grounding), with Security (tenant visibility) on the shared ACL fragment.

## Files
| File | Change |
|---|---|
| `knowledge/hybrid.py` | v2 port (visible tenant set, `tenant_id` on hits, support rows, D-2 precedence, R-7 `lexical_expansion`, rerank tail), then the v3 merges described below. 440 → 484 LOC (the docstrings were compressed to fit the 500 budget, and the duplicated filter list now points at `kb_acl_predicates`). |
| `knowledge/kb_acl_predicates.py` | The tenant predicate is now `col.tenant_id = ANY(%(tenants)s::text[])`, and the docstring states the `tenants` bind. |
| `knowledge/tenant_scope.py` | **new**, from v2 (`visible_tenants`, `child_tenants`, `precedence_rank`, `apply_precedence`). It reads `tenants.parent_slug`, which T-2 added. |
| `knowledge/lexical_leg.py`, `retrieve.py`, `ai/kb_scope.py`, `ai/kb_scope_tree.py` (new) | v2 version plus the naming-map codemod. In v3 these were base-identical apart from the codemod. |
| `ai/kb_formulations.py`, `kb_evidence_admit.py`, `kb_topic_closure.py`, `kb_followup_topic.py` | **new**, from v2. Seams are listed below. |
| `ai/kb_query_norm.py` | v2 dictionary-as-data version. `KINDS` is imported from `migrations.kb_shorthand` (the S0 vocabulary owner). The counter is the **already-declared** `ai.metrics.KB_SHORTHAND_SOURCE`, re-bound as `SHORTHAND_SOURCE`; v2 redeclared it. |
| `ai/answer_cache_acl.py` | **Outside my list, but forced by the recipe** ("one fragment, two readers"). It binds `tenants = tenant_scope.visible_tenants(conn, tenant_id)` (v2 parity). Without this edit the shared fragment raises a missing-bind error on every cache hit. |
| Tests | **new**: `test_kb_retrieval_merge.py` (9), `test_kb_hybrid_rerank.py` (7, the v2 `_fuse` insertion-point and budget tests), `test_kb_tenant_scope.py` (17, the retrieval half of v2 `test_kb_frt_parent`). Ported from v2: `test_kb_evidence_admit`, `test_kb_followup_topic`, `test_kb_followup_deictic_frame`, `test_kb_scope_containment`, `test_kb_lexical_support`, `test_knowledge_read_routing`, `test_kb_query_norm` (without the persona class). Edited: `test_kb_acl_predicates` (rule string now `ANY(%(tenants)s…)`), `test_kb_ingest_retrieve` (hit shape adds `tenant_id`; v2 hunk 2 only). |

## Merge decisions (R-4 recipe)
1. **ACL.** v3's single fragment is kept and widened to the visible tenant set. Hybrid (both legs, the probe and `_SCOPE_SQL`) and the cache ACL both resolve that set through `tenant_scope.visible_tenants`.
2. **Leg champions (TD-0330) on the v2 fusion**, in this order: RRF → precedence → `_with_leg_champions` → `_rerank_tail` → cut.
   - A champion that precedence dropped stays dropped (visibility wins). This was a v3 behaviour gap once precedence existed.
   - A displaced hit goes to the head of the remainder, so the reranker still sees it.
   - With rerank `off`, the result is identical to v3's rule.
3. **Rerank** is wired directly to T-8's `rerank.rerank_hits(hits, *, query_text)` through `_rerank_tail`, one named step.
4. **Formulations conflict.**
   - v2 `append_new` keeps the primary pool's order and appends extras.
   - v3 `merge_formulation_hits` re-sorts by best score and carries lexical support from either wording.
   - **Kept v2's order**: the gate's `hits[0]` verdict stays bit-identical, and CI measured the answer recovered in 5 of 14 turns.
   - **Added v3's lexical-support carry** to `append_new`: copy the other wording's `fts_rank`/`fts_score` when the primary has none, leaving score and order unchanged.
   - The v3 function was **not deleted**, because `kb_answer_stages` is T-11's file. → **T-11:** wire `kb_formulations.widen`/`adopt`, delete `merge_formulation_hits`, and change `test_kb_retrieve_both_wordings::test_a_rewritten_follow_up…` to expect order `[1, 2]` (the v2 rule). Its lexical-support case is now pinned by `test_kb_retrieval_merge`.

## Seams to later S2 modules (lazy imports; nothing breaks before they land)
- `kb_topic_closure.pinned_pool`/`close` → `kb_faq_evidence` (T-12). `limit=None` resolves to that module's caps.
- `retrieve._embed_query` → `kb_turn_outcome.InfraFailure` (T-11), on the failure path only.
- `kb_query_norm._db_table` → `kb_shorthand_store` (T-13). Until it exists, the seed dictionary is used and metered `source=fallback` (the R-13 fail-safe).
- `kb_followup_topic.pool_confirms_topic` → `kb_clarify_terms` (T-13, the v2 owner module). **3 tests in `test_kb_followup_topic` stay red until T-13 lands it** (`ModuleNotFoundError`). This is a plan ordering gap: T-6 is S1, but this dependency is S2.

## Gate (run in an isolated HEAD worktree holding only the T-6 files plus T-8's rerank files, because the shared tree has in-flight T-7 ingest work that breaks ingestion)
- `test_kb*.py`, `test_answer_cache*`, `test_knowledge*`, `test_retrieval*` on PG 5434, `-n 0`: **1933 passed, 4 failed**.
  - 3 failures are the T-13 dependency above.
  - 1 is `test_retrieval_eval::test_real_provider_is_not_mock`, which also fails on a clean HEAD worktree (pre-existing).
- No `test_hybrid*` files exist.
- v3 acceptance: `test_kb_fuse_leg_champion`, `test_kb_acl_predicates`, `test_kb_retrieve_both_wordings` and `test_kb_t1_own_wording` are green.
- Red when reverted (checked by mutation):
  - champions ignoring precedence → 1 failure
  - no champion rule → 2
  - no lexical carry → 1
  - cache ACL single-tenant → 1
  - hybrid single-tenant → 7
  - no rerank step → 3
- ruff clean. `lint-guardrails.sh`: 0 BLOCK (hybrid 484 ≤ 500, no baseline edit). `secret-scan.sh` on the touched files: CLEAN.
- **Not run:** the v2 retrieval bench held-out (92 cases). It needs T-10's fixtures and `kb_golden_synth*` (T-18) → S4.

## For others / debt (orchestrator files these)
- **T-12:** port the rest of v2 `test_kb_frt_parent` (served facts, write-path single tenant, the supersede/conflict cases), `test_kb_topic_closure` and `test_kb_scope_ancestor_retrieval`.
- **T-11:** `test_kb_golden90_answer_formulations`, `test_kb_followup_cache`, the `with_topic` class of v2 `test_kb_query_norm`, plus the formulations wiring above.
- **T-13:** `test_kb_synonyms`, `test_kb_expansion_lexical_only`, and the v2 delta of `test_kb_scope_resolver` (kb_clarify labels and escape; I kept v3's version).
- **T-7:** hunk 1 of v2 `test_kb_ingest_retrieve` (the article-level section path from `chunk_pack`).
- **P3:** `hybrid.py` is at 484/500. The next addition should move the fusion-order steps (precedence, champions, rerank) into a sibling `knowledge/hybrid_fuse.py`.
