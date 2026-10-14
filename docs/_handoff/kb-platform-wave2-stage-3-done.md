# kb-platform-wave2 — Stage 3 done (2026-10-11)

## Deploy + data
- `deploy-fast --helm api worker` (migration `kb_entity_layer`), `ui-v2`; rollout restart; review P1 fix redeployed (`api`).
- `fact_normalize --apply`: fptshop 241 → 18 mapped / 97 junk / 126 unmapped; long_chau 622 → 36 / 342 / 244.
- Doc relations backfill over 129 ready docs: thay_the 1, sua_doi 8.

## E2E
- Playwright `e2e:kb` 15/15 twice in a row (one earlier run had 1 cold-model timing failure on scenario 2).
- Ingress trace: same question twice ⇒ 2nd `T2_cache`; `agentops_answer_cache_total{result="hit"}` increments.
- Guard bake-off (Stage 1, real gemma4:e4b): held-out 100%/0% both directions.

## Golden KB full (`data/knowledge-base/golden/runs/20261011-wave2-full`, 5,075 turns, concurrency 4)
| | guard v6 (mốc) | wave2 |
|---|---|---|
| fair accuracy | 90.43% | **90.33%** (gate ≥ 89.4%) |
| overall | 90.09% | 90.13% |
| false blocks (answered-expected → G_input) | 0.11% | **0.09%** |
| verify_failed | 55 | 49 |
| leaks · citations · errors | 0 · 100% · 0 | 0 · 100% · 0 |
| p50 / p95 | 1.44 / 21.9 s | 1.47 / **14.5 s** |
| injection · out_of_scope | 100% · 100% | 100% · 100% |
| T2 work served from cache | — | 6.6% (60 turns) |
- 3 "busy" turns (guard fail-closed under load).

## Load test (`data/knowledge-base/load/runs/20261011-wave2`)
- 1→2→4→8 users: p95 10.1 (cold) / 0.41 / 1.0 / 1.7 s, 0 errors, healthz p95 ≤ 0.05 s, 0 concurrency rejections.
- 12 users: DB pool exhaustion (`db_pool` max 5) ⇒ p95 62 s, healthz errors; pod NOT restarted (TD-0313 holds). Ledgered TD-0315.
