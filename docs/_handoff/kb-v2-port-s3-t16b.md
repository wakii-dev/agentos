# kb-v2-port S3 · T-16b: KB runtime readers wired to the settings store (done)

> Spec `docs/specs/kb-v2-port.html` R-23 · 2026-10-21 · not committed, not deployed.
> Harness component: Governance (DB is the SoT for KB tunables; env only seeds).
> Reads: `kb-v2-port-s3-t16.md` (its "Reader wiring still needed" list is now closed).

## What changed
Every reader in T-16's list now resolves through `kb_settings_store.effective(key)`
(DB override → env seed via the existing `config_*` accessor → code default). No second
path: no reader imports its `config_*` env accessor any more, except the two that stay
deploy-time/secret by design (`get_rerank_base_url`, `get_rerank_api_key`).

| File | Swap |
|---|---|
| `services/runtime/activity_slots.py` | `_memory_slot` limit ← `kb.ingest.max_concurrency` (semaphore already rebuilds on a limit change) |
| `services/runtime/knowledge/pdf_ocr.py` | `ocr_pdf_to_markdown` cap / dpi / quality ← `kb.ocr.max_pages` / `.dpi` / `.jpeg_quality` |
| `services/runtime/knowledge/source_parse.py` | `_scanned_pdf_source` kill-switch ← `kb.ocr.enabled` |
| `services/runtime/knowledge/faq_gen.py` | `_coerce_faqs` cap ← `kb.faq.max_per_section` |
| `services/runtime/knowledge/faq_derived.py` | `flag_near_duplicate` τ ← `kb.faq.near_dup_tau` |
| `services/runtime/ai/kb_condition_audit.py` | `enabled()` ← `kb.answer.condition_audit` |
| `services/runtime/knowledge/rerank.py` | `get_rerank_provider` backend / model ← `kb.rerank.backend` / `.model`; **timeout now resolved here and part of the provider cache key** `(backend, base_url, model, timeout_s)` (closes T-16 debt #2); `rerank_hits` budget / passage cap ← `kb.rerank.top_k` / `.max_doc_chars` |
| `services/runtime/knowledge/rerank_adapters.py` | `http_rerank_provider(..., timeout_s=None)`: uses the value the factory keyed on; `None` resolves `kb.rerank.timeout_s` (keeps the direct-call test path) |
| `services/runtime/worker_activities.py` | `all_activities`: `bind_store(_store_singleton)` right after the boot store is built |

Tests:
- **new** `services/tests/test_kb_settings_readers.py` — 10 tests, one per reader + the worker bind. Each stores an override (no env set) and asserts the reader used it.
- `services/tests/test_kb_v2_port_ingest_wiring.py::test_ocr_knobs_come_from_config_tunables` — updated (deliberate wiring change, not loosened): asserts `pdf_ocr`/`source_parse` read `effective("kb.ocr.*")`, every OCR setting seeds from `config_tunables`, and still never `config_flags_extra`.

Contracts: no API/DB/FE shape changed. `http_rerank_provider` gained an optional kwarg (only caller: `rerank.get_rerank_provider` + one test).

## Verification (PG `:5434`, `-n 0`)
- **Red-when-reverted, 11/11:** each swap reverted one at a time to its env accessor (and the worker bind line removed, and `timeout_s` dropped from the cache key) ⇒ its test fails; every file restored byte-identical (asserted in the script).
- Affected suites together, in leak order (`test_kb_ingest_interrupted` first): `test_kb_settings_readers`, `test_kb_v2_port_ingest_wiring`, `test_kb_settings_admin`, `test_kb_rerank`, `test_kb_pdf_ocr`, `test_kb_faq_near_dup`: **160 passed**.
- KB subset (`test_kb_*` minus golden/release_check, `test_etl_v2*`, `test_tenant*`, `test_routes_tenants`, `test_worker_*`; 173 files): **4356 passed, 1 skipped, 0 failed** (498 s). The first run had 10 failures: 9 were my suite (the store bound by another suite leaked into it, now fixed) and 1 was the stale wiring assertion, now updated.
- `bash scripts/lint-guardrails.sh` (whole repo): rc 0, **0 BLOCK**, `Legacy Names (T-20): PASS`. The 3 T-20 BLOCKs T-16 reported (`ai/eval/kb_golden_synth_split.py`, `test_kb_golden_run_password.py`, `test_kb_retrieval_bench.py`) were already gone in this tree when I ran it, so I made no legacy-name edits.
- ruff: clean on every touched file. Sizes within budget (rerank.py 407, pdf_ocr.py 473, worker_activities.py 468, rerank_adapters.py 273).

## Found while testing
- **Process-global bind leaks between tests.** `test_kb_ingest_interrupted` calls `all_activities(store=…)`, which now binds that store for the rest of the pytest process. My suite resets `kbs._bound_store` in its autouse fixture; other suites only read seeds, so nothing else broke. **P3 debt:** a conftest-level reset (not my file).
- When I accidentally ran the whole suite with `-x`, the first failure was `test_browser_tls_inventory_4a.py::...test_the_inventory_reports_zero_unwrapped_production_context_creators`. It is not a KB or T-16b file and I did not investigate or baseline it.

## Not done
- Kind deploy / E2E "change DPI in the UI ⇒ next ingest uses it" (S4). The pytest proof above covers the store→reader seam; the UI→store seam is T-16's.
- Spec §Tasks and the tracker are untouched (orchestrator is the single writer).
