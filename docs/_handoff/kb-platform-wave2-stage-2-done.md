# kb-platform-wave2 — Stage 2 done (2026-10-11)
Detail: `kb-platform-wave2-stage-2-{cachewire,entitywire}-done.md`.
- Cache wired (`ai/kb_answer_cache.py`, `knowledge/faq_promote.py`): read after T1 miss, before retrieval; hit ⇒ delta+done tier `T2_cache` (no tool_call); singleflight on compose; write only after verifier + output guard; evict on supersede/date-conflict/archive/value-conflict; promote N=5/30d ⇒ kb_faq candidate (published_by cache-promote).
- Entity wired (`knowledge/doc_relations.py`, `entity_store` helpers, `hybrid.py` FTS expansion behind ENTITY_EXPANSION_ENABLED, ACL unchanged); ingest creates thay_the/sua_doi relations. FTS-only measurement on 53 relational turns: recall unchanged (already 96–100%).
- Load test tool `ai/eval/kb_load_test.py` (+report) ready.
- Gate: 1,890 passed / 1 skipped; only the 2 pre-existing guardrail BLOCKs.
- Stage 3 data steps: deploy --helm (entity migration), `fact_normalize --apply`, backfill doc relations over ready docs.
