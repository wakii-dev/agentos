# cowork-sheet-row-enrich — signed-in page fix, server side (§13.3 fix attempt #1)

> Spec `docs/specs/cowork-sheet-row-enrich.html` · H3/H4 amendment · Harness component: **Validation**
> (id bound to the page's own object, fail-closed on ambiguity) + **Context** (the browser's final URL
> grounds id resolution). No commit/push/stash, no cluster.

## Lỗi / Gốc / Vì sao lần trước không bắt được
- **Lỗi:** a real-app test with a signed-in Facebook session read 1 of 3 sample links.
- **Gốc:** (1) the server never knew the page's final URL (TD-1912), so `share/p/…` and `share/v/…` links
  had no id, and signed-in pages carry no `og:url`. (2) A signed-in post is a single-post dialog over a
  feed of decoy posts, and its id is only in the dialog's `storyID` (base64 `S:_I<actor>:<post>:<post>`).
  (3) Signed-in counts are at `…comet_ufi_summary_and_actions_renderer.feedback.adaptive_ufi_action_renderers[].feedback.*`.
- **Why the earlier tests missed it:** every fixture had the logged-out shape (`og:url` + flat UFI feedback).

## Files changed (only these)
| File | Change |
|---|---|
| `services/runtime/page_readers/engine.py` (417 LOC) | `captured_url(html)` + marker strip; final URL used for `deny_final_paths` and id resolution; `target_id.page_values`; `id_ambiguous`; path language allows repeated `**`; `resolve_all`; JSON blocks parsed at most once (`_Blocks`) |
| `services/runtime/page_readers/__init__.py` (275) | Validates `target_id.page_values` at load and fails loud; re-exports `captured_url` |
| `services/runtime/page_readers/frame.py` (120) | Adds a `__final_url` column at the **end** of the frame (additive) |
| `services/runtime/page_readers/profiles/facebook-public-post.json` | Adds `page_values` from `**.storyID` and signed-in `paths[]` fallbacks for reactions, comments and shares |
| `services/runtime/report_delivery/template_update.py` | One `REASON_TEXT` entry for `id_ambiguous` |
| `services/tests/test_page_readers.py` (528) · `test_page_readers_frame.py` (241) | New tests + the column list now includes `__final_url` |
| `services/tests/fixtures/page_readers/{post_dialog_loggedin,reel_loggedin}.html` | New SYNTHETIC fixtures (fake ids/numbers, no `og:url`) |

`frame.py` and `artifact_data.py` needed no change to pass the URL through: the marker sits inside the
captured bytes, so the engine reads it on its own.

## Contract (exact)
- **Marker:** the page starts at byte 0 with `<!--cowork:captured-url <URL> -->\n`.
  - The URL must match `https?://\S+` with a hostname, be at most 8192 chars, and contain no raw `--`.
  - `%2D`/`%2d` is decoded back to `-`. The extension writes `-(?=-)` as `%2D`, and `%2D` ≡ `-` under RFC 3986.
  - Anything else is ignored: no newline, CRLF, BOM or anything before the marker, a non-http(s) scheme, whitespace, a bad terminator.
  - A marker anywhere other than byte 0 is page content and is never trusted. The marker line is stripped before the page is parsed.
- **`read_page(final_url, html, profile)`:** the signature is unchanged. The first argument is the requested link.
  - final = `captured_url(html) or requested`.
  - `login_wall` is decided on final.
- **Id resolution order:** requested-URL patterns → final-URL patterns → `meta_property` → `page_values`.
  - If the requested id and the final id both exist and differ ⇒ `id_mismatch` (the link redirected to another object).
  - The URL-vs-meta mismatch check works as before.
  - `page_values` is consulted only when nothing earlier produced an id. A reel's story id is not its video id, so a URL id must win.
- **`target_id.page_values`** (optional, non-empty list): each entry is `{path, decode?: "base64", pattern?: regex with ≥1 group}`.
  - Every non-null value at `path` across all JSON blocks is decoded and regex-extracted (`group(1)`).
  - Base64 decoding is strict (`validate=True`), standard alphabet then URL-safe, with padding tolerated.
  - The first entry that yields anything decides: 1 distinct id ⇒ target; more than 1 ⇒ `PageReadError("id_ambiguous")`; values that don't decode or don't match are ignored.
  - Unknown keys, a bad decode mode, a bad regex or a regex without a group all ⇒ `ValueError` at load.
- **Path language:** `**` may now repeat (`a.**.list.**.b`). Each one means the first descendant object in document order, list elements included.
- **`PAGE_REASONS`** gains `id_ambiguous` (REASON_TEXT: "trang chứa nhiều nội dung, không xác định được đúng nội dung của link").
- **H4 frame:** `__final_url` (str, `""` when the page has no marker) is the LAST column, also on `failed` rows. Every earlier column is unchanged.

## Exit gate (real output)
```
$ source tmp/test-env.sh && .venv/bin/python -m pytest services/tests/test_page_readers*.py \
    services/tests/test_template_update.py services/tests/test_page_read_plan_run.py -q -n 0
153 passed, 1 warning in 18.30s      # the FutureWarning (merge.py concat) is present with the original frame.py too
$ .venv/bin/python -m pytest services/tests/test_row_enrich_stage4.py services/tests/test_row_enrich_stage4_retry.py \
    services/tests/test_page_read_plan.py -q -n 0
60 passed, 1 warning
$ .venv/bin/ruff check services/runtime/page_readers services/runtime/report_delivery/template_update.py \
    services/tests/test_page_readers.py services/tests/test_page_readers_frame.py
All checks passed!
$ bash scripts/secret-scan.sh <all changed/new files>      BLOCK=0 WARN=0 INFO=0 CLEAN
```
**Red-when-removed** (in-memory mutation of the engine, then the reader tests):

| Rule removed | Failing tests |
|---|---|
| Byte-0 rule (marker trusted anywhere) | `test_a_marker_inside_the_page_is_never_trusted` |
| Uniqueness (first value wins) | `test_two_different_story_ids_are_ambiguous` |
| `page_values` support | both `test_signed_in_post_bound_via_story_id_not_a_decoy` cases, `…count_paths_are_load_bearing…`, `…ambiguous`, `…without_decode_or_pattern` |

Profile load-bearing tests:
- `test_page_values_are_load_bearing_in_the_profile`: drop `page_values` ⇒ `post_id_not_found`.
- `test_signed_in_count_paths_are_load_bearing_in_the_profile`: drop the adaptive paths ⇒ all fields `missing`.

## Live verification (local only, the private captures were never copied into the repo)
Script: `/private/tmp/claude-501/-Users-huyenduong-Documents-Dev-Git-lab-frt-agent-os/94c50198-a0b2-4a5c-8cb8-ef22d6b28727/scratchpad/loggedin-probe/verify_live.py`. It prepends the marker exactly as the extension writes it.

| Page | Requested | Marker | Result |
|---|---|---|---|
| live_post | share/p/… | none | target <post-id> (via storyID): reactions **4732**, comments **comments_restricted**, shares **171** |
| live_post | share/p/… | final `/<page>/posts/pfbid…` | same: 4732 / restricted / 171 |
| live_reel | share/v/… | none | `post_id_not_found` (fails closed) |
| live_reel | share/v/… | final `/reel/<reel-id>` | reactions **45629**, comments **474**, shares **1600 (approx)** |

On the live post, the storyID occurs 3× and always names the same post, so the distinct set has one element and nothing is ambiguous.

## Notes for the orchestrator
- The post now reads correctly even without the marker (via `storyID`). The reel needs the marker.
- TD-1912 can be closed once the extension ships the marker line. `login_wall` by final path now works whenever the marker is present.
- `test_template_update.py::test_reason_text_covers_codes…` does not list `id_ambiguous` (not my file). Coverage is in `test_page_readers.py::test_id_ambiguous_has_its_own_reason_text`.
