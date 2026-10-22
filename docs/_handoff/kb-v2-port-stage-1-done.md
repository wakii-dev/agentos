# kb-v2-port — Stage S1 done (2026-10-21)

Per-agent detail: `kb-v2-port-s1-t6.md` … `-s1-t10.md`.

| Task | Status | Result |
|---|---|---|
| T-6 retrieval merge | 🟡 | Shared ACL predicate covers own + parent tenants (`answer_cache_acl.py` one-line match). Order: RRF → tenant precedence → v3 leg champions → `rerank_hits` (T-8) → cut. v2 pool order + v3 lexical-support carry. **T-11 must delete `merge_formulation_hits`** and update the one v3 test that then expects `[1,2]`. |
| T-7 ingest/OCR/tables | 🟡 | v2 ingest, OCR (human review before evidence), table layer, 4 table tools in `builtin_tools`, derive workflow, OCR route. Excel via new `csv_io.open_workbook` (zip-bomb guard). **Already ported ahead of S2:** `supersede`, `supersede_cascade`, `doc_lifecycle_journal`, `faq_lifecycle` sync/restore. T-12 and T-14 build on these and must not re-port them. |
| T-8 embed + rerank | ✅ | `openai_compat` embedding through `tools/http_gateway` (dimension mismatch fails loud, no silent fallback to `local`). vLLM rerank adapters, Bearer key, degraded order counted in `agentos_kb_rerank_degraded_total`. `reembed --check` (read-only) and `--target` (new columns, resumable). New keys `AGENTOS_EMBEDDING_BASE_URL` and `_API_KEY`. |
| T-9 ETL | ✅ | Fail-loud mapping; 7 tables + columns; unanswered queue, gate log, guard data, 90 days of chat; MinIO objects to the tenant-prefixed key with SHA-256 check; tenant gate; `--retire-missing`; `scripts/etl/verify_kb_migration.py`; `docs/runbook/etl-v2-to-v3.md`. Never run on a live DB. |
| T-10 fixtures | ✅ | v2 retrieval bench, feedback regression, tool calc, PII held-out, synth document. Sanitiser has 18 tests (a "HĐLĐ" over-redaction was found and fixed). The 3,074-conversation golden is sanitised **outside git** in `tmp/kb-golden-sanitised/` until A signs off the sample (OQ-4). Repo visibility reads `private`. |

## Exit gate (orchestrator, by command)
`pytest services/tests -k "kb or knowledge or etl or guard or rerank or embed or ingest or ocr or table or migrat or config"` on PG 5434 with `-n 0`: **3941 passed, 27 failed, 7 skipped**.
- 2 are pre-existing: `test_config_owner_split_4p` (TD-0703) and `test_retrieval_eval::test_real_provider_is_not_mock`, which is environment-gated.
- **25 wait on S2 modules.** The list is below; S2's exit gate is that all of them turn green:
  - `test_kb_chunk_article` ×5, `test_kb_doc_quality` ×8, `test_kb_reingest_no_scope`: T-12 `faq_rebind`.
  - `test_kb_followup_topic` ×3: T-13 `kb_clarify_terms`.
  - `test_kb_ocr_wiring` ×5, `test_kb_ocr_faq_trigger`, `test_kb_ingest_interrupted`, `test_kb_gate_log_document`: T-14 document/OCR routes and lifecycle.

## Ownership notes for S2
- `services/runtime/knowledge/source_store.py` had no owner and is assigned to **T-14**.
- `services/tests/test_kb_ingest_retrieve.py` was edited by both T-6 and T-7 (one assertion each); keep both.

## Decisions / ledger
AD-S1-1: T-20 runs the ETL into a fresh v3 local KB (no id remapping). TD-0708 records that `hybrid.py` was kept under budget by trimming docstrings, to be split in T-22.
