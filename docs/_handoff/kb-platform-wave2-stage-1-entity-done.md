# kb-platform-wave2 — Stage 1 · S1-entity — DONE

> Spec: `docs/specs/kb-entity-layer.html` (B duyệt 2026-10-11, OQ-1 = **B**). Owner KhoiPD@fpt.com.
> Scope: entity T-1, T-2, T-3, T-4 + T-5 **data part** (`kb_scope.parent_id`, no retrieval change — option B).
> Reads: `docs/_handoff/kb-platform-wave2.md`. All PG-lane tests green; code-health + secret scan CLEAN. **No commit** (per stage rule).

## Files created / changed

| File | What |
|---|---|
| `services/runtime/migrations/kb_entity_layer.py` **(new, 298 LOC)** | T-1/T-2/T-5 DDL: `kb_entity_type` (open vocab, FK), `kb_entity` (`name_folded` GENERATED STORED = `fold()`, `UNIQUE(tenant,type,name_folded)`, `aliases_folded`), `kb_attribute_registry`, `kb_relation` (closed 8-predicate CHECK + object-xor CHECK + `evidence_span` NOT NULL), `kb_fact.subject_entity_id`/`attribute_key` (FKs), `kb_scope.parent_id` + 2-level backfill, RLS on `kb_entity`/`kb_relation`, seeds. Idempotent; skips if KB base absent. |
| `services/runtime/migrations/__init__.py` | Import `_apply_kb_entity_layer_postgres`; call in `_apply_all` **right after `_apply_knowledge_layer_postgres`** (FK targets + `kb_unaccent` must exist first). |
| `services/tests/test_migration_registry_split.py` | Added `_apply_kb_entity_layer_postgres` to `_EXPECTED_APPLY_ORDER` snapshot (after `_apply_knowledge_layer_postgres`). |
| `services/runtime/knowledge/attribute_registry.py` **(new, 124)** | Fixture loader, `seed_registry(conn)` (idempotent, shared by migration + backfill), `synonym_map()`, `map_attribute()` (deterministic, folded; **no LLM**). |
| `services/runtime/knowledge/attribute_registry.fixture.json` **(new)** | 36 registry keys + 34 synonyms, curated from the REAL `kb_fact` distribution. Synonyms stored folded; `fold(key)->key` added in code. |
| `services/runtime/knowledge/entity_store.py` **(new, 287)** | `resolve_entity` (folded canonical/alias), `ensure_entity` (reuse / clash⇒`needs_review`+`EntityClash`, **never merge**), `add_aliases`, `flag_needs_review`, `get_entity`, **`admit_relation`** (span gate reusing `faq_gate.verify_spans`). |
| `services/runtime/knowledge/fact_normalize.py` **(new, 335)** | `classify_attribute` (map/junk/unmapped), `normalize_facts(apply=)` backfill, `rescan_conflicts` (T-4 dry-run), CLI `python -m services.runtime.knowledge.fact_normalize --dry-run|--apply [--conflicts] [--tenant T] [--dsn …]`. |
| `services/runtime/knowledge/fact_store.py` | `_FACT_SQL` now selects `subject_entity_id`, `attribute_key`; **new `served_facts()`** = the answer-time reader (only `published` + `attribute_key IS NOT NULL`). `list_facts` (admin) unchanged in behavior. |
| `services/tests/test_kb_entity_{layer,store,normalize}.py` **(new)** | 36 PG-lane tests. |
| `docs/specs/kb-entity-layer.html` | §Tasks T-1…T-5 → ✅ (+ evidence); §Verification R-3/R-4 real-number tables; Reviewer Log Pass 1. (Only my rows + my §Verification tables; did NOT touch S1-label's R-8 block.) |

## Boundary contracts for Stage 2 (S2-entitywire — T-6/T-7)

- **Relation ingest (T-6)** → call `entity_store.admit_relation(conn, tenant, *, subject_entity_id, predicate, evidence_span, section_text, object_entity_id|object_literal, object_unit?, object_type?, source_document_id?, section_id?, status='published')` → `RelationAdmission(admitted, relation_id, reason, detail)`. Reuses the FAQ `verify_span`; **refused relations are NOT inserted** (caller logs). Predicates (closed, 8): `thuoc_ve, ap_dung_cho, thay_the, sua_doi, co_chuc_danh, co_gia_tri, co_hieu_luc_tu, ban_hanh_boi`. For supersede (D-17) use `thay_the`/`sua_doi` with the citation line as `evidence_span`.
- **Entity-aware retrieval (T-7)** →
  - resolve a question entity: `entity_store.resolve_entity(conn, tenant, type=…, name=…)` → `EntityResolution(status in {resolved,none,ambiguous}, entity, candidates)`. **Ambiguous ⇒ do not pick one** (ask-back / flag), consistent with `kb_scope` discipline.
  - serve structured facts: `fact_store.served_facts(conn, tenant, *, scope_ids?, attribute_keys?, subject_entity_id?, limit)` — **the only** fact read path for answers (published + mapped). Do NOT read `kb_fact` directly in the answer cascade.
  - 1–3 hop walk: `kb_relation` indexed on `(tenant_id, subject_entity_id, status)` (`idx_kb_relation_subject`) → recursive CTE (see spec §Design, depth ≤ 3), keep ACL/scope filters.
- **Scope tree**: `kb_scope.parent_id` exists for lookup/display. **Option B — do NOT widen retrieval to ancestors** (B 2026-10-11). `idx_kb_scope_parent` present.
- **Folding authority**: `services.runtime.ai.kb_scope.fold` is the ONE fold; the DB `kb_entity.name_folded` generated column mirrors it byte-for-byte (test-verified incl. đ/caps/whitespace). Reuse `fold` for any new entity matching.

## Backfill (T-3) — NOT yet applied to prod data (dry-run only this stage)
`python -m services.runtime.knowledge.fact_normalize --apply` sets `attribute_key` for mapped facts + `status='rejected'` for junk (history kept). Run it as a gated data step when B approves (it only touches `kb_fact`, idempotent). `--dry-run` default; `--conflicts` adds the T-4 scan (never writes `kb_conflict`).

## Real numbers (dry-run, 863 published facts / 153 open conflicts, 2026-10-11)
- **Normalize**: 54 mapped · 439 junk (sentence 282 / column `cot_*` 82 / very-long 75) · 370 unmapped. Only the 54 are served (fail-safe); long tail grows into the registry by curation, **not** LLM.
- **Conflicts**: 153 open = 113 `fact:` + 40 `faq:`. Of the 113 fact conflicts → **74 fake** (different-subject 34, junk 22, unmapped 18) + **39 real** (same-subject). Fresh detection over currently-`published` mapped facts = 1 live `(document, attribute_key, scope)` contradiction (the gate had already retracted one side of the rest). **74/113 (65%) were false conflicts** of the old `(attribute, scope)` key — validates R-4.

## Tests (PG lane, `bash tmp/pgtest.sh`)
`test_kb_entity_layer.py` + `test_kb_entity_store.py` + `test_kb_entity_normalize.py` = **36 passed**; `test_migration_registry_split.py` = 16 (incl. real-PG fresh-migrate + idempotency + order snapshot with the new step); `test_kb_faq_gate.py` = no regression (served fact SQL change). Combined run: **79 passed**. Code-health guardrails: ALL CLEAN. Secret scan: CLEAN.

## Context7
No new third-party dependency introduced — the layer uses only PG 16.4 native features (recursive CTE, generated column, CHECK, `TEXT[]`, GIN) already Context7-verified in the spec §Design (pgvector 0.8.2 present; Apache AGE deferred per R-8/OQ-5). Nothing to re-verify.

## Autonomous decisions (recorded in spec Reviewer Log Pass 1)
1. Entity `type` = **vocab table + FK** (R-1 "open"); predicate = **CHECK** (B "closed"). 2. Added status `needs_review` (OQ-3 clash). 3. `name_folded` = GENERATED STORED (DB-authoritative, can't be bypassed) + `aliases_folded` written by `entity_store`. 4. Long-tail unmapped attributes left untouched (fail-safe, no LLM force-map) — coverage grows by curated registry edits.

## Not touched (other agents / later stages)
`hybrid.py`, `search_tool.py`, `kb_answer*.py` (Stage 2). T-6/T-7 = S2-entitywire. T-8 + R-5 UI = S1-label. Did not edit `config*.py` (used `config.get_db_url`).
