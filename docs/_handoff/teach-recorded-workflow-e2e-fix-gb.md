# teach-recorded-workflow-e2e — fix GB (final-measure-3 group R2) · agent `teach_gb`

Owner: KhoiPD@fpt.com · 2026-10-22 · branch `feat/v3-teach-recorded-workflow` @ a7beeea (+ uncommitted work of
parallel agents in other files). Nothing committed. No kind used.
Scratch: `/private/tmp/claude-501/-Users-koi-Documents-workspaces-agentos/3b61444f-5af8-41ce-8387-4e0daf39a31a/scratchpad/gb/`
(`recompose.py`, `compose.py`, `compose_r1sim.py`, `all_before.txt`, `all_after.txt`, `reg_after.txt`).

## 1. §13.3 write-up (first)

**Reproduce.** `recompose.py` runs `compile_rule(kind, op, grounded header)` over EVERY `transform`/`aggregate` op of
the 45 MEAS3 stored analyses (`meas3/runs/{g1,h1}/results.jsonl`). At HEAD: tc08 op2, tc23 op2, ho03 op2 → `None`.

**All failures of the area (23 uncompiled ops, `all_before.txt`), grouped:**

| Group | Ops | Root (layer · file:line @ a7beeea) | Why not caught before |
|---|---|---|---|
| R2a — one group-by split into one item per measure | tc08, tc23 (+ ho03 once typed) | Compiler · `_rule_params.compile_rule` accepted a non-transform result only as the op's single item (`:87`) | F2 tests only wrote one aggregate item with several `columns` |
| R2b — `group_by` at sketch level, items without it | tc23 | Evidence reader · `_rule_evidence.rule_evidence` (`:150`) and a SECOND copy of the item extraction in `_rule_params.rule_items` (`:48`) read items only; sketch-level parts were never read when `rules[]` existed | two readers of the same shape; no test had sketch-level parts |
| R2c — item with no `type` (`function: sum` + `group_by`) on a `transform` op | ho03 | Evidence reader · `_from_mapping` type = `""` (`:108-112`) → `compile_item` finds no compiler (`_rule_compilers.py:272`) | the type default only came from the op kind (`aggregate` op), not from the item's own parts |
| out of R2 — count rows per group (no measure column) | ho13 (`aggregate: [{name, function: count}]`), ho22 (`columns == group_by`, `count`) | no measure ⇒ `_aggregate` has no entry; the executor needs a field per aggregation | not fixed (see §5 debt: needs a row-count aggregation in the executor vocabulary, not a guessed field) |
| R3 (honest asks, unchanged) | tc01 ×2, tc05 ×2, tc11, tc14, tc18, tc19, tc21, ho02, ho04, ho07, ho10, ho15, ho17, ho18, ho21 ×2 | rule incomplete / mashed (two conditions in one item: tc14, ho07) / arithmetic over 3 columns / RUN_DATE / conditional derive | correct refusals — compiling them would guess |

**Fix once, at the reader + compiler tier (no per-case code):**
1. **One reader** — `_rule_evidence.rule_entries(op)` returns `[(raw item, evidence)]`; `rule_evidence` is its evidence
   side and `_rule_params.rule_items` now just returns it (the duplicate extraction + `len()` pairing guard is gone).
   Each listed item that says something ON ITS OWN inherits the sketch-level reshape part groups it lacks
   (`INHERITED_PARTS` = group-by / function / as / normalizers keys; the item's own part wins) — `_inherit`.
   Consequence for the grounding gate: an inherited `group_by` is now counted among the item's columns and grounded
   (before, a sketch-level group-by was invisible to the gate).
2. **Type 1:1** — `_from_mapping`: explicit `type` > operator word > the op kind's own type (`KIND_RULE_TYPE`,
   aggregate op ⇒ aggregate) > `implied_type(ev)`: an item with a group-by, every function in the aggregate executor's
   own table (`operations.aggregate._AGG_FUNCS`) and no comparison operator can only be an `aggregate` (no other rule
   type has a group-by). Derive function / operator / no function / no group-by ⇒ `""` ⇒ asked.
   *Autonomous decision:* the brief said "op's declared kind … otherwise ask"; ho03 is a `transform` op, so the kind
   alone cannot type it. The item's own parts name the type 1:1 (group-by is exclusive to aggregate in
   `RULE_REQUIREMENTS`/compilers), so this is the same 1:1 principle applied to the item, not a guess.
3. **One aggregate op, several measures** — `compile_rule`: when every item compiles to `aggregate`,
   `_one_aggregate` merges them iff all group by the same column SET (fold-equal; first item's order kept); the
   executor shape `{"group_by": [...], "aggregations": [{field, func, as}, ...]}` already takes N measures
   (`operations/aggregate.py:_plan_aggregate`). Different group-bys ⇒ `None` (asked; never a silent merge — returning
   two ops would change the `compile_rule` contract used by `team_compose` / `_compose_sources`, not my files).
   Output names must be distinct and not a group key (asked before the executor would refuse).

**Re-measure (offline, whole stored set).** `all_after.txt` vs `all_before.txt`: exactly 3 ops change, all → one
aggregate op; no other op of the 45 analyses changes (20 others stay uncompiled = the asks above):
```
tc08 op2 → aggregate group_by [Mã cửa hàng, Tên cửa hàng]  sum Doanh thu, sum Số đơn   (executed ✓)
tc23 op2 → aggregate group_by [Biển số xe]  sum Số lít→Tổng số lít, sum Thành tiền→Tổng thành tiền   (executed ✓)
ho03 op2 → aggregate group_by [Kênh]  sum Chi phí, sum Lượt chuyển đổi   (executed ✓)
```
Each compiled op was run by the real executor (`operations.get("aggregate")`) on a 4-row frame built from the grounded
header (`recompose.py`). Offline re-compose (`compose.py`, `compose_team_from_analysis` on the stored analysis):
* **ho03**: skills `fetch, transform, report` → `fetch, transform, transform, report`, the new step's op is the merged
  aggregate; no rule question.
* **tc08 / tc23**: unchanged — still held by **R1** (`question_by: model` ⇒ `_op_grounding` `open_question`, stored op
  already `grounded: false`). Not my file. With the R1 hold lifted in a copy (`compose_r1sim.py --no-model-q`) both
  compose the merged aggregate step (tc08 `fetch, transform, transform, report`; tc23 `… transform, transform, report,
  notify`) ⇒ after R1 lands, R2 no longer blocks them.

## 2. Files changed (exclusive list respected)
| File | Change | LOC |
|---|---|---|
| `services/runtime/ai/_rule_evidence.py` | `INHERITED_PARTS`, `_inherit`, `rule_entries`, `implied_type`; `rule_evidence` = evidence side | 159 → 210 |
| `services/runtime/ai/_rule_params.py` | `rule_items` → `rule_entries`; `_one_aggregate`; aggregate branch in `compile_rule`; dropped `_counts` | 143 → 144 |
| `services/runtime/ai/_rule_compilers.py` | **unchanged** (the per-item `_aggregate` already reads inherited raw parts) | 277 |
| `services/tests/test_teach_rec_gb_rule_shapes.py` | new, 15 tests | 186 |

Contracts: `compile_rule(kind, op, header) -> (executor kind, params) | None` unchanged; aggregate params shape is the
executor's own. `rule_evidence(op)` item shape unchanged (dict keys identical). New public: `rule_entries`,
`implied_type`, `INHERITED_PARTS`.

## 3. Tests (PG 5434, `-n 0`, `PYTEST_XDIST_WORKER=teach_gb`)
* New file: **15 passed**. Red-when-reverted (each piece reverted alone, then restored):
  merge removed → 5 failed · `_inherit` removed → 3 failed · `implied_type` removed → 1 failed · restored → 15 passed.
  R3 pin: two filter items in one op = AND of chained `keep_rows` (already supported; executed on a frame).
* Regression (tests importing `_rule_params|_rule_evidence|_rule_compilers|_op_grounding|_column_ownership|
  _analysis_consensus|team_compose|_compose_sources` + all `test_teach_rec*.py`, 89 files): see §6.
* `ruff check` on the 4 files: clean. `lint-guardrails.sh` whole-repo: 1 BLOCK, not mine
  (`fixtures/teach_compose_golden/heldout.json:3` legacy word "agent").
* Context7: no new library API used (pandas only through the existing executor) — n/a.

## 4. Decisions
* Same group-by = same column SET (order-insensitive, folded); output follows the first item's order.
* Inheritance applies only to items that say something on their own (a blank `{}` item never becomes a rule).
* Sketch-level `as` is inherited too: shared by ≥2 measures it collides and the op is asked (no silent sharing).

## 5. Debt / follow-ups (orchestrator writes the ledger)
| Sev | Area | Description | Fix direction |
|---|---|---|---|
| P2 | ai/teach | ho13 / ho22: "count rows per group" (no measure column) is not compilable — the aggregate executor's `count` needs a field | add a row-count aggregation to the executor vocabulary (e.g. `size` with no field) + compile `function: count` with no measure to it; never pick an arbitrary column |
| P2 | ai/teach | aggregates over different group-bys in one op are asked; they could be two ordered ops if the rule order is taken as the run order | needs `compile_rule` → list of ops (contract change in `team_compose` / `_compose_sources`) — B decision |
| P3 | ai/teach | R3 mashed conditions (tc14, ho07: two conditions in one filter item) remain asked | analyzer schema could require one condition per item (Context), not a compiler guess |

## 6. Regression result
89 files: **1144 passed, 5 failed, 3 errors** (143 s, `scratchpad/gb/reg_after.txt`). The 8 reds all concern
scheduling, clocks and activation: `test_teach_rec_pb_clock` (1), `test_teach_rec_s2l_runstart` (2),
`test_teach_rec_s2l_schedule` (2), plus `test_teach_rec_pi_dispatch` (3 errors). Activation hit an unhandled exception
on `/teach/{id}/activate`.
**Baseline check:** I put my two files back to their HEAD versions (`git show HEAD:…`) and ran those 4 files again.
The same **5 failed + 3 errors** came back. So this branch's rule changes add **no new failure**. The reds come from
the tree as it stands: HEAD plus the parallel agents' uncommitted edits in other files. They are not mine to fix. I
restored my files afterwards and checked them with `git diff --stat`.

## REQUESTS TO OTHER OWNERS
* R1 owner (`_op_grounding.py`): tc08/tc23 compile now; they stay held only by the model `open_question` rule.
