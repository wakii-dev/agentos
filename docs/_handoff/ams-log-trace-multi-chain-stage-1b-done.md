# ams-log-trace-multi-chain — Stage 1b done (T-9: op `plan_time_slices`)

> Spec `docs/specs/ams-log-trace-multi-chain.html` · R-14, R-19, AD-13 · harness component: Orchestration
> (deterministic table op, skill family `transform`). No commit.

## Files changed

| File | Change |
|---|---|
| `services/runtime/operations/plan_time_slices.py` | **new**, 252 LOC — op + `@register("plan_time_slices")` |
| `services/runtime/operations/__init__.py` | import `plan_time_slices` (registration, like `path_template_lookup`) |
| `services/runtime/skill_types/__init__.py` | `SKILL_TYPE_OP_FAMILY["transform"]` += `plan_time_slices` |
| `services/runtime/ai/intake_mapper.py` | `_OP_KIND_TO_SKILL_TYPE["plan_time_slices"] = "transform"` (forward == inverse test requires it) |
| `services/tests/test_op_family.py` | expected transform family += `plan_time_slices` **and `actor_readiness`** (see below) |
| `services/tests/test_plan_time_slices.py` | **new**, 178 LOC, 29 test cases (pytest items) |

Template: `operations/path_template_lookup.py` (+ registration diff of e2acc1e9); param-validation style
from `operations/interval_continuity.py`. Errors: `OperationError(..., kind=KIND)` via `.base`.

**Pre-existing red fixed in scope:** on HEAD `test_op_family_lookup` was already red — `actor_readiness`
was in `SKILL_TYPE_OP_FAMILY` but missing from the test's expected set. Since this task must edit that
assertion anyway, it now lists both. (Checked: ran the test before any edit → 1 failed.)

## Op contract as implemented

Input: ONE `DataFrame` (anything else ⇒ `OperationError`).

| Param | Type / default | Notes |
|---|---|---|
| `interval_seconds` | int > 0, required | bucket covers `[ts, ts+interval)` |
| `target` | int > 0, required | max rows per merged slice |
| `max_slices` | int > 0, required | total over all partitions |
| `ts_column` / `count_column` | str, `"ts"` / `"count"` | |
| `partition_by` / `carry` | list[str], `[]` | disjoint; may not be named like an output column |
| `window_from` / `window_to` | ISO-8601, optional | `from < to`, both aware or both naive |

Algorithm per partition (buckets sorted by ts): count 0 ignored (acts as a gap); contiguous (next ts ==
previous end) buckets merge while running sum ≤ target; a gap closes the slice; a bucket with count >
target is its own slice `dense=true`. Window: buckets wholly outside `[window_from, window_to)` dropped;
first/last edges clamped, expressed in the bucket's own offset.

Output columns, in order: `partition_by…`, `carry…`, `from`, `to` (ISO strings via `datetime.isoformat()`,
input offset kept; `Z` input is emitted as `+00:00`), `expected` (int64), `dense` (bool), `slice_index`
(int64, 0-based per partition). Partitions sorted by value (`None` last), slices by time ⇒ independent of
input order. Empty input ⇒ empty frame with these columns.

Fail loud: total slices > `max_slices` (message gives the needed count, nothing truncated); carry value
varying within a partition; missing column; bad param; ts not ISO-8601/datetime/Timestamp; naive mixed
with aware (rows or window); count not a whole number ≥ 0 (None, NaN, negative, 1.5); two buckets with the
same ts or overlapping in a partition.

**Autonomous decisions (record in spec §Design):** (1) epoch-number ts are rejected (ms vs s ambiguous) —
the probe must pass ISO strings (`key_as_string`) or datetimes; (2) buckets wholly outside the window are
dropped rather than clamped to an empty slice; (3) the carry-constancy check covers zero-count rows too;
(4) family = `transform` (table → table), same as `path_template_lookup`.

## Schema snippet for the orchestrator (`services/runtime/specs/schemas/operation_kinds.schema.json`)

1. `$defs` — add next to `params_path_template_lookup`:

```json
    "params_plan_time_slices": {
      "type": "object",
      "description": "ams-log-trace-multi-chain T-9: các ô thời gian {ts, count} → các lát {from, to, expected, dense} để gọi fan-out; gộp ô liền nhau ≤ target, ô rỗng bỏ, ô đặc tách riêng, vượt max_slices ⇒ lỗi (operations/plan_time_slices.py).",
      "required": ["interval_seconds", "target", "max_slices"],
      "properties": {
        "interval_seconds": { "type": "integer", "minimum": 1 },
        "target": { "type": "integer", "minimum": 1 },
        "max_slices": { "type": "integer", "minimum": 1 },
        "ts_column": { "$ref": "#/$defs/fieldName", "default": "ts" },
        "count_column": { "$ref": "#/$defs/fieldName", "default": "count" },
        "partition_by": { "type": "array", "items": { "$ref": "#/$defs/fieldName" }, "uniqueItems": true, "default": [] },
        "carry": { "type": "array", "items": { "$ref": "#/$defs/fieldName" }, "uniqueItems": true, "default": [] },
        "window_from": { "type": "string" },
        "window_to": { "type": "string" }
      },
      "additionalProperties": false
    },
```

2. `kind` enum — append `"plan_time_slices"` (note: on HEAD the enum also lacks `actor_readiness`; not
   touched here).

3. `allOf` if/then — append:

```json
        { "if": { "properties": { "kind": { "const": "plan_time_slices" } } }, "then": { "properties": { "params": { "$ref": "#/$defs/params_plan_time_slices" } } } }
```

No test in this stage depends on the schema entry.

## Exit gate (ran)

```
$ ../../.venv/bin/python -m pytest --noconftest -q services/tests/test_plan_time_slices.py \
    services/tests/test_op_family.py services/tests/test_path_template_lookup.py
57 passed in 2.82s
$ ruff check <6 touched files>
All checks passed!
```

Mutation check (ran): disabling the `total > max_slices` raise ⇒ both max_slices tests fail; restored.
`test_op_family.py` runs fine without conftest/PG.

## Not checked

- `scripts/lint-guardrails.sh --staged` (nothing staged; it rejects a path argument) — run at commit.
- Chưa kiểm: pytest on EKS (`scripts/test-eks.sh`) — tạm miễn G13 (local-overrides), sẽ chạy ở chốt chặn
  trước commit/MR.
- Schema validation of a spec using the op (schema entry pending, owned by another agent).
