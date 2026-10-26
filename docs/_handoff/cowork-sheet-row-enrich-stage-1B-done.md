# cowork-sheet-row-enrich — Stage 1, agent B done (H3 + H4)

> Spec `docs/specs/cowork-sheet-row-enrich.html` · handoff `cowork-sheet-row-enrich.md` (H3, H4).
> Harness component: **Validation** (numbers bound to the page's own target id, strict number
> grammar, unverifiable ⇒ null + reason) + **Context** (a captured page becomes a table that the
> `fetch` op and every op after it reads). No commit/push/stash.

## Files
| File | State |
|---|---|
| `services/runtime/page_readers/__init__.py` | new — profile loader + fail-loud validation, `list_profiles`, `load_profile`, `match_profile`, re-exports |
| `services/runtime/page_readers/engine.py` | new — `read_page`, `PageRead`, `FieldRead`, `PageReadError`, path + number grammar (no site name) |
| `services/runtime/page_readers/frame.py` | new — H4 1-row frame (`page_read_frame`), `page_reader_profile`, `page_frame_from_bytes`, `MAX_PAGE_BYTES` |
| `services/runtime/page_readers/profiles/facebook-public-post.json` | new — first profile (post share reads `share_count.count` BEFORE `share_count_reduced`) |
| `services/runtime/page_readers/profiles/sample-post.json` | new — generic synthetic profile (host `posts.example.test`) |
| `services/runtime/specs/artifact_data.py` | `load_download_frame(..., page_reader=None, map_row=None)`; `resolve_artifact_bytes(..., max_bytes=None)` bounded read (484 LOC, budget 500) |
| `services/tests/test_page_readers.py` | new — 60 tests |
| `services/tests/test_page_readers_frame.py` | new — 16 tests |
| `services/tests/fixtures/page_readers/*.html` | new — 6 SYNTHETIC pages (no real dumps) |

Ported from `feat/v3-row-fetch-writeback-ci` (read only, re-written): path language, number grammar,
target-id rule (URL patterns + last all-digit segment of `og:url`). Changes vs reference: `paths[]`
ordered fallback; `**` is document order (reference used reversed stack order); `deny_final_paths` ⇒
`login_wall`; `page_no_data` when the page has no JSON block (spike parity); `fields[]` with labels/aliases;
strict schema (unknown/missing keys fail); `<meta>` attribute order no longer matters.

## API (H3, exact)
```python
from services.runtime.page_readers import (
    load_profile, list_profiles, match_profile, read_page, PageRead, FieldRead, PageReadError)
load_profile(id) -> dict        # ValueError: bad id / malformed profile · KeyError: unknown id · returns a copy
list_profiles() -> list[str]    # sorted ids
match_profile(url) -> str | None  # by urlsplit(url).hostname (lowercased); 2 profiles on one host ⇒ ValueError
read_page(final_url: str, html: str, profile: dict) -> PageRead
PageRead(target_id: str|None, anchor: str|None, fields: dict[str, FieldRead])   # one entry per profile field
FieldRead(value: int|None, approx: bool, raw: str, reason: str)                 # frozen dataclasses
PageReadError(code)  # .code
```
Profile keys (exactly; anything else ⇒ ValueError): `id, label, hosts[], deny_final_paths[], target_id{url_patterns[], meta_property}, anchors[{name, id_path, require, values{<field>{path|paths[], number}}, unverifiable?{<field>{present, reason}}}], fields[{name, label, aliases[]}]`.
Validation: id `^[a-z0-9-]{2,64}$` = file stem; hosts lowercase bare host; deny paths start with `/`;
every url_pattern compiles and has a capture group; each value spec has `number ∈ {exact, abbreviated}`
and exactly one of `path`/`paths` (non-empty); value/unverifiable fields must be declared in `fields`;
field names `^[a-z][a-z0-9_]{0,63}$` without `__`, unique; unverifiable reason `^[a-z][a-z0-9_]+$`
and not a page code / `missing` / `unparsed`.

`paths[]`: first path whose value is non-null wins, then parsed with the spec's `number` mode.

## Reason codes
- Page level (`PageReadError.code`): `login_wall` (final URL path starts with a `deny_final_paths`
  entry) · `post_id_not_found` · `id_mismatch` (URL id ≠ `og:url` id) · `page_no_data` (no
  `<script type="application/json">` block) · `post_not_in_page`.
- Field level (`FieldRead.reason`): `missing` · `unparsed` · profile `unverifiable.reason`
  (FB: `comments_restricted`; sample: `replies_hidden`). `""` when a number was read.
- Numbers: `exact` = int ≥ 0 only (a string ⇒ `unparsed`). `abbreviated` = int / `"19"` exact;
  `"1,3K"` `"1.3K"` `"2,4 triệu"` `"3 tr"` ⇒ approx (×1e3 k/n/nghìn, ×1e6 tr/triệu/m, ×1e9 tỷ/b);
  `"1.234"`/`"1,234"` (no unit) ⇒ `unparsed`.

## H4 frame shape
`load_download_frame(store, minio_key=…, filename=…, page_reader="<profile id>", map_row={row_key, values{url}})`
⇒ 1-row DataFrame, columns in this order:
`__row_key, __url, (<field>, <field>__approx, <field>__reason) × profile fields in order, __read_status, __read_reason`.
- dtypes: `<field>` `Int64` (`<NA>` when unverified) · `<field>__approx` `bool` · every other column `object` holding `str`.
- `__row_key`/`__url` from `map_row` (`row_key`, `values.url`), `""` when absent / not a str.
- `__read_status`: `ok` (all fields read) · `partial` (≥1 field null — also when all are null but the
  page was bound; autonomous decision) · `failed` (PageReadError). `__read_reason` = page code on
  `failed`, else `""`.
- On `failed`, every `<field>__reason` = the page code (a null always carries a reason); `__approx` False.
- `final_url` passed to `read_page` = `map_row.values.url` (the link asked for). See gap #2.

Fail-loud (`OperationError(kind="fetch")`, before any read where possible): dispatch name
(`filename` hint or key) not `.html`/`.htm`; unknown/bad profile id; malformed profile; page
> 12 MiB (`MAX_PAGE_BYTES`, read bounded to limit+1 bytes via `resolve_artifact_bytes(max_bytes=)`);
non-UTF-8 page. `.html` WITHOUT `page_reader` still fails closed as before (unchanged).

## Out-of-list change the orchestrator must make (NOT done — outside my files)
**`services/runtime/activities/device_download.py`** — the device lane is where a `capture_page`
download lands; today `sniff_suffix` (line ~84) raises on HTML and `_informative("x.html")` is False,
so a captured page can never reach the reader. Minimal change:

1. `load_device_table` (line 98) — add kwargs and a first branch:
```python
def load_device_table(
    store: Any, object_key: str, *, filename: str | None = None,
    run_id: str | None = None, step_id: str | None = None,
    sheet: str | None = None, sheet_pattern: str | None = None,
    page_reader: str | None = None, map_row: dict | None = None,
) -> Any:
    """Read one machine download into a table. Never returns an empty one."""
    from ..specs.artifact_data import load_download_frame

    if page_reader:  # H4: a captured page (HTML expected here) → its 1-row read table
        return load_download_frame(
            store, minio_key=object_key, filename=filename or "page.html",
            page_reader=page_reader, map_row=map_row)
    hint = filename if _informative(filename) else None
    ...
```
2. `resolve_device_recording_fetch_data` (line 147) — pass them through:
```python
        fetch_data[op_id] = load_device_table(
            store, object_key, filename=params.get("filename"), run_id=run_id,
            step_id=op_id, sheet=params.get("sheet"),
            sheet_pattern=params.get("sheet_pattern"),
            page_reader=params.get("page_reader"), map_row=inputs.get("_map_row"))
```
(`_map_row` key/location is agent E's H6 — if E nests it under `inputs["_inputs"]`, read it from there.)
Test to add with it: device op with `params.page_reader` + object key `…/page.html` ⇒ 1-row frame (patch
`artifact_data.resolve_artifact_bytes`, reuse `services/tests/fixtures/page_readers/reel.html`).

Not wired (not needed for O1's device lane): server-side browser replay `artifact_binary.resolve_download_data`
(`recording_fetch.py:316`) — it would need the same two kwargs if a `browser_recording` op ever carries `page_reader`.

## Gaps / notes for later stages
1. `device_fetch_ops` / compile (`ai/device_step.py`) must emit the fetch op with `params.page_reader`
   and `params.filename` (`page.html`) — Stage 2 agent H.
2. **`login_wall` by final path needs the FINAL url**; H1 does not carry it back from the host, so the
   reader gets the requested link. A sign-in page served at the same URL ends as `post_id_not_found` /
   `page_no_data` / `post_not_in_page` (still `failed`, never a wrong number). If the host later reports
   the final URL in the download outcome, pass it as `map_row.values.url`-equivalent — needs an H1/H4
   amendment (OQ for B), not done.
3. `sample-post` profile ships in the image (host `posts.example.test`, reserved TLD) — usable for the
   Stage 3 in-cluster static page lane if that page uses `/p/<id>` + `og:url` + `{"item":{"id"},"stats":{…}}`.
4. PG port-forward 5433 dropped mid-run twice (psycopg `Connection refused` in conftest's clone fixture,
   other agents running in parallel); reruns green. Not restarted (orchestrator-owned).

## Exit gate (real output)
```
$ source tmp/test-env.sh && .venv/bin/python -m pytest services/tests/test_page_readers*.py \
    services/tests/test_artifact_data.py services/tests/test_edge_dispatch_download_table.py -q -n 0
113 passed in 15.84s
$ .venv/bin/ruff check services/runtime/page_readers services/runtime/specs/artifact_data.py \
    services/tests/test_page_readers.py services/tests/test_page_readers_frame.py
All checks passed!
$ bash scripts/secret-scan.sh <all new/changed files>
BLOCK=0  WARN=0  INFO=0  CLEAN
```
Red-when-removed (verified by temporarily editing, then restoring):
- engine id binding (`str(id_value) != target` removed) ⇒ 9 failed (incl. `test_post_target_behind_three_decoys`,
  `test_reel_exact_bound_to_target_not_decoy`).
- profile share `paths[]` reduced to `share_count_reduced` only ⇒ 4 failed (incl.
  `test_post_share_from_share_count_only`, `test_post_restricted_comments_and_exact_share_first`).
LOC: `artifact_data.py` 484 (≤500), `engine.py` 272, `__init__.py` ~200, `frame.py` ~114; tests 320 + 212.
