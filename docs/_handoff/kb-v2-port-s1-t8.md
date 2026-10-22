# kb-v2-port S1 · T-8: `openai_compat` embedding + rerank adapters + `reembed --check/--target` (done)

> Spec `docs/specs/kb-v2-port.html` T-8 (R-5, R-6, R-28) · v2 source `frt-aix-bo` @ `a51e47ba` · 2026-10-21 · not committed, not deployed.
> Harness components: Context (embedding/retrieval grounding), Validation (dimension and wire checks that fail loud), Observability (metrics).

## Files
| File | Change |
|---|---|
| `services/runtime/knowledge/embedding.py` | +`OpenAICompatEmbeddingProvider` (`backend=openai_compat`), `EmbeddingDimensionError`, `EmbeddingWireError`, `_vectors_by_index`. The factory cache key is now `(backend, model, dim, base_url)`. 223 → 329 LOC |
| `services/runtime/knowledge/rerank.py` | **new**: port of the v2 tier. TEI backend dropped; config read from `config_tunables`; `RERANK_QUERY_FOLD` imported from `metrics_extra`. 404 LOC |
| `services/runtime/knowledge/rerank_adapters.py` | **new**: shared transport `post_model_json` through `tools.http_gateway.fetch`, plus `VllmRerankProvider` with Bearer support (v2 `1da8cd3f`). 266 LOC |
| `services/runtime/knowledge/reembed.py` | v2 vector pairs, the `section_path` breadcrumb through `chunk_pack.chunk_embedding_text`, `kb_faq_variant` as a 4th vector home, a read-only `--check` drift report, `--target`, `--after-id`. 141 → 332 LOC |
| `services/api/config_tunables.py` | **Only** two declarations: `get_embedding_base_url()` (`AGENTOS_EMBEDDING_BASE_URL`, no default) and `get_embedding_api_key()` (`AGENTOS_EMBEDDING_API_KEY`, secret). These are the names `values-local.yaml` already proposed. 408 → 426 LOC |
| tests | `test_kb_embedding_openai_compat.py` (**new**, 21), `test_kb_rerank.py` (**new**, 46), `test_kb_rerank_unaccented.py` (**new**, 17), `test_kb_reembed.py` (2 → 12) |

## Backend contract
- **Embedding `openai_compat`**
  - Calls `POST {AGENTOS_EMBEDDING_BASE_URL}/embeddings` with `{model: AGENTOS_EMBEDDING_MODEL, input: [prefix+text], encoding_format: "float"}`.
  - The base URL carries `/v1`.
  - The e5 `query: `/`passage: ` prefix is added client-side through `instruction_prefix`.
  - Inputs go in batches of 64. Order is restored by `index`, and each vector is L2-normalised.
  - Each vector must have length `AGENTOS_EMBEDDING_DIM`, otherwise `EmbeddingDimensionError` is raised. Any hole or stray index raises `EmbeddingWireError`.
  - Requests use a 30 s timeout, 3 attempts and a 32 MB response cap. These are module constants.
  - With no base URL the backend raises `ValueError`. There is no fallback to `local`.
- **Rerank `vllm`**
  - Calls `POST {AGENTOS_RERANK_BASE_URL}/rerank` with `{query, documents, model?}`. Scores are read back by `index` from `results[].relevance_score` (Context7 `/vllm-project/vllm`, re-checked 2026-10-21).
  - Backends are `off | mock | vllm`; `tei` is now an unknown backend and fails loud.
  - `rerank_hits(hits, *, query_text)` keeps v2's signature. `hybrid._fuse` (T-6) already calls it.
  - Any endpoint, shape or config fault returns the same pool unchanged and increments `agentos_kb_rerank_degraded_total{reason}`.
  - `mock` is v2's deterministic lexical proxy for bench/CI only.
- **Transport** (`post_model_json`)
  - Goes through the canonical gateway with redirects rejected and the configured host pinned (`allowed_hosts` = `trusted_hosts` = that host, so an in-cluster private address is allowed and loopback/metadata stay blocked).
  - Only the connection class is retried (network fault or 502/503), with `store_boot.jittered_delay` backoff from 0.05 s, doubling.
  - Timeouts are never retried.
  - Errors are `ModelEndpointError.reason` ∈ `timeout|connection|status|blocked|body`.
  - The sync→async bridge works inside a running loop.
- **reembed**
  - `--check` is read-only. Per column it reports `column_dim` vs config dim, `missing` (eligible rows still NULL) and `min_cos` (threshold 0.999). It exits 1 on drift.
  - `--target embedding_v2` writes `embedding_v2` / `embedding_v2_folded`. The target columns must already exist as `vector(dim)`; this is validated before any write. Only rows whose target is NULL are rebuilt, so the run resumes and a second run writes 0.
  - An in-place rebuild resumes with `--after-id N` (one table).
  - The report prints `model`, `dim`, `target`, plus `rows` and `last_id` per table.
  - The migration that adds the `embedding_v2` columns is not part of T-8 (spec §Design-3 path B).

## Metrics (all from S0, none redeclared)
- Embedding: `agentos_embedding_seconds` and `agentos_embedding_errors_total{backend="openai_compat"}`, both recorded at the one call site `ingest._embed_batch`.
- Rerank: `agentos_kb_rerank_seconds`, `agentos_kb_rerank_total`, `agentos_kb_rerank_degraded_total{reason}` and `agentos_kb_rerank_query_fold_total{mode}`.

## Gates (run)
- pytest on PG 5434, `-n 0`, T-8 files + `test_kb_embedding_prefix`: **104 passed**.
- Neighbouring suites (`knowledge_layer`, `retrieval_eval`, `intent_*`, `kb_v2_port_config_metrics`, `config_owner_split_4p`): 247 passed, 2 failed, neither from T-8:
  - `test_config_owner_split_4p` is TD-0703, already red on HEAD.
  - `test_retrieval_eval::test_real_provider_is_not_mock` is environment-gated: the venv has sentence-transformers, but conftest forces the `mock` backend. Not re-run on a clean HEAD.
- Red when reverted, checked by mutation: dimension assert, prefix, base-URL guard, breadcrumb, `kb_faq_variant` row, target NULL filter, timeout-not-retried, connection-only retry, Bearer header, nested-loop bridge, unaccented fold.
- ruff clean.
- `scripts/secret-scan.sh` on the touched files: CLEAN.
- `lint-guardrails.sh`: 1 BLOCK, `knowledge/hybrid.py` 551 > 500. That file belongs to **T-6**, not T-8. Every T-8 file is within budget.

## For other agents / orchestrator
1. **T-6:** port v2's `hybrid._fuse` insertion-point tests (cut after rerank, tenant precedence first, budget at the fuse level, unaccented `top_n=1` trace). T-8 tests the tier only at `rerank_hits`.
2. **T-7:** `reembed` imports `knowledge/chunk_pack.py`, which is untracked and must land in the same stage commit.
3. **T-16:** the two new keys belong in the registry (base URL as a row; the API key is a secret and stays out). The `get_rerank_backend` docstring (T-3) still lists `tei`, and the `get_embedding_backend` docstring lists only `local|mock`. Both are docs-only fixes for the owners.
4. **Not ported:** v2's `--rechunk` (it needs `kb_reingest`, T-7) and `--backfill-faq-variants` (it needs `faq_derived`, T-12). The owners should re-attach them to `reembed.main`.
5. **Debt (P3):**
   - The shared transport lives in `rerank_adapters.py` because of the file-ownership rules. Extract it into a `knowledge/_model_http.py` later.
   - The embedding timeout, batch size and attempts are module constants with no admin UI; open question for T-16.
   - The Qwen3 MRL `dimensions` request field is not sent; T-19 should decide whether it is needed.
