# kb-v2-port S0 · T-3 — names + config + metrics + dependencies (done)

> Spec `docs/specs/kb-v2-port.html` T-3 (R-22, R-23, R-10) · v2 source `frt-aix-bo` @ `a51e47ba` · 2026-10-21 · not committed.
> Harness components: Governance (config), AgentOS/observability (metrics).

## Files changed
| File | Change |
|---|---|
| `services/api/config_tunables.py` | +KB ingest concurrency, FAQ per section, claim prune, OCR (5 accessors + source), rerank (7), eval credential. 184 → 408 LOC. |
| `services/api/config_flags_extra.py` | +`kb_condition_audit_enabled`, `kb_faq_near_dup_threshold`, shared `_unit_float` (evidence-gate τ now uses it, same behaviour). 426 → 459 LOC. |
| `services/runtime/knowledge/metrics.py` | +rerank series and helpers (v2 home). 455 → 492 LOC. |
| `services/runtime/knowledge/metrics_extra.py` | **new**: knowledge/tools-layer series v2 declared inline + infra-error. 136 LOC. |
| `services/runtime/ai/metrics.py` | +12 `ai/kb_*` series. 119 → 185 LOC. |
| `services/requirements.txt` | +`pymupdf>=1.28.2,<2`. |
| `services/tests/test_kb_v2_port_config_metrics.py` | **new**, 18 tests. |
| `docs/specs/kb-v2-port.html` | §Design 10: freshness rows for PyMuPDF and spaCy only. |
| `infra/docker/{api,worker}.Dockerfile` | **No change needed.** PyMuPDF ships as an abi3 manylinux_2_28 wheel (x86_64 and aarch64 both checked), so it needs no apt package. spaCy `en_core_web_sm-3.8.0` is already pinned in both images. |

**Departures from the planned homes (forced by size budgets and contract tests):**
- `config_flags.py` is at its ratchet ceiling (507). `config_integrations.py` failed `test_config_owner_split_4p`, because every public getter there must be re-exported by `config_infra`, which is over budget. Rerank and OCR therefore live in `config_tunables.py`, which v2 also used as its KB-knob home.
- `knowledge/metrics.py` would exceed 500 lines. `ai/metrics.py` cannot host the knowledge-layer series, because `ai/__init__` imports `llm_service` and that would invert the layering. So 18 series went into the new sibling `metrics_extra.py`.

## The 17 keys (env only seeds them; T-16 adds the DB override and admin UI)
| Key | Default / parse | Accessor (`services.api.…`) |
|---|---|---|
| `AGENTOS_RERANK_BACKEND` | `off`; lower-cased; adapter rejects unknown values | `config_tunables.get_rerank_backend` |
| `AGENTOS_RERANK_BASE_URL` | `''`, no localhost default; an HTTP backend with no URL ⇒ adapter fails loud | `…get_rerank_base_url` |
| `AGENTOS_RERANK_MODEL` | `''` (server's own model) | `…get_rerank_model` |
| `AGENTOS_RERANK_API_KEY` | `''`; **secret**, env/vault only | `…get_rerank_api_key` |
| `AGENTOS_RERANK_TOP_K` | 20; junk or ≤0 ⇒ default | `…get_rerank_top_k` |
| `AGENTOS_RERANK_TIMEOUT_S` | 2.0; same parse | `…get_rerank_timeout_s` |
| `AGENTOS_RERANK_MAX_DOC_CHARS` | 1200; same parse | `…get_rerank_max_doc_chars` |
| `AGENTOS_KB_OCR_ENABLED` | ON (kill switch); `_source()` reports env or default | `…kb_ocr_enabled`, `kb_ocr_enabled_source` |
| `AGENTOS_KB_OCR_DPI` | 150; <36 ⇒ default; >400 ⇒ 400 | `…kb_ocr_dpi` |
| `AGENTOS_KB_OCR_MAX_PAGES` | 30; <1 or junk ⇒ default | `…kb_ocr_max_pages` |
| `AGENTOS_KB_OCR_JPEG_QUALITY` | 85; <1 ⇒ default; >100 ⇒ 100 | `…kb_ocr_jpeg_quality` |
| `AGENTOS_KB_INGEST_MAX_CONCURRENCY` | 4; clamped ≥1 | `…get_kb_ingest_max_concurrency` |
| `AGENTOS_KB_FAQ_MAX_PER_SECTION` | 5; clamped ≥1 | `…get_kb_faq_max_per_section` |
| `AGENTOS_KB_CLAIM_PRUNE` | **OFF**; not in the admin UI until L3 sign-off | `…get_kb_claim_prune_enabled` |
| `AGENTOS_KB_CONDITION_AUDIT` | ON (kill switch) | `config_flags_extra.kb_condition_audit_enabled` |
| `AGENTOS_KB_FAQ_NEAR_DUP_TAU` | 0.90; outside (0,1] ⇒ default | `config_flags_extra.kb_faq_near_dup_threshold` |
| `AGENTOS_KB_CHECK_PASSWORD` | `''`; **secret**, no default (the local-only `demo` rule stays in eval auth) | `config_tunables.get_kb_check_password`, `KB_CHECK_PASSWORD_ENV` |

Constants exported: `KB_OCR_{MAX_PAGES,DPI,JPEG_QUALITY}_DEFAULT`, `KB_OCR_DPI_{MIN,MAX}`, `KB_OCR_JPEG_QUALITY_MAX`, `KB_INGEST_MAX_CONCURRENCY_DEFAULT`, `KB_FAQ_MAX_PER_SECTION_DEFAULT`, `KB_FAQ_NEAR_DUP_TAU_DEFAULT`. The v2 `getattr(settings, "kb_*")` fallbacks were dropped, because those Settings fields never existed.

## Metrics: 33 v2-only series, declared once as `agentos_kb_*` (with the 4 v3-only ones, the union R-22 asks for)
- `knowledge/metrics.py`: `RERANK_LATENCY` (`_rerank_seconds`), `RERANK_TOTAL` (`_rerank_total`), `RERANK_DEGRADED` (`_rerank_degraded_total`), `RERANK_DEGRADE_REASONS`, `measure_rerank`, `record_rerank_done`, `record_rerank_degraded`.
- `knowledge/metrics_extra.py`:
  - `INFRA_STAGES`, `INFRA_ERROR_TOTAL` (`_infra_error_total`), `record_infra_error`
  - `OCR_PAGES`, `OCR_STAGE_SECONDS`, `OCR_DOCUMENT_SECONDS`, `OCR_TOKENS`, `OCR_SANITIZED`, `OCR_FAILURES` (`_ocr_*`)
  - `IMAGE_PAGES_UNREAD`, `DOCS_WITH_IMAGE_PAGES_UNREAD` (`_pdf_*image_pages_unread_total`)
  - `TABLE_QUARANTINED`, `TABLE_FINDINGS`
  - `KB_TOOL_CALLS`, `KB_TOOL_PLANNER`
  - `RERANK_QUERY_FOLD`
  - `FAQ_PUBLISHED_UNSERVABLE`, `FAQ_REVISE_TOTAL`
  - `APPROVAL_STAGE_UNACTIONABLE`, `APPROVAL_STAGE_PENDING_BLOCKED`
- `ai/metrics.py`: `KB_ADDRESS_PASS`, `KB_ADDRESS_AMBIGUOUS`, `KB_CATEGORY_CLASSIFY`, `KB_CELL_COORDS`, `KB_CONDITION_AUDIT`, `KB_CONTACT_BASIS`, `KB_DISPLAY_FRAME_STRIP`, `KB_REWRITE_STANDALONE`, `KB_SALVAGE_OUTCOME`, `KB_SHORTHAND_SOURCE`, `KB_TURN_OUTCOME`, `KB_TURN_OUTCOME_LOST`.

The prometheus name, help text, labels and buckets are v2's, except that the prefix changes from `agentops_` to `agentos_`.

## Call-site changes later agents must make (do NOT re-declare any series)
- **T-6/T-8 `knowledge/rerank.py`, `rerank_adapters.py`**
  - `config_flags.get_rerank_*` ⇒ `config_tunables.get_rerank_*`
  - Inline `RERANK_QUERY_FOLD` ⇒ `metrics_extra.RERANK_QUERY_FOLD`
  - `.metrics` rerank helpers keep their v2 import path
  - Fix the docstring host `host-reranker.ho-agentops…`: TEI is dropped, use the card #2 vLLM Service
- **T-7**
  - `pdf_ocr.py`: `config_flags_extra.kb_ocr_*` ⇒ `config_tunables.kb_ocr_*`; inline `OCR_*` ⇒ `metrics_extra`
  - `source_parse.py`: `kb_ocr_enabled` ⇒ `config_tunables`
  - `pdf_pages.py`, `table_verify.py`, `tools/kb_table_tools.py`: series ⇒ `metrics_extra`
  - `worker_activities.py`: `get_kb_ingest_max_concurrency`, path unchanged (`config_tunables`)
- **T-11**
  - `ai/kb_turn_outcome.py`: `kb_metrics.record_infra_error` / `INFRA_STAGES` ⇒ `knowledge.metrics_extra`. The v2 pin test `test_kb_infra_outcome` must compare against `metrics_extra.INFRA_STAGES`.
  - `kb_address`, `kb_cell_coords`, `kb_condition_audit`, `kb_contact`, `kb_display`, `kb_rewrite_standalone`, `kb_verify_salvage`, `kb_query_norm`: inline series ⇒ `ai.metrics.KB_*`. The config import paths for `condition_audit` and `claim_prune` are unchanged.
- **T-12**
  - `faq_revise`, `faq_unservable`, `approval_consistency`: inline series ⇒ `metrics_extra`
  - `kb_category_classify` ⇒ `ai.metrics.KB_CATEGORY_CLASSIFY`
  - `faq_gen` / `faq_derived`: paths unchanged
- **T-18**: the eval auth / `kb_release_check` `PASSWORD_ENV = "KB_CHECK_PASSWORD"` ⇒ `config_tunables.KB_CHECK_PASSWORD_ENV` (`AGENTOS_KB_CHECK_PASSWORD`). Also update `test_sot_guard.py:68`.
- **T-16**: typed registry rows for every non-secret key above. Exclude `RERANK_API_KEY`, `KB_CHECK_PASSWORD` and `KB_CLAIM_PRUNE`.
- **T-4/T-24**: the env keys go into `values-local.yaml` / `env.ci` (rerank backend `vllm` + card #2 URL).

## Dependencies (verified 2026-10-21)
| Package | Pinned | Latest on the index | Notes |
|---|---|---|---|
| pymupdf | `>=1.28.2,<2` (venv has 1.28.2) | 2.0 | Context7 `/pymupdf/pymupdf`: no API removed in 2.0. 2.0 hard-requires onnxruntime, pymupdf-layout, pymupdf4llm, networkx and tabulate (install-verified, then removed from the venv). The render path was smoke-tested on 1.28.2. |
| spacy / en_core_web_sm | already 3.8.16 / 3.8.0 wheel | 3.8.16 | Both images already pinned. |
| presidio-analyzer/anonymizer | `>=2.2` (2.2.364) | 2.2.364 | OK |

## Gates
- `python -c "import services.api.config"` OK.
- pytest on PG **5434**, `-n 0`:
  - every test file importing the changed modules (16 files) + the new file: **459 passed, 1 failed**.
  - The failure is `test_config_owner_split_4p::test_the_owner_keeps_headroom_for_package_4a` (`config_infra.py` 414 > 400). It is **pre-existing**: `config_infra.py` is untouched (`git diff --quiet HEAD`).
  - The new file alone: 18 passed.
- ruff: clean.
- `scripts/lint-guardrails.sh` (whole repo): PASSED WITH WARNINGS (0 BLOCK); size budgets PASS; no env reads outside config.
- Docker build not run (the torch layer makes it slow). No Dockerfile change.

## Debt for the orchestrator's ledger
1. P2: move PyMuPDF to 2.x once the onnxruntime/layout footprint is accepted or upstream makes those deps optional. The v2 OCR tests must run on 2.x first.
2. P2: `test_config_owner_split_4p` size gate is red on HEAD (`config_infra.py` 414 > 400). Pre-existing.
3. P3: `ai/metrics.py` still declares `agentops_llm_decision_total` (legacy prefix, pre-existing; it is not a KB series).
