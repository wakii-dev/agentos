# cowork-sheet-row-enrich O1b — Stage 1, Agent A (reader) — H11 §1–4 (T-21)

## Files changed (only these)
- `services/runtime/page_readers/engine.py` (417 → 474 LOC)
- `services/runtime/page_readers/__init__.py` (275 → 309 LOC)
- `services/runtime/page_readers/frame.py` (120 → 127 LOC)
- `services/tests/test_page_readers.py` (528 → 696 LOC)
- `services/tests/test_page_readers_frame.py` (241 → 303 LOC)

No profile added or changed. `facebook-public-post.json` and `sample-post.json` are untouched.

## Profile keys implemented (validated at load, fail-loud `ValueError` via `_fail`)
- `fields[]` = `{name, label, aliases, kind?}`. `kind` ∈ `("number", "text")`, default `"number"`.
  Any other value (incl. non-str / `None` / `"Text"`) ⇒ ValueError naming `'kind'`.
- Anchor value spec, number field: exactly one of `path`/`paths` + `number` (`exact`|`abbreviated`)
  + optional `rounded_from` (int ≥ 1; bool and float are rejected). `max_chars` is rejected.
- Anchor value spec, text field: exactly one of `path`/`paths` + optional `max_chars` (int 1..2000,
  default 500; bool and str are rejected). `number`, `rounded_from` and any other key are rejected.

## Semantics (engine)
- `FieldRead.value: int | str | None`. Text fields hold a normalised `str`.
- `parse_text(value, max_chars=500)`: `None` ⇒ `missing`. Non-`str` ⇒ `None`, reason `unparsed`,
  with raw = `str(value)`. A `str` is normalised in order: NFC, `re.sub(r"\s+", " ")` (this covers
  newlines, tabs and NBSP), then strip. If the result is empty ⇒ `missing`. If it is longer than
  `max_chars` ⇒ `text[:max_chars-1] + "…"`, so the total length is `max_chars`. Length is counted
  after normalisation. `approx` is always False.
- `apply_rounded_from(read, rounded_from)`: when the value is an int and ≥ `rounded_from` ⇒ same
  value with `approx=True`. Below that, or when the value is `None`, the read is unchanged.
- Path resolution is the same as before (`paths` takes the first non-null). `unverifiable` markers
  apply to text fields too.
- New public names in `engine`: `FIELD_KINDS`, `DEFAULT_FIELD_KIND`, `DEFAULT_MAX_CHARS`,
  `MAX_MAX_CHARS`, `ELLIPSIS`, `field_kind(field_def)`, `parse_text`, `apply_rounded_from`.

## Frame (H4)
- A text field column has dtype `object` and holds a `str` or `None`. `<f>__approx` is False.
  `<f>__reason` works as before: `""` when read, else the field code or page code.
- Number columns are still `Int64`. Status `partial` is set when any field is `None`, text or number.
  Column order is unchanged.

## Docs updated
Updated the module docstrings: engine (Field kinds, Number language with `rounded_from`, Text
language, FieldRead), `__init__` (H11 field kinds and value-spec keys) and frame (column dtypes per kind).

## Tests
- Before: 123 passed (`test_page_readers.py` + `test_page_readers_frame.py`).
- After: **168 passed** (+45). Existing assertions were not edited. FB tests are green.
- Other tests that import page_readers: `test_page_read_plan_run.py`,
  `test_row_enrich_stage4_retry.py`, `test_row_enrich_stage4.py`, `test_page_read_plan.py`
  ⇒ **64 passed**.
- Mutation proof (each rule removed ⇒ red): rounded_from 3 failed · whitespace collapse 4 ·
  NFC 1 · non-str unparsed 8 · truncate/ellipsis 5 · kind check 4 · max_chars range 2 ·
  rounded_from range 1 · frame object dtype 5.
- `ruff check` on the 5 files: All checks passed.

## Note (pre-existing, not from this change)
`test_hostile_page_is_read_in_linear_time[<script ]` (1.5 s wall-clock bound) failed a few times
under machine load (load average ~5). Timing the HEAD (unmodified) engine on the same input gave
1.50–1.60 s, the same as the new engine (1.41–1.66 s). So the test is sensitive to load; it is not
a regression. It passed in the final run.

## Deviation from H11
None.
