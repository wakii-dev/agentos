# teach-compose-v2 — Stage 0 · T-2 (agent t2) — executor: `run_date` + `select`

> Spec: `docs/specs/teach-compose-v2.html` R-2, D-3/D-4 (rows `run_date`, `select_columns`), §Tasks T-2.
> Worktree `tmp/wt-golden`, branch `feat/v3-teach-compose-golden`. No commit.

## Location (§13.1)
Harness: **Tool** (executor vocabulary) + **Context** (run clock grounding). Files written — only these:

| File | Change |
|---|---|
| `services/runtime/specs/expr_engine.py` | NEW `RUN_DATE = "run_date"`; NEW `ExprEngine.with_names(names)` → copy whose run-scoped names bind ABOVE the per-call context; `_build` merges `{JSON literals} < context < run names`; module docstring determinism note updated (compacted to stay under the size ratchet). |
| `services/runtime/operations/transform.py` | NEW rule `select`; `run_date` binding (`_bind_run_date`) at the top of `execute` (covers the chunked path too, which reuses `_apply_rule` with the same ctx); ambiguity guard in `_apply_rule`. |
| `services/tests/test_transform_run_date_select.py` | NEW, 18 tests. |

Template read: `_apply_rule` existing branches (rename/dedupe fail-closed shape), `_predicate.row_mask`, `run_param_check.clock_of`/`param_clock`, `run_skill_spec_exec` (`extra["run_inputs"]`), `_chunked_ops.chunked_transform`.

## Contracts / shapes
- **`run_date`** — bare name in a transform `keep_rows`/`drop_rows` `predicate` or `derive` `value`.
  - Source: `ctx.extra["run_inputs"]["_param_clock"]` = `{"at": ISO-8601 with offset, "tz": IANA}` (stamped by `workflow.create_scheduled_run`, `run_param_check.run_start_clock`, `_run_start_service`; threaded by `run_skill_spec_exec` as `extra["run_inputs"]`). Parsed only through the canonical `run_param_check.clock_of`.
  - Value: local calendar date of `at` in `tz`, as **naive midnight `datetime`** (same convention as `datetime_util.coerce_scalar`, so all `dt_*` helpers and `>=`/`<=` against parsed date columns work).
  - Bound only when some rule names it (AST `Name` check) ⇒ rules without `run_date` need no clock (no behaviour change for existing specs).
  - Fail-loud (`OperationError`, kind `transform`): no clock (`"run_date needs the run's frozen clock (_param_clock)…"`), malformed clock (`"run_date: malformed _param_clock…"`), frame has a column literally named `run_date` while the rule uses the bare name (`"…ambiguous…use col['run_date']"`).
- **`select`** rule: `{"type": "select", "columns": [<name> | {"field": <src>, "as": <new>}, …]}` — keeps only those columns, in that order, optionally renamed. Errors (named): empty/missing list; bad entry; `select columns absent: [..]; available: [..]`; `select produces duplicate column name(s) [..]`. Lineage via `derive_lineage` (rows unchanged).
- Rule IR mapping for T-6: `{"run_date": true}` → expression token `run_date`; `date_add(x, n)` → `dt_add_days(x, n)`; `select_columns` → `select` rule above.

## Tests (real numbers, PG private template `agentos_v2_t2_tmpl`, port 5434, `-n 0`)
- New file: **18 passed**. Red-when-reverted: with `transform.py` reverted to HEAD → **15 failed / 3 passed** (the 3 that pass exercise behaviour not tied to the change: no-clock rule, engine-level binding).
- Related suites (expr_engine*, op_normalize, conditions_vectorised_parity, er2_operation_provenance, intake_vietnamese_source_grounding, teach_rec_*, *chunk*, derive*, *predicate*, *expression*, interpreter* + new): **1597 passed, 1 failed** — `test_er2_operation_provenance.py::test_concat_join_and_reconcile_union_all_contributing_sources` fails identically with both my files reverted to HEAD ⇒ **pre-existing**, not this branch (concat lineage, IndexError).
- `ruff check` clean on the 3 files. Sizes: `expr_engine.py` 1009 (ratchet ceiling 1010), `transform.py` 388 (≤500), test 158 (≤800). No env reads.
- Private template + worker DB dropped after the run.

## Autonomous decisions
- **AD-1** Absent clock ⇒ fail-loud, never wall-clock/default zone (spec silent; `clock_of`'s `(None, DEFAULT_TZ)` "now" fallback is for device replays and would make `run_date` non-deterministic — violates R-2 "test run_date cố định ngày chạy cho ra cùng kết quả").
- **AD-2** `run_date` is a run-scoped name bound above the row (column can't shadow it) + explicit ambiguity error when a `run_date` column exists — fail-loud over silent precedence.
- **AD-3** `run_date` type = naive midnight datetime of the local date (date semantics, matches `coerce_scalar`; aware datetimes would raise against naive columns).
- **AD-4** Clock binding lazy (only when referenced) so trials / old specs without a clock are unaffected.
- **AD-5** `select` entry shape reuses the existing `field`/`as` vocabulary (as in `normalize`).

## Debt (orchestrator → ledger)
- P2 test: `test_er2_operation_provenance.py::test_concat_join_and_reconcile_union_all_contributing_sources` red on HEAD (pre-existing; concat lineage `sources` empty).
- P3 perf: `select` is row-wise + schema-stable but not in `_chunked_ops._CHUNKABLE_TRANSFORM_RULES` (a spec with `select` falls back to materialized). Not my file.

## Requests (cross-file, not done)
- **R-a (T-6 / trial path):** a dry-run/trial (`specs/trial.py`) has no `run_inputs._param_clock` ⇒ any compiled rule using `run_date` fails loud in trial. The trial door needs to stamp a clock (`run_param_check.param_clock(now in schedule zone)`) into `extra["run_inputs"]` — owner of trial/compile path should decide.
- **R-b (T-6):** transform `derive` binds the row as bare names only — **no `col[...]` alias** (unlike `_predicate.row_mask` and the `derive_column` op). A Rule IR `derive` over a non-identifier header ("Tổng giờ công") cannot be expressed in transform `derive`; either compile derive to the `derive_column` op (has `col`, but does NOT get `run_date` binding) or extend transform derive with the `col` alias. Left unchanged here (behaviour change beyond T-2 scope).
- **R-c:** E2E check that `extra["run_inputs"]` carries `_param_clock` on the Temporal path (`workflow.py` sets `_inputs` = run inputs at :1633; verified by reading, not by a run).

## Context7
No new library API used (stdlib `zoneinfo`/`ast`/`dataclasses`/`copy`; pandas `.loc` column selection, existing usage). Not queried — `unverified` not applicable.
