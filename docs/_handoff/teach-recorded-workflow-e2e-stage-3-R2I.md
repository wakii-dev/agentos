# teach-recorded-workflow-e2e — Stage 3 · R2-I (golden round 2: integration + measurement)

Owner: KhoiPD@fpt.com · 2026-10-22 · agent `teach_r2i` · branch `feat/v3-teach-recorded-workflow` (uncommitted)

Harness components: **Context** (header lines the person pasted → `grounding.headers` → placement) ·
**Validation** (an all-dropped analysis composes nothing invented) · measurement (golden + lanes on kind).
Independence: `cases.json` not opened. Residual analysis uses `scores.json`, case ids and **structural** dumps
(op kinds, grounded flags, issue codes, rule-type/operator vocabulary, node types — no description text).

## 1. Cross-requests executed (R2-X §7, R2-Y §7)

| Request | Done | Where |
|---|---|---|
| R2-X 1 — stamp `grounding.headers` from pasted header lines | ✅ `written_headers(text)` → `[{file, columns}]`, stamped by `ground_analysis` when any line parses | `services/runtime/ai/_analysis_grounding.py` (`_HEADER_LINE_RE`, `_header_cells`, `written_headers`) |
| R2-Y 1 — `sketched` counts dropped ops | ✅ `sketched = any(ops) or grounding.ops.sketched > 0` → all-dropped ⇒ empty chain, no default transform+detect | `services/runtime/ai/team_compose.py:331-336` |
| R2-Y 2 / R2-X 2 — compose-time `regate_rule_ops` | Already wired by R2-X (verified). **Changed its input**: real sample headers only (uploaded / device samples), not the headers the person wrote. Rows: none exist at compose (`UploadedSample` = header only) → `rows=None` | `services/runtime/ai/_compose_sources.py:266-273` |

Header-line parsing (structural, no case words): one line = optional list marker (`-`,`*`,`•`,`+`,`1.`/`1)`) +
label + `:` + cells. `|` / tab separate cells for any label; `;` / `,` only when the label is a file name
(ends in an extension) — so "Bước 1: tải, lọc, gộp" is not a header. ≥ 2 cells, each ≤ 8 words / 80 chars,
kept verbatim (trimmed, quotes stripped).

Decisions (autonomous):
- **AD-R2I-1** Written headers are NOT passed to `ground_operations(headers=)`: `_Known.column` treats headers as
  definitive, so a partial paste (one file of two) would hold rules on the other file's columns. The text already
  contains the pasted cells, so the analysis-time gate sees them anyway.
- **AD-R2I-2** Compose-time regate uses REAL sample headers only. With written headers in the union, a rule on a
  column the reconcile/aggregate creates (written in the text, not in any pasted header) would be newly held.

## 2. Tests (PG 5434, `-n 0`, worker `teach_r2i`)
- New `services/tests/test_teach_rec_r2i_wiring.py`: **5 passed**. Red-when-reverted
  (`scratchpad/r2i/mut.py`, in place + restored): **4/4 RED** — stamp, file-name condition for `,`/`;`, `sketched`
  from grounding stats, regate on real samples only.
- Regression: 76 files (every test importing `_analysis_grounding|_compose_sources|_device_map|_job_analyzer_output|
  _job_analyzer_schema_parts|analysis_refiner|chat_requirement_change|job_analyzer|_column_ownership|_op_grounding|
  team_compose|team_composer|work_chain|_reground_ops|routes_teams_propose` + `test_teach_rec*.py` +
  `test_guard_surfaces.py` + `test_teach_compose_golden_score.py`): **1141 passed, 0 failed** (121 s).
- `ruff` clean; `secret-scan.sh` on changed paths CLEAN; sizes `_analysis_grounding.py` 306, `team_compose.py` 471,
  `_compose_sources.py` 291 (≤ 500); no env reads.

## 3. Kind measurement
- Lock `/private/tmp/claude-501/kind-lock` (owner `teach …`, trap-released; verified absent after).
- `./scripts/deploy-fast.sh api worker ui-v2` → 3 rollouts OK. Image check (md5 local = api pod = worker pod) for
  `_op_grounding.py`, `_column_ownership.py`, `_analysis_grounding.py`, `_compose_sources.py`, `team_compose.py`,
  `job_analyzer.py`, `_device_map.py`: all equal.
- **Redis quota: no key reset.** Before the run `ratelimit:long_chau:uploads` = 23 (limit 50/day) and
  `ratelimit:long_chau:sessions` = 23 (limit 100/h); 23 + 23 fits both, so nothing was deleted.
- Golden: `teach_compose_run --out scratchpad/r2i/runs/g1 --user admin.platform --concurrency 1 --cleanup`
  (as S3-L/S3-M; tenant `long_chau`), 23/23 ok, then `teach_compose_score` / `teach_compose_report`.

### Scores (`scratchpad/r2i/runs/g1`)
| Run | strict | lenient | map | no_map | clarify | injection |
|---|---|---|---|---|---|---|
| S3-L `run-20261022-0506` | 0.0435 | 0.5726 | 0.00 | 0.00 | 0.25 | 0.00 |
| S3-M `r5` | 0.6957 | 0.9225 | 0.67 | 0.78 | 0.50 | 1.00 |
| **R2 `g1`** | **0.5652** | **0.8907** | 0.33 | 0.56 | **1.00** | 1.00 |

Gate ≥ 0.9: **not met** (score exit 1). Compare files: `scratchpad/r2i/cmp_base.md`, `scratchpad/r2i/cmp_r5.md`.

`--compare r5 g1` — flips ✅: tc02, tc06, tc12, tc15, tc18, tc21 · flips ❌: tc03, tc04, tc05, tc08, tc09, tc11, tc13,
tc16, tc23. Failure causes r5 → g1: device_map 1→0, device_single 1→0, forbidden_role 2→0,
map_items_not_observable 1→0, edges 5→10, node_count 4→8, roles 1→7.
`--compare base g1`: device_map 8→0, device_single 5→0, typed_params 7→0, notify_* 13→0, roles 11→7, node_count
19→8, edges 15→10.

Read: the R2-X structure work (map folding, placement) and the R2-Y clarify gate land (clarify 0.50 → 1.00, every
map/device check green). The regression is one generic defect in the R2-Y gate: it holds CONCRETE rules (group A).

## 4. Residual groups (strict < 0.9 ⇒ STOPPED here, no patch — per task)

| Group | Cases (g1) | Count | Symptom | Root (layer · file:line) |
|---|---|---|---|---|
| **A — non-comparing rule held for a missing "value"** | tc01 (×2), tc03, tc04, tc08, tc11 (+ tc02, tc12 held but pass) | 6 failing | `roles: unmatched clean/sum/derive`, fewer nodes; rule ops `grounded:false` with `value_missing` / `value_not_literal` | **Validation · `_op_grounding.py:133` + `:198-202`.** `_from_mapping` takes `item.operator or item.op` as the operator, and in these items it holds the RULE TYPE word (`aggregate` / `normalize` / `derive` / `dedupe`, equal to the item's `type`; a structural dump shows this). `rule_issues` then demands values for every non-unary operator. Only comparing operators (`OPERATORS`, for `_COMPARING` types) need a value; `aggregate`/`normalize`/`derive`/`dedupe`/`rename`/`sort` don't. *Why not caught*: R2-Y tests and fixtures used `rule.operator` from `OPERATORS` only; no test fed the model's `op = <type>` shape. Fix at the gate: an operator outside `OPERATORS` is not an operator (ignore it), and the value check applies only to comparing operators. Red test: `{"rules":[{"op":"aggregate","group_by":[…],"column":…}]}` must stay grounded. |
| **B — column-vs-column comparison held** | tc09 | 1 | `filter lt` with 2 columns, 0 values ⇒ `value_missing` ⇒ clean node missing | **Validation · `_op_grounding.py:198-202`**: a comparing rule naming two known columns compares them (the value IS the second column); `_Known.value` already accepts a header name as a value but the evidence has no `values`. Fix: comparing rule with ≥ 2 grounded columns and no value ⇒ column comparison, not `value_missing`. |
| **C — derive without a named column / no structured rule** | tc16 (`derive`, 0 columns ⇒ `column_missing`), tc23 (no `rules[]`, ⇒ `rule_missing`) | 2 | derive/sum node missing | **Validation · `_op_grounding.py:191` / `:187`** — R2-Y's own P1 risk ("model omits `rule` on a concrete rule"). A derived column's NEW name is an output, not an input column; `column_missing` should not apply to `derive` when it carries a value/formula. `rule_missing` is the case R2-Y flagged: needs a sample-rows regate or a refine turn on `rule_missing` only (no rows exist at compose today — §1). |
| **D — quoted but unexpected ops** | tc13 (extra `detect` + 1 transform: nodes 6 vs 3..5), tc05 (an `approval` node, nodes 9 vs 8) | 2 | `node_count` / `edges` | **Context · model variance passing the quote gate** (`_op_grounding.ground_operations` / `_analysis_grounding` gate quote check): the quote is found in the text, so the op is kept. r5 had neither node in these cases. Not structural in the composer; needs a measurement of how often (r2/r5/g1 differ). |

Group A alone accounts for 6 of the 10 failures. With A + B fixed (gate tier, one mechanism), the expected ceiling is
19–20/23 (tc12 may flip back: it currently passes because its normalize rules are held — the analysis may then build
a clean node the golden does not expect; measure). This is a **gate-vocabulary bug, not the 2-attempt region**
(placement); it needs one fix in `_op_grounding.rule_issues` / `_from_mapping`, which the next round owns.

## 5. Lanes (`make e2e-local -- --only …`, same lock)
| Lane | Result |
|---|---|
| teach_recorded | first run **49/50** — FAIL `R chạy tới cuối`: `cannot get array length of a non-array` |
| teach_recorded_generic | first run **49/50** — same |
| mcp_onboarding | **50/50 PASS** |
| device_recon | **26/26 PASS** |

teach_recorded failure: §13.3. **Reproduce**: both lanes, check R-8 (new, uncommitted round-2 lane edit
`scripts/e2e/teach_recorded_run.py`) counts a prep step's output with `jsonb_array_length`. **Root**: the lane
(consumer), not the product. A step whose last op is an `aggregate` persists the canonical **frame envelope**
`{columns, records}` (`run_summary._frame_shape` reads inline records / frame envelope / TableRef), so
`ton_kho_tung_kho_prep_0_transform_out` is an object (DB verified: object vs array for `so_kho_prep_0_transform_out`);
the run itself `succeeded`. **Fix (one place)**: `output_rows(run_id, step_id, out)` in `teach_recorded_run.py`
reads all three wire forms; used by both R-8 counts (merge + prep). Verified on the failed run's rows:
so_kho prep = 91, ton_kho prep = 84.

**§5b Rerun** (same image, lane script fixed, lock re-acquired + released): **teach_recorded 55/55 PASS** (351 s), **teach_recorded_generic 55/55 PASS** (421 s) — logs `tmp/e2e-local/20261022-092832-7310/`. First-run logs `tmp/e2e-local/20261022-091024-3421/`, mcp_onboarding/device_recon `tmp/e2e-local/20261022-092420-6265/`.

## 6. Debt (for the ledger)
| Sev | Area | Description | Fix |
|---|---|---|---|
| P1 | ai/teach | Gate holds concrete non-comparing rules (group A) — golden 0.70 → 0.57 | `_op_grounding`: operator only from `OPERATORS`; value check only for comparing operators |
| P1 | ai/teach | Column-vs-column comparison / derive without input column held (groups B, C) | same gate pass |
| P2 | ai/teach | No sample rows reach compose (`UploadedSample` = header only) → `regate_rule_ops(rows=)` can never catch vague values | carry a bounded row sample with the session's samples |
| P2 | ai/teach | Quoted-but-unrequested ops (detect / approval) vary run to run (group D) | measure over ≥ 2 runs before acting |
| P3 | e2e | Lane SQL row counts assumed inline-array outputs (fixed here) | — (Done in this stage) |

## 7. Files changed (this agent)
| File | Change |
|---|---|
| `services/runtime/ai/_analysis_grounding.py` | `written_headers` + stamp `grounding.headers` in `ground_analysis` |
| `services/runtime/ai/team_compose.py` | `sketched` also from `grounding.ops.sketched` |
| `services/runtime/ai/_compose_sources.py` | compose-time regate on real sample headers only |
| `services/tests/test_teach_rec_r2i_wiring.py` | new (5) |
| `scripts/e2e/teach_recorded_run.py` | `output_rows` (all wire forms) for the R-8 counts |

Versions: no new dependency (stdlib `re`) — Context7 not needed.
