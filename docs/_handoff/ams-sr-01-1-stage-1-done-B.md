# ams-sr-01-1 — Stage 1 done, Agent B (W1 required fields)

## Files changed
- `services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json` (finished pack, CRLF kept)
- `services/runtime/workforce_seed/packs/authoring/ams-w1-ticket-coordination.json`
- 31 files under `services/tests/` (version pins only, listed below)

## IMPORTANT finding: the authoring file does not hold the table
`ams_required_fields` lives only in the workbook template (not in the repo) and in the finished pack. The authoring W1 file has only `pack.tables` = ams_assignee_by_pl / ams_pl_tenant / ams_pl_chain / ams_team_pic, plus `_comment` and the workflow version. Same as the #2652 commit (cee273c2): in authoring it only bumped `wf_ams_w1_01` and added a `_comment` line. I did the same. The four rows exist ONLY in the finished pack.

## Skill facts learned (ams_ticket_required_check 1.2.0, library-ams-intake.json)
- Presence: `provided` key set, or `image_attachment` + has_image, or `text` and `regex_match(key, pattern)` (re.search) on `key = fold_text(text)` (accent-stripped, lowercase). `text` = title + description + non-agent comments with `* | { } [ ] ~ ^ #` and long dashes turned into spaces, so Jira table pipes are blanks in the required check.
- `(?P<line_value>...)` rows are handled by W1-01 `s03l_line_values` (requester-authored text only, raw fold_text, pipes kept) and then the row's `pattern` is blanked. Presence then needs the field name in `provided`, and `s03r_required.provided` carries only a fixed key list (only `order_code` comes from line values). A `line_value` group on `customer_code` would therefore make the field ALWAYS missing (no W1-01 step change allowed). So the rows use a plain pattern with an UNNAMED capture group 1 holding the LP code. Agent A's `s00b_ticket_facts` can read it with `regex_extract(text, pattern, 1)`. The pattern is folded-text based, so the extracted value is lowercase `lp…`.

## Rows added (verbatim, finished pack, appended after the SR-18.1 `shop_code` row)
```json
{"use_case": "SR-01.1", "field": "image", "label": "ảnh user đính kèm trên ticket", "pattern": "", "source": "image_attachment", "ask": "Anh/chị đính kèm giúp em ảnh user gửi kèm yêu cầu (ảnh chụp màn hình hoặc chứng từ)", "tier": ""}
{"use_case": "SR-01.1", "field": "customer_code", "label": "mã khách hàng ĐÚNG (mã được gắn mã TCQG)", "pattern": "(?<![a-z])(?<!noi )(?:dung|can gan|nhan ma)(?![a-z])[^\\n]{0,40}?(?<![a-z0-9])(lp\\d{18})(?!\\d)", "source": "text", "ask": "Anh/chị ghi giúp em mã khách hàng ĐÚNG (mã cần gắn mã tiêm chủng quốc gia) trên cùng dòng với chữ «đúng» hoặc «cần gắn», ví dụ: Mã KH đúng: LP…", "tier": ""}
{"use_case": "SR-01.1", "field": "customer_code_other", "label": "mã khách hàng CÒN LẠI (mã cần gỡ mã TCQG)", "pattern": "(?<![a-z])(?:con lai|sai|can go|xoa)(?![a-z])[^\\n]{0,40}?(?<![a-z0-9])(lp\\d{18})(?!\\d)", "source": "text", "ask": "Anh/chị ghi giúp em mã khách hàng CÒN LẠI (mã cần gỡ mã tiêm chủng quốc gia) trên cùng dòng với chữ «còn lại», «sai» hoặc «cần gỡ», ví dụ: Mã KH còn lại: LP…", "tier": ""}
{"use_case": "SR-01.1", "field": "tcqg_code", "label": "mã TCQG (15 số)", "pattern": "(?<!\\d)\\d{15}(?!\\d)", "source": "text", "ask": "Anh/chị bổ sung giúp em mã tiêm chủng quốc gia (15 số) cần chuyển", "tier": ""}
```
(The file stores them pretty-printed, 8-space indent, same key order as SR-18.1.) Limits: the label must come BEFORE the code on the same line (label up to 40 chars before the code); a code written before its label ("LP… (đúng)") is not recognised and is reported missing. «nội dung» is excluded as a label for «đúng».

## Versions bumped
| Item | Old | New | Where |
|---|---|---|---|
| table `ams_required_fields` | 1.9.0 | 1.10.0 | finished pack only (+ description tail `#2724`) |
| `wf_ams_w1_01` | 1.94.0 | 1.94.1 | authoring AND finished pack |
Also a `#2724` line added at the top of `_comment` in both files (authoring has two `_comment` arrays, only the first got it). `scripts/check_pack_versions.py` and `--base origin/ci` both exit 0; no other workflow/table needed bumping (origin/ci still has W1-01 1.94.0, table 1.9.0).

## Tests changed (version pins only, no logic)
`"1.94.0"`→`"1.94.1"` (W1-01) in 30 files: test_2259_w1_pack, test_ams_{2054,2087,2132,2190,2201,2321,2332,2333,2345,2375,2377,2380,2389,2394,2463,2536_inc241_aegis? (table only),2536_inc241_w1_routing,2578,2579,2607,2613,2652,2662,sr131_w1_otp_keywords,w1_access_confirmation}…; `"1.9.0"`→`"1.10.0"` (table) at: 2087:374, 2121:246,438, 2275:387, 2333:329, 2377:25, 2394:65, 2463:83, 2536_inc241_aegis:61, 2607:190, 2613:66, 2630:108, 2646:43, 2652:215. Use `git diff --stat -- services/tests` for the exact list. Not changed: test_ams_2121 expected use-case set (already red on origin/ci, lacks SR-15.1/SR-18.1; SR-01.1 would be one more).

## Evidence
Script (not committed, `tmp/` is gitignored): `tmp/prove_sr011.py`; it runs W1-01's real steps `s03l_line_values → s03r_required → s05a_ask_text` through `test_ams_2333_required_data._run`:
```
cd d:\FRT\agentos\tmp\wt-2724; $env:PYTHONUTF8=1; $env:PYTHONPATH="."
d:\FRT\agentos\.venv\Scripts\python.exe tmp/prove_sr011.py
```
Output (SyntaxWarning noise removed):
```
(a) both labelled + tcqg + image: complete=1 missing=[]
(a2) labels 'cần gắn' / 'cần gỡ' same line: complete=1 missing=[]
(b) one LP code only (labelled đúng): complete=0 missing=['mã khách hàng CÒN LẠI (mã cần gỡ mã TCQG)']
(b2) one LP code only, no label: complete=0 missing=[ĐÚNG, CÒN LẠI]
(c) two LP codes, no labels: complete=0 missing=[ĐÚNG, CÒN LẠI]
(d) 15 digits inside a 23-digit SO number: complete=0 missing=['mã TCQG (15 số)']
(d2) same SO number plus a real TCQG line: complete=1
(e) Jira table 'Shop | Mô tả | Lý do | Người báo | OA' + row "58123 | Gỡ mã TCQG <15> khỏi mã còn lại: <LP> , gắn vào mã đúng: <LP> | ...": complete=1 missing=[]
(e2) table with 'Nội dung: gỡ TCQG …' and 'mã đúng … mã sai …' in one row: complete=1
(f) no image: complete=0 missing=['ảnh user đính kèm trên ticket']
(g) 'Nội dung: <LP>' is not a label: complete=0 missing=[ĐÚNG]
ALL ASSERTS PASSED
```
The ask for case (b) (s05a) lists only the missing CÒN LẠI line with its Vietnamese ask text.

Pytest: `pytest --noconftest -o addopts="" -p no:cacheprovider <file>` per file via `tmp/runtests.ps1` on all test files containing the old/new W1 pins (67 files, includes test_ams_2333_required_data, 2394, 2463). Baseline = git worktree of origin/ci (detached, 17c506c0), removed afterwards. After-run reds vs baseline reds:
- Same red on both (pre-existing): test_ams_2121 ×2, test_ams_2201 ×3, test_ams_2389 ×1, test_ams_2474 ×2, test_ams_w1_access_confirmation ×1, test_s3_w2_pack ×5 (confirmed red on baseline by a separate run; plus 2 errors there).
- The only red that was mine: test_ams_2377 (a PINS dict line pinned both versions, I had missed `wf_ams_w1_01`); fixed, file now 53 passed, 1 xfailed.
- 2333 / 2394 / 2463: all passed.

## Unverified
- The first background run overlapped with an earlier foreground run and a few files were run twice; per-file results looked consistent. Files in my-run-only list (not in the baseline list) were only checked individually for test_s3_w2_pack and 2377. The remaining ~35 extra files were green in the after-run, so no baseline was needed for them.
- Not run: tests that need PG; the golden / agent A fragment; `pack_lint.py` on the W1 pack; extraction with `regex_extract(…, 1)` is by design, not exercised (only presence).
