# digital-worker-factory — Stage 1 slice S1-empty (one empty-cell rule for every reader)

Follows `digital-worker-factory-stage-1b-gen.md` §2. Not committed. No kind.

## Problem
S1b made `==`/`!=` with an empty value mean "the cell is empty" in both executor engines. Two readers still used the old meaning, so the same condition meant two things (a silent-wrong risk):
- **`ai/_intake_filter_rules._compose_filter_predicate`** (the guided `{column, predicate}` string path):
  - `"!="` / `"khác"` composed to `col != 0`.
  - `"== ''"` composed to `col == ''`, which matches only `""`, never None, NaN or `"  "`.
  - `"== null"` matched only null, never blank text.
- **`ai/filter_complement_check._canon_condition`**: `(c,'==','')` canonicalised to `""` and `(c,'!=',None)` to `"null"`, so a true negated pair was missed.
- **A third case, the same kind of gap, found while reading:** the quoted empty literal `''` split the two engines. The per-row engine compared it to `''`. The vectorised engine compared it to the 2-character text `''`, so it matched nothing.

## Fix: one predicate, no copies
In `services/runtime/operations/_conditions.py` (stdlib only):
- **New `is_empty_cell_test(op, raw)`**: returns `op in EMPTINESS_OPS and is_empty_value(raw)`. It is exported, and the module docstring names every reader.
- **`is_empty_value`** now also accepts a quoted empty literal (`''`, `""`, `' '`) through `_QUOTED_EMPTY_RE`.

The four readers all ask that predicate:

| Reader | Change |
|---|---|
| `_conditions.compose_one` | uses the helper |
| `_conditions_vectorised._one_mask` | uses the helper; the import becomes `MULTI_COND_OPS, is_empty_cell_test` |
| `_intake_filter_rules._compose_filter_predicate` | A comparator with an empty value, or a bare `''`/`null`, goes to `compose_one({column, op, value})`, the same composer. Output: `cell_text(col).strip() == ''`, or its `not (…)`, using `col_ref` so non-identifier headers work. |
| `filter_complement_check._canon_condition` | An empty-cell test canonicalises to the sentinel `_EMPTY_CELL` (`"\x00empty-cell"`). The sentinel is distinct from every literal, so the text `'None'` never pairs with an empty-cell test. `_canon_value` is unchanged (its tests pin it). The leaf module now imports the stdlib-only `operations._conditions`, which keeps the import graph acyclic. |

Unchanged, and documented in the docstrings:
- A column-only `{column}` or `{column, predicate: ""}` keeps the đối-soát default `col != 0`. There is no comparator, so this is not a condition.
- An ordering comparator with no value still defaults to `0`.

Grep found no producer of a bare comparator-only predicate (backend, packs, ui-v2).

## Files changed
- `services/runtime/operations/_conditions.py` (191 LOC)
- `services/runtime/operations/_conditions_vectorised.py` (2 lines)
- `services/runtime/ai/_intake_filter_rules.py` (296)
- `services/runtime/ai/filter_complement_check.py` (478)
- new: `services/tests/test_s1_empty_rule.py` (39 tests)

## Tests (PG :5434, mutex, `-n 0`)
- New file: `39 passed in 3.88s`.
- Regression over 63 files (every `*condition*`, `*filter*`, `test_intake_*.py`, `test_activate_flow`, `test_contract_dead_end`, `test_dwf_gate_activate`, `test_routes_teams_activate`, `test_transform_*`, `test_dwf_s1b_conditions`, `test_dwf_pack_lint`, `test_dwf_handoff`, the new file): **`1 failed, 1056 passed, 13 skipped`**.
- The one failure is the pre-existing red below.
- ruff: clean. `secret-scan.sh` on the 5 files: `BLOCK=0 WARN=0 INFO=0 CLEAN`.

## Red-on-revert (reverted, run, restored → 39 passed)
| Revert | Result |
|---|---|
| intake: both empty-cell branches off | 14 failed |
| complement: sentinel off | 6 failed |
| quoted-empty literal not empty | 11 failed |

## Pre-existing red, not fixed by this slice
`test_filter_complement_check.py::TestActivateBlocks::test_activate_succeeds_on_correct_complement` still fails with `AttributeError: '_FakeConn' object has no attribute 'cursor'`. The error comes from `activate_flow.py`, where `set_published(conn.cursor(), …)` runs after the contract gate has passed.
- The test's `_FakeConn`/`_RecordingStore` double has no `cursor()`. That is a gap in the test double against the current activation code, not a condition-semantics problem.
- My change cannot fix it, and changing that test is outside this slice.
- **Suggested fix:** add `cursor()` to the double, routed to `_RecordingStore._exec`, owned by whoever owns that test.

## Open questions / new debt
- **P3:** `_canon_value` still treats the text `"none"`/`"nan"` as null, while the executor treats them as literal text. The detector stays conservative: the only effect is a possible false pairing of two `'none'`/`'nan'` literals. Left as is because its tests pin it.
- **P3:** the guided string path uses the raw `column` (not `col_ref`) for non-empty comparisons. That breaks headers with spaces. Pre-existing, outside this slice.
