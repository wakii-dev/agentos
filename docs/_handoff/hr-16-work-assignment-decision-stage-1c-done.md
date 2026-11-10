# hr-16-work-assignment-decision — Stage 1 agent C (T-3) done

**Status: code done, EKS exit gate NOT run** — `bash scripts/test-eks.sh` stops with
`kube context eks-agentos-dev not found (KUBECONFIG=/Users/llg94th/.kube/agentos-eks-dev.yaml)`
(the kubeconfig file does not exist on this machine).

## Files
- `services/runtime/operations/_sort_rows.py` (new, ~75 LOC) · `services/runtime/operations/transform.py` (+import, +`sort` branch, docstring)
- `services/runtime/specs/schemas/operation_kinds.schema.json` (`sort` in enum + `if/then` block)
- `services/runtime/workforce_seed/packs/library-table.json` (pack 1.15.0 → 1.16.0, skill `table_sort@1.0.0`, no library_key)
- `services/runtime/workforce_seed/packs/trials/library-table.json` (1 contract case, 1 refuse)
- `services/tests/test_transform_sort.py` (new, 17 tests incl. schema + library entry)

## Rule shape
`{type:"sort", by:[{field, order:"asc"|"desc"(default asc)}], group_first_seen?:<column>, nulls?:"last"}`.
Stable (mergesort per key, last key first), nulls last both directions, `group_first_seen` = groups in
first-seen order of the ORIGINAL frame, sorted by `by` inside each group; empty-string group param = unset
(optional usage param binds empty); absent column → `sort columns absent: [...]`; mixed text/number
column → `sort column 'x' mixes ...`; index reset; lineage kept via `select_lineage`.
Skill `table_sort@1.0.0`: params `by` (required), `group_first_seen` (optional), one `transform` op.

## Verification (local, no infra; `--noconftest`)
- ruff clean on the changed py files.
- `test_transform_sort.py` + `test_transform_run_date_select.py`: 37 passed.
- Contract trial of `table_sort` via `case_for`/`case_trial`: passes (gate signature dc424f36…).
- `test_s2a/s2b_library_defs.py`: 39 passed, 1 failed, 2 errors without conftest. The failure is
  `test_s2b_library_defs.py:49` asserting `library-table` == `1.14.0` — already stale at HEAD (1.15.0) and the
  file is outside agent C's list, so not edited; the 2 errors need the PG conftest (not run).
- Not run: the full gate on EKS; `chunked` path unaffected (`sort` is not in `_CHUNKABLE_TRANSFORM_RULES`, so it falls back to materialized).
