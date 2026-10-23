# teach-recorded-workflow-e2e — Stage 3 · R2-Z (lane expectations after D-2 "one cleaning step per stream")

Owner: KhoiPD@fpt.com · 2026-10-22 · agent `teach_r2z` · branch `feat/v3-teach-recorded-workflow` (uncommitted, nothing staged)

Harness: **Validation** (the lane is the measurable outcome). Answers S3-M §7 REQUEST 1, by a change of approach:
the lane no longer hard-codes node counts; it derives them from the analysis double by documented rules.

## 1. Problem
`teach_recorded_generic` 22/24 after S3-M: `sites_config.json` encoded `top_nodes: 9` and warehouse map-stream rule
groups `[["W2","W3"],["W4"]]` (two cleaning nodes). With D-2 the composer fuses the stream's two analysis ops into
ONE step ⇒ 8 top-level nodes; `apply_rules` then raised `prep chain … ≠ rule groups`.

## 2. Change (files)
| File | Change |
|---|---|
| `scripts/e2e/mock_sites/sites_config.json` | new top-level `draft_structure` (`_rule` text + `clean_kinds` [transform, aggregate] + `main_chain_kinds` [reconcile, report]); `expect.top_nodes` REMOVED from both variants (einvoice = tax-shaped, warehouse); warehouse `rules.portal` → `[["W2","W3","W4"]]` |
| `scripts/e2e/teach_recorded_steps.py` | `expected_draft(analysis, structure, rule_groups)` → `{maps, single, streams{map,single: [op kinds in analysis order]}, server, top}`: top = maps + single device steps + server; server = 1 collector per map + 1 cleaning step per stream with clean ops + main-chain ops + notify (if `notify.requested`). Fails loud (ValueError) when a stream's rule-group count ≠ its cleaning-step count |
| `scripts/e2e/teach_recorded_e2e.py` | `load_variant` stores `variant.expect.draft = expected_draft(...)` (fail at load, before kind is touched) |
| `scripts/e2e/teach_recorded_teach.py` | T-1 node check uses the derived numbers (top, maps, single, server); **new check** `clean_steps`: per stream, the steps between its start (map collector / one-shot device step) and the reconcile are exactly ONE step whose `operations[].kind` = the stream's analysis ops **in order**, chained op→op by `input_ref`; `stream_starts` shared with `apply_rules`; `apply_rules` records each cleaning step's rule group + output name in `ctx.prep_rules` |
| `scripts/e2e/teach_recorded_run.py` | **new check** R-8: each cleaning step's run output row count (`run_steps.outputs_json->'<spec output>'`) = golden `summary.json[last rule of its group].rows_out` (warehouse W4 = 84 · L1 = 91; einvoice E5 = 96 · B3 = 101 — equal to `expected/*_prepared.csv`). Existing R-8 merge parts, R-9 summary counts and R-9 projection = `expected/reconcile_result.csv` unchanged |

Checks per variant: 53 → **55** (nothing removed or loosened). Derived values today: both variants top 8 = 1 map + 1 single + 6 server; warehouse map stream `[transform, transform]`, einvoice `[transform]`.

Robust to R2-X/R2-Y: expectations are counts by role (map / device single / server) and stream-before-reconcile
order; the fixture doubles are unstamped (no grounding) so grounding-quote rules do not apply to them. If the
composer's placement changes the number of cleaning steps, the derived check fails loud with got/want — no number to edit.

## 3. Verification (offline; kind not run per task)
- `ruff check scripts/e2e/teach_recorded*.py` clean; `py_compile` OK; sizes: teach 495, run 463, steps 174, e2e 199 (≤ 500).
- Self-check (scratchpad `teach_r2z/selfcheck.py`, `PYTHONPATH=. .venv/bin/python`): composes both analysis doubles with
  `compose_team_from_analysis` and compares to `expected_draft` + the lane's chain walk ⇒ **einvoice OK, warehouse OK**
  (top 8, streams `[[transform]]/[[transform]]` and `[[transform, transform]]/[[transform]]`, input_ref chained).
- Red when reverted: old grouping `[["W2","W3"],["W4"]]` ⇒ `expected_draft` raises "rules.portal has 2 group(s); the map stream composes 1 cleaning step(s)".
- `secret-scan.sh` on the 5 changed paths: BLOCK 0 WARN 0 INFO 0 — CLEAN.

## 4. Decisions
- AD-R2Z-1 Lane draft expectations are derived from the analysis double by `draft_structure` (documented in the lane config), not typed counts.
- AD-R2Z-2 The fused step's ops are graded at compose time (analysis kinds/order); after R-9 rules replace them the step's rows are graded against the golden of the group's last rule.

## 5. Debt / risks
- Not run on kind: the new R-8 prepared-rows check assumes `run_steps.outputs_json` holds the cleaning step's rows
  inline under its spec output name (true for the merge step today; interpreter maps outputs[0] = last op). Orchestrator's lane run confirms.

## 6. Requests
- Orchestrator: rerun `teach_recorded` + `teach_recorded_generic` after R2-X/R2-Y; expect 55/55 each.
