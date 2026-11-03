# ams-inc-08-1-aegis-draft4 — stage 1 (b): `join_text` (T-14, AD-17)

## Files changed
- `services/runtime/specs/expr_engine.py` — `_join_text` + `SAFE_FUNCTIONS["join_text"]` + `_CALL_SHAPES` (`_C(1, 2, allowed_keywords=("sep",))`) + `SAFE_FUNCTION_DOCS` entry (group text, null policy propagate).
- `services/tests/test_safe_expression_vocabulary.py` — 3 tests appended.

## Contract `join_text(items, sep=", ") -> str | None`
- `items is None` → `None`; items must be list/tuple else `ExprSyntaxError`; `sep` must be str.
- element None / NaN / "" skipped; scalars (str/int/float/bool/date/time) rendered via `_cell_text` (`12.0` → `"12"`).
- nested list/tuple flattened ONE level; deeper nesting or dict/other → `ExprSyntaxError`.
- output > `simpleeval.MAX_STRING_LENGTH` (50 000, existing) → `ExprLimitError` (no truncation).
- `.get` attribute is blocked by the validator; use `map_value('createdDate', m, [])` (= `m.get(k, d)`), or `m['k'] if 'k' in m else None`.

## Verification
- `.venv/bin/python -m ruff check <2 files>` → All checks passed!
- pytest blocked by conftest (`AGENTOPS_TEST_PG_URL` required; no DB started). Ran the module's
  test functions directly with the venv python: passed=24 failed=0 (2 fixture-using tests not run).
- Real `derive_column.execute(..., OpContext(expr=ExprEngine()))`, row `methods=[{VNPay, createdDate:[…]}, {Tiền mặt}]`:
  - `join_text([m['name'] for m in methods], ' + ')` → `'VNPay + Tiền mặt'`
  - `join_text([d for m in methods for d in (m.get('createdDate') or [])])` → ERROR: validation "Attribute .get không dùng được…"
  - `join_text([d for m in methods for d in map_value('createdDate', m, [])])` → `'2026-11-01T10:00:00'`
  - `join_text([map_value('createdDate', m) for m in methods])` → `'2026-11-01T10:00:00'`
