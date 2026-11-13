# O1b Stage 2 — done (2026-10-25) · T-23 (+ SR-5 for T-24)

TikTok is **data only**. No generic module (engine / plan / writer) needed a change. No commit, no deploy.

## Files
- `services/runtime/page_readers/profiles/tiktok-video.json` (new)
- `services/tests/fixtures/page_readers/tiktok-video{,-large,-caption,-formula,-unavailable,-login}.html` (new, synthetic)
- `services/tests/test_page_readers_tiktok.py` (new, 193 LOC; `test_page_readers.py` was 696 LOC, so it is not touched)
- `services/tests/test_page_read_plan.py` (+1 test, 443 LOC)
- `scripts/e2e/sheet_row_enrich_sr5.py` (new, 141 LOC)
- `scripts/e2e/sheet_row_enrich_e2e.py` (175 LOC): SR-5 is in the docstring table, in `SCENARIOS` (and so in `--only`), and in `LANE_ORIGINS`. `LANE_ORIGINS` = FB, posts and https://www.tiktok.com, revoked in setup and teardown.

## Profile `tiktok-video`
- Hosts: www.tiktok.com, tiktok.com, m.tiktok.com. `deny_final_paths ["/login"]`.
- `fetch`: dedicated window, pace 2000 ms + 2000 ms jitter (same as FB).
- `target_id`: `url_patterns ["/video/(\\d+)"]`, then `meta_property og:url`.
- Fields:
  - views (Lượt xem), likes (Lượt thích), comments (Lượt comment), shares (Lượt chia sẻ): number.
  - title (Tiêu đề): `kind: text`.
- Aliases (VN + EN):
  - xem / view / views / lượt view / số lượt xem
  - thích / like / likes / lượt like / tim / lượt tim
  - comment / comments / lượt bình luận / bình luận
  - chia sẻ / share / shares / lượt share
  - title / caption / mô tả video / tiêu đề video
- Bare «mô tả» is deliberately NOT an alias. It is often a person's own description column, and we must not overwrite it with the caption.
- A test checks that no folded alias belongs to two fields and that none is link/url.
- Anchor `video`:
  - `id_path "id"` + `require "statsV2"`.
  - `statsV2.playCount/diggCount/commentCount/shareCount`: `abbreviated` + `rounded_from 10000`.
  - `desc` → title, `max_chars 500`.

## Fixtures (synthetic)
- Real page structure: og:url + `<script id="__UNIVERSAL_DATA_FOR_REHYDRATION__" type="application/json">` → `__DEFAULT_SCOPE__["webapp.video-detail"].itemInfo.itemStruct`. Both `stats` and `statsV2` are present.
- Every fixture has a decoy related video (id …999, large numbers) BEFORE the target (id 7100000000000000002) in the same block.
- No real ids, names or captions. The ids are not Luhn-valid, so `secret-scan` reports INFO=0.

## Tests (real output)
- `source tmp/test-env.sh && ../agentos/.venv/bin/python -m pytest services/tests/test_page_readers*.py services/tests/test_page_read_plan.py -n 0 -q` → **205 passed** (was 185 + 19 TikTok + 1 plan).
- `test_page_readers_tiktok.py`: 19 tests.
  - Profile + host match + fetch options + labels/kinds/threshold, plus the alias-collision guard.
  - VN and EN header mapping (3 cases).
  - Small counts are exact and bound to the target, not the decoy.
  - 418600 and 17000 ⇒ approx; 571 and 1119 stay exact.
  - `rounded_from` is load-bearing.
  - A caption with newlines, emoji and hashtags becomes one line.
  - A caption starting with «=» is kept verbatim (the writer escapes it).
  - og:url gives the id for a /t/ short link.
  - A link to another video ⇒ `id_mismatch`.
  - Unavailable video ⇒ `post_not_in_page`.
  - Sign-in capture ⇒ `login_wall`.
  - No «tiktok» in engine/frame/`__init__`.
  - Frame H4: the title column is object/str, likes is approx, and a failed row gets title None + reason.
- Plan test: a sheet with Link / Tiêu đề / Lượt xem / Lượt thích / Bình luận / Chia sẻ ⇒ 5 set items; only the title has `kind: "text"`.
- Red when removed (profile mutated, then restored):
  - drop `rounded_from` ⇒ 4 failed
  - drop `kind: text` ⇒ 20 failed (the profile no longer loads)
  - drop `/login` ⇒ 2 failed
  - drop alias `tim` ⇒ 1 failed
- `ruff` is clean on every changed .py file. `py_compile` is OK on the 2 scripts. `secret-scan` is CLEAN (BLOCK 0 / WARN 0 / INFO 0).

## SR-5 (NOT run — orchestrator deploys + runs)
`python3 scripts/e2e/sheet_row_enrich_e2e.py --only SR-5` from the worktree root, after `./scripts/deploy-fast.sh api worker`, on a network that reaches tiktok.com (**VPN off**).

The flow is like SR-1: a synthetic xlsx built in code (6 columns, no note column) with the 3 links B authorised ⇒ attachment turn ⇒ plan ⇒ grant https://www.tiktok.com ⇒ confirm ⇒ run ⇒ copy.

| Check | What it asserts |
|---|---|
| SR-5.1 | cards |
| SR-5.2 | 3 rows, Link, origin, `reader == "tiktok-video"`, hosts |
| SR-5.3 | grant + pack push |
| SR-5.4 | run starts |
| SR-5.5 | 3 jobs ok |
| SR-5.6 | succeeded / partially_failed |
| SR-5.7 | number cells are int, or kept + note |
| SR-5.8 | row …0292 likes: int + format contains `"~"` + note contains «làm tròn» |
| SR-5.9 | titles are non-empty strings, none starting with `= + - @ \t \r` |
| SR-5.10 | Link values + hyperlinks untouched; header = 6 columns + «Ghi chú cập nhật» |
| SR-5.11 | summary dict + 3 diff cells `field == "title"` with a string `new` |

Assumptions not verified against a live run:
- SR-5.2 reads `plan.steps[].reader` the same way SR-2 already does.
- SR-5.8 relies on `template_update.APPROX_NUMBER_FORMAT` containing `"~"`, and on the note wording «trang chỉ hiện số làm tròn».

## Generic changes needed
None.
