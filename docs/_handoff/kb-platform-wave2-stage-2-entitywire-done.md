# kb-platform-wave2 — Stage 2 · S2-entitywire — DONE

> Spec: `docs/specs/kb-entity-layer.html` (B duyệt 2026-10-11, OQ-1 = **B**). Owner KhoiPD@fpt.com.
> Scope: entity **T-6** (thay_thế/sửa_đổi relations at ingest, span bắt buộc) + **T-7** (retrieval entity-aware, giữ ACL/scope). Reads: `kb-platform-wave2.md`, `kb-platform-wave2-stage-1-done.md`, `kb-platform-wave2-stage-1-entity-done.md`. **No commit** (stage rule).

## Files created / changed

| File | What |
|---|---|
| `services/runtime/knowledge/doc_relations.py` **(new, 224 LOC)** | T-6. `extract_doc_references` (deterministic regex: "thay thế {mã}" → `thay_the`, "sửa đổi {mã}" → `sua_doi`; precision-first — a code token is REQUIRED, so "tuyển người thay thế" makes no relation). `create_doc_relations(conn, tenant, document_id)` → ensures `van_ban` entities (subject = doc code/title, object = cited code) + admits a span-verified `kb_relation` via `entity_store.admit_relation`. Idempotent (`relation_exists`), self-reference-safe, clash-safe (`EntityClash` → skipped, never merged). No LLM. Caller commits. |
| `services/runtime/knowledge/entity_store.py` (+183 LOC → 473) | T-6 `relation_exists(...)` idempotency guard. T-7: `entity_layer_present(conn)` (`to_regclass`, never errors), `get_entities(...)`, `resolve_question_entities(...)` (fold word-boundary, `kb_scope.match_explicit_scopes` discipline, bounded), `related_entity_ids(conn, tenant, ids, *, predicates, max_hops)` (undirected 1..N-hop recursive CTE, depth-capped → cycle-safe), `expansion_terms(conn, tenant, question, *, max_hops=2)`. |
| `services/runtime/knowledge/hybrid.py` (393 LOC) | T-7. `ENTITY_EXPANSION_ENABLED=True` (module kill-switch). `_FTS_SQL` gains an **additive-OR** expansion branch + expansion rank addend (does NOT raise the original min-should-match; `_FILTERS` ACL/audience/status/effectivity/scope UNCHANGED, applied to every expanded candidate). `_expansion_qtext(...)` computes terms inside a **SAVEPOINT** so an un-migrated cluster degrades to base FTS. Vector leg + `hybrid_search`/`KnowledgeRetriever.search` **signatures unchanged**. |
| `services/runtime/activities/kb_ingest.py` (334 LOC) | T-6 wiring: `_apply_doc_relations(...)` best-effort after `_apply_dates_and_supersede` (own txn, commits; failure logged + swallowed — the document is already `ready`). Return dict gains `doc_relations` (int = relations admitted). **NOT** called from `supersede.py` (avoids write-conflict with S2-cachewire's evict hook). |
| `services/tests/test_kb_entity_retrieval.py` **(new, 269 LOC)** | 16 PG-lane tests (below). |
| `docs/specs/kb-entity-layer.html` | T-6/T-7 → ✅ (+evidence); §Verification R-7 table; Reviewer Log Pass 2. (Only my rows + R-7 subsection + append-only Pass 2.) |
| `tmp/kb_t7_measure.py` **(new, gitignored)** | Read-only recall@k measurement (reproducible). |

## Boundary contracts (for Stage 3 E2E + Stage 4 review)

- **T-6 producer ↔ consumer**: `kb_ingest_document(...)` result dict gains key `doc_relations: int`. **Additive only** — no existing key changed/removed, so `kb_ingest_workflow` / routes consuming the result are unaffected. Verified: `test_kb_* + test_knowledge*` 1167 passed.
- **T-7 retrieval**: `hybrid_search` and `KnowledgeRetriever.search` signatures **UNCHANGED** — expansion is computed internally and gated. The FTS SQL is **byte-identical** when `exp_qtext=''` (expansion disabled / no entity resolved / layer absent) — proven by the RRF determinism + full kb suite staying green.
- **Relation admission (reused from Stage 1)**: `entity_store.admit_relation(... predicate ∈ {thay_the,sua_doi} ...)` with the citation line as `evidence_span`; refused relations are NOT inserted.
- **New entity_store surface** (importable): `related_entity_ids`, `resolve_question_entities`, `expansion_terms`, `relation_exists`, `get_entities`, `entity_layer_present`, consts `EXPANSION_PREDICATES`, `MAX_EXPANSION_*`.
- **⚠ Cluster state (Stage 3 note)**: the entity migration (`kb_entity`/`kb_relation`) is **NOT yet applied to the running kind DB** (only to test-clone templates). On the live cluster T-7 is a safe **no-op** until `deploy-fast.sh --helm api worker` (or a pod restart) runs the migration on boot; T-6 then populates relations on **new** ingests. A one-off backfill over the existing 129 docs (call `doc_relations.create_doc_relations` per ready doc) is the gated data step to light up T-7 on the corpus — leave to B / Stage 3 like the Stage-1 `fact_normalize --apply` backfill.

## Tests (PG lane, `bash tmp/pgtest.sh`)
- `test_kb_entity_retrieval.py` = **16 passed** (T-6: extract/create/idempotent/self-ref/clash = 7; T-7: walk 2 + expansion_terms 3 + hybrid recall/ACL/scope/kill-switch/base 5 — the recall proof NULLs the gold doc's embedding so only FTS can find it, and it enters top-k ONLY with expansion while ACL/scope still exclude it when mismatched).
- **Exit gate**: `test_kb_*.py + test_knowledge*.py` = **1167 passed, 1 skipped** (235s). FTS SQL change is byte-identical when expansion empty; ingest + supersede + faq-gate + ingest-retrieve unaffected.
- Code-health guardrails: PASS (all my files within size budget; no config scatter; no new bare-except flagged on my files). Secret scan: CLEAN.

## R-7 measurement (real, read-only, kind DB — `tmp/kb_t7_measure.py`)
FTS-leg recall@k of the gold doc on the **53 relational golden turns** (mock embeddings locally ⇒ vector leg meaningless ⇒ **FTS leg only**, as the task anticipated):

| recall@k | base (no expansion) | entity-aware |
|---|---|---|
| @5  | 51/53 = 96.2% | 51/53 = 96.2% |
| @10 | 52/53 = 98.1% | 52/53 = 98.1% |
| @20 | 53/53 = 100%  | 53/53 = 100% |

- **Honest finding**: base FTS is already ~96–100% on the relational slice ⇒ expansion headroom ≤2 turns — consistent with relational share 1.04% and the "keep R-7 small/safe" directive.
- **On the current cluster expansion is a NO-OP** (entity layer not migrated ⇒ 0 entities ⇒ 0/53 turns changed candidate set). Degrades safely to base FTS (`to_regclass` + SAVEPOINT guards). The mechanism's **positive delta** is proven deterministically in `test_kb_entity_retrieval.py::TestHybridSearchExpansion` (gold doc enters top-k only with expansion; still ACL/scope-filtered).

## Context7
No new third-party dependency. PG16 recursive-CTE cycle-safety verified via Context7 (`/websites/postgresql_16`): a `depth` column means `UNION` alone does not stop a cycle — the `WHERE depth < max_hops` cap is the terminator (used in `related_entity_ids`). `tsquery`/`plainto_tsquery` OR-rewrite reused from the existing FTS leg (unchanged pattern).

## Not touched (per FILES whitelist)
Did NOT edit `kb_answer*.py`, `source_store.py`, `faq_publish.py`, `conflict_gate.py`, `supersede.py` (S2-cachewire owns the evict hook there), `config*.py`, `knowledge/metrics.py`, `retrieve.py`, `search_tool.py` (expansion lives inside `hybrid_search`, so no signature change was needed in those two).
