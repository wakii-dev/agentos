# ams-sr-18-1 — Stage 1 lane B (W1 tables) — done

Issue #2652, spec `docs/specs/ams-sr-18-1.html`. Lane B only: W1 pack tables + versions + tests. Nothing committed or pushed.

## Evaluator facts (cite)
- `ams_ticket_required_check` = `services/runtime/workforce_seed/packs/library-ams-intake.json`: entry 1.2.0 at line 1237 (op `derive`, `present` expr line 1412, `complete` line 1432, `key` line 1444); 1.3.0 copy at ~1646/1670/1682 (adds `template_attachment`).
- `source` values: `text` (default), `image_attachment` (mime `image/*` or ext png/jpe?g/gif/webp/heic/bmp), `media_attachment` (image or clip), `template_attachment` (1.3.0). Images use `image_attachment` (mission text line 1247).
- `text` rows match `regex_match(key, pattern)` where `key = fold_text(text)[:10000]` (line 1444): patterns run on FOLDED text (no diacritics, lower case; wiki format characters stripped), so patterns are written without accents.
- `tier` is NOT read by the check. It is read by W1 `s03l_line_values` (the `fallback` row is projected out of the gate, see test_ams_2086_sr021_vac_required). SR-18.1 rows use `tier ""`.
- Rows of the same `field` are NOT alternatives: `complete = 1 only if missing_list is empty` (line 1432), every row of the use case must be present, no OR between rows. So the OR for customer code is ONE pattern with two branches.

## Rows added (finished pack `ams-w1-ticket-coordination.json`)
`ams_required_fields` 1.6.0 → **1.7.0** (lines 5094–5112):
| field | source | pattern | ask | tier |
|---|---|---|---|---|
| image | image_attachment | "" | Anh/chị đính kèm giúp em ảnh chứng từ của khách (ảnh chụp phiếu hoặc màn hình) | "" |
| shop_code | text | `\bshop\b[^a-z0-9\n]{0,12}58\d{3}\b\|^\s*58\d{3}\s+[a-z]` (form row `Shop \| 58xxx`, or title prefix `[58xxx]` once brackets are stripped) | Anh/chị bổ sung giúp em mã shop (5 số) đang gửi yêu cầu | "" |
| customer_code | text | `(?<![a-z0-9])lp\d{18}(?!\d)\|(?<!\d)\d{15}(?!\d)` (LCV OR TCQG, AD-9) | Anh/chị bổ sung giúp em ít nhất một mã của khách: mã khách hàng Long Châu hoặc mã tiêm chủng quốc gia | "" |

OR-semantics evidence: tests `test_at_least_one_of_lcv_or_tcqg_is_enough` (LCV only, TCQG only both complete), `test_a_tcqg_pattern_is_silent_inside_the_23_digit_so_and_the_19_digit_oa_and_a_short_lp` (23-digit SO starting 58, 19-digit OA, LP+17 digits, 16 digits → customer_code still missing). Ask texts do not match their own patterns (`test_the_ask_texts_do_not_match_their_own_pattern…`, lesson #2394).

`ams_use_case_keywords` 1.29.0 → **1.30.0**: five VADS rows, weight 2, SR-18.1 (lines 2985–3030): `\bLSTC\b`; `giám hộ`; `cập nhật thông tin (khách|người) tiêm`; `\bactive lại (mã|KH|khách)`; `\bmã (TCQG )?(bị )?trùng\b` with none_of `gộp mã`, `inactive khách hàng` (keeps SR-01.2 «gộp mã KH» / «inactive khách hàng» away). Existing row `cập nhật mũi tiêm` (weight 1, no project) kept; it did not misroute anything.

`ams_use_case_fields` 1.33.0 → **1.34.0**: `{VADS, SR-18.1, pl "", epic "", assignee "", monitor_only true, monitor_ams_required false}` (line 4181).

`ams_use_case_routes` 1.17.0 unchanged: SR-18.1 → `wf_ams_sr_18_1` already present (line 550).

## Scores (synthetic paraphrases, project VADS)
| sample | before (origin/ci rows) | after |
|---|---|---|
| 34844 giám hộ | SR-17.1 0.25 | **SR-18.1 2.0** (SR-17.1 0.25) |
| 34855 LSTC | SR-17.1 0.25 | **SR-18.1 2.0** |
| 34879 gỡ mã … mã trùng | SR-01.1 1.0 | **SR-18.1 2.0** vs SR-01.1 1.0 |
| 34688 cập nhật thông tin khách tiêm | SR-17.1 0.25 | **SR-18.1 2.0** |
| 34808 active lại mã KH | unrouted (SR-01.1 1.0, SR-14.1 1.0 tie) | **SR-18.1 2.0** vs 1.0 |
Regression paraphrases (SR-14.1 ×2, SR-01.2/SR-01.1 ×3): scores identical before/after; no SR-18.1 score. Several of them are unrouted/ambiguous today and stay so ("keep routing as today").
Risk to note: if a real 34879 text also contains the phrase «mã TCQG», SR-01.1 reaches 2.0 and ties with SR-18.1 (ambiguous → asked to AMS). Not seen in the sample as given.
Regression texts: not in repo fixtures; read VADS-33505/33496/33494/33507/33506/33499 read-only with `jira_get_issue`; only synthetic paraphrases (no names, phones, real codes) are stored in the test.

## Versions
- `wf_ams_w1_01` 1.88.0 → **1.89.0** (authoring overlay + finished pack, `_comment` line for #2652 in both).
- W1-02 unchanged (1.56.0). Library `library-vac-sales` 1.3.0 is lane A's; `test_ams_2087_sr022_vac_pack.py` pin changed 1.2.0 → 1.3.0 (+ W1 pins).
- Authoring overlay carries only workflow version + `_comment` (same as 63e68cb5); tables live in the finished pack only. No finish tool run needed (`_pack_from_template_finish.py` serves template-built packs).
- **origin/ci has moved** (146722dd): W1-01 is now 1.88.1 (#2654, SR-05.1) in both W1 files; 1.89.0 stays above it, but the merge will conflict on the version lines, the `_comment` header and the `test_2259_w1_pack.py` pin comment. Resolve by keeping 1.89.0 and the union of comments.

## Tests
- New `services/tests/test_ams_2652_sr181_w1.py` (31+ cases): required gate on the five samples, each missing case asks once, title-prefix shop, OR, digit-run guards, ask self-match, routing + no ties, red-when-rows-removed (gate and routing), other projects untouched, Monitor-first fields/route, versions.
- Pins already updated by the earlier attempt (≈37 test files, W1 versions only) + the one library literal.
- Exit-gate run (venv python, `--noconftest`, 37 files, 3368 s): 19 failed, 1768 passed, 1 xfailed, 9 errors. Triage:
  - 4 failures were MY pins and are fixed (re-run green, 171 passed): `test_ams_2411_2413…::test_every_keyword_row_carries_none_of` (+SR-18.1 in the none_of set), `test_ams_2121_sr23_gapfix::test_b1_one_table_feeds_both…` (+SR-18.1 in the required-fields use-case set), `test_ams_2332…::test_the_fixture_covers_the_reproduced_gap` (>= 30 → >= 29 routes without a fields row), `test_s1_w1_pack::test_monitor_and_field_tables_are_data_usernames_only` (+ SR-18.1 fields row).
  - 15 failures + 9 errors need PG / the golden runner and fail the same way on a clean `origin/ci` (9f7d4ef4) worktree under `--noconftest` (proved in a separate worktree, since removed): `test_s1_w1_pack` golden ×4 + ticket_note ×2 + ask_back ×1, `test_ams_2201_w1_01_chat_confirm` ×3, `test_ams_2121…::test_b1_f9`, `test_ams_2126_sr231_pack` ×2, `test_ams_2389_inc022…::test_w1_01_does_not_hand_off…`, `test_ams_w1_access_confirmation` ×1; errors = `test_ams_2345_ticket_lock` ×9 (`store` fixture needs PG).
  - Golden fixture `wf_ams_w1_01.jsonl` not touched. Goldens could not be executed offline here, so no golden run evidences SR-18.1; if CI goldens pin the keyword table they run with PG on EKS (`scripts/test-eks.sh`).
- `scripts/check_pack_versions.py --base origin/ci` rc 0. `pack_lint` on the W1 pack: `ok: true`, no findings.

## Not done / notes
- Nothing for samples was forced; all five route to SR-18.1.
- Files outside my list modified in the worktree were left alone (lane A + earlier-attempt pins). `docs/project/factory-onboarding-plan.xlsx` shows modified in the worktree and is not mine.
