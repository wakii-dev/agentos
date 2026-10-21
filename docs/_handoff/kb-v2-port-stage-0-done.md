# kb-v2-port — Stage S0 done (2026-10-21)

Per-agent detail: `kb-v2-port-s0-t1.md` … `-s0-t4.md`.

| Task | Result |
|---|---|
| T-1 | Guard `policy_fingerprint` folded into the input + output verdict cache key (hashed key part; `redis_keys.py` untouched → TD-0700). Held-out 170 in / 31 out (v2 parity). `test_kb_guard_sampling.py` 8 tests, 3 red when reverted. |
| T-2 | 11 v2 KB migrations in v3's registry (end of `_apply_all`, v2 order), 7 v2-only tables, v2 columns on 8 shared tables, `tenants.parent_slug` (seeded once). KB policy schema version 6 → 7. Each widened CHECK has one writer (`migrations/_kb_vocab.py`). Migrate twice on a fresh DB + upgrade from HEAD: identical schema. `test_kb_v2_port_schema.py` 19 tests. |
| T-3 | 17 KB keys as `AGENTOS_*` (15 in `config_tunables.py`, 2 in `config_flags_extra.py`); 33 `agentos_kb_*` metrics declared once (`ai/metrics.py`, `knowledge/metrics.py`, new `knowledge/metrics_extra.py`); PyMuPDF `>=1.28.2,<2`. |
| T-4 / T-4b / T-5 | vLLM values: guard 0.45, new `values-reranker.yaml`, `values-embedding-bge-m3.yaml`, `values-embedding-qwen3-0-6b.yaml` (0.08 each, pooling, HF commits pinned); env doc §5/§8 + Sơ đồ 3 rewritten; ADRs 0074–0081 ported + 0082 convergence. |

## Exit gate (orchestrator, by command)
- `pytest` (PG 5434, `-n 0`) over every touched test module + guard/migration/config suites: **691 passed, 1 failed**. The failure, `test_config_owner_split_4p::test_the_owner_keeps_headroom_for_package_4a`, fails identically on a clean `origin/fix/v3-local-llm-h100` worktree, so it is not this branch's (TD-0703).
- `helm template infra/helm/vllm` renders with each of the 4 values files.
- ruff: one finding, `migrations/kb_entity_layer.py:115` F541, pre-existing on the base (TD-0706).

## Contracts for S1
- Vocabulary owners: `migrations.kb_shorthand` (T-13 imports), `migrations.kb_table` `TABLE_STATUSES` / `QUARANTINE_REASONS` (T-7 imports).
- Metric objects: import from `ai/metrics.py`, `knowledge/metrics.py`, `knowledge/metrics_extra.py`; never redeclare.
- Embedding/rerank endpoint keys: see `kb-v2-port-s0-t3.md`; `AGENTOS_EMBEDDING_BASE_URL` is a proposed name, and T-8 declares or confirms it in the config module.
- Autonomous decisions AD-S0-1 (HR roles in `kb.admin` / `kb.faq.edit`, v2 parity) and AD-S0-2 (ADR range 0074–0082; KB ledger rows start at TD-0700) are in spec §Design-12.

## Ledger
TD-0700 … TD-0707 added. TD-0707 records B's decision to defer the H100-vs-FPT Cloud measurement until the port is done.
