# ams-sr-data-export — #3172 stage 1, W7 + W6 slice (#3179 option A + #3180, versions + RAI)

Spec: docs/specs/ams-sr-data-export.html R-40 / AD-60 (#3180), R-39 / AD-59 (#3179), R-41 / AD-61.
Workdir tmp/wt-3172, branch fix/3172-ams-sr-data-export. No commit, no push.

## #3180 — PII = customer data only (DONE, data only)

Live case: TADS-68934 run_19840bc59d9c4ad9, columns Vùng, Shop, Tên Shop, ASM, Tên Nhân Viên,
SL Đánh Giá, SL Hài Lòng ⇒ «Tên Nhân Viên» matched «họ tên» (`ten (… |nhan vien|nv|nguoi)`) ⇒ BOD asked.

Root: table `ams_pii_column_aliases` 1.0.0 listed staff forms under «họ tên», and no class excluded
shop / staff columns. `ib_template.pii_hits` = `regex_match(fold_text(column), pattern)` per row (one
rule for sheet, description and OCR lines), so the fix is the table rows only — no expression changed.

Change (finished pack `packs/ams-w7-data-export.json` and overlay `packs/authoring/ams-w7-data-export.json`,
identical rows):
- «họ tên» core: `\bho (va )?ten\b|\bten (khach hang|kh)\b|full ?name|customer name` (dropped nhan vien / nv / nguoi).
- Every one of the 9 rows = `(?<!nv )(?<!shop )(?<!asm )(?<!ncc )(?<!vien )(?<!hang )(?:<core>)(?!.*\b(shop|cua hang|nhan vien|nv|asm|nha cung cap|ncc)\b)`.
  The lookbehinds catch the word before the alias («NV SĐT», «Nhân viên SĐT», «Cửa hàng địa chỉ»); the
  lookahead catches it after («SĐT shop», «Email nhân viên»). Longest pattern 184 chars (cap 200).
- Table version 1.1.0.

Test: `services/tests/test_ams_3180_pii_customer.py` (new, 26 cases): pattern length ≤ 200; customer columns
(Tên khách hàng, Họ và tên, Họ tên, SĐT KH, Số điện thoại khách hàng, CCCD, Địa chỉ khách hàng, Email) ⇒ the
one expected class; TADS-68934 columns + Tên NV, SĐT shop, Điện thoại cửa hàng, Địa chỉ shop, Email nhân viên,
Nhân viên SĐT, Địa chỉ nhà cung cấp, SĐT ASM ⇒ no class; scripted run of TADS-68934 sheet ⇒ has_pii 0;
same sheet + «SĐT KH» ⇒ has_pii 1. Red when reverted: «Tên Nhân Viên» / «Tên NV» / «SĐT shop» /
«Email nhân viên» / TADS-68934 run all match on the 1.0.0 rows.
Goldens: none changed (no W7 golden column is a shop / staff column; PII_SHEET «Họ và tên», «SĐT» still PII).

## EKS evidence

| run | tree | files | result |
|---|---|---|---|
| tmp/test-eks/20261214-115057-4001228 | branch | 3180 + 2613_golden, 2613_w7_flow, 2613_w7_review_fixes, 3133_w7_mail, 3149_reply_verdict, 3047_w7_comments, 3045_sr201_mail, s1_w7_pack | 28 failed / 339 passed |
| tmp/test-eks/ci-baseline-w7-20261214-115411 | clean origin/ci 5fbeb4edc (worktree removed) | same minus the new file | 28 failed / 313 passed |

Red list branch == red list origin/ci (comm: 0 new, 0 gone). New test: 26 passed, 0 failed.
Pre-existing reds (both trees): `test_a_refusal_is_no_confirm[*]`, `test_the_refusal_is_one_negation_list_times_every_confirm_word`,
`test_a_refusal_screenshot_is_no_confirm_image[*]`, `test_the_finished_pack_is_the_finish_of_draft_overlay_fragments_and_block`
(finish fails on the known W1 error), `test_s1_w7_pack::test_installs_per_tenant_scope_and_publishes_only_once_bound` (seed exit 2).
Not run yet: test_gov_rai_records.py (RAI not touched yet).

## #3179 — option A «SOT» (W7 and W6 SR-09.1 keep one rule)

Live case: TADS-68938 run_31b312dcf1a74a89 — «Anh cf nha» by duytt37 (in W1 ams_monitors, not the Monitor) dropped ⇒ confirm-missing.
Root: `ib_facts.ams_accounts` = monitor + monitor_name + every ams_monitors username; `said` dropped all of them.

Change, identical in `blocks/ams_data_export.json` (W7) and `blocks/ams_confirm_evidence.json` (W6), and in both finished packs (finish script blocked by the W1 error):
- `ams_accounts` before: `[monitor, monitor_name] + [ams rows' username]` → after: `[monitor, monitor_name]` (non-empty).
- new derivation `system_lines` = patterns of kind `system-line` of `col['words']`; new ib_facts input `words: ${table.ams_data_export_words}`
  (W6 block already lists that W7 table in external_tables — verified).
- `said` also drops a comment whose `fold_text(body)` matches any system line. The `ams` input stays (unused) so the
  2757 identity pins on inputs/external_tables are unchanged; `ams_reply_opinion` (library) untouched — it ignores unknown kinds.
- `ams_data_export_words` 1.4.0: +10 `system-line` rows — the 6 ams_data_export_asks sentences folded ({mention}/{ask} ⇒ `.*`)
  and 4 W1-01 shapes («dear .*nho anh/ ?chi cung cap them … truoc khi thuc hien tren he thong», «chua du co so de kiem tra, nho
  anh/ ?chi bo sung them thong tin», «ams da tiep nhan ticket .*nho anh/ ?chi bo sung», «dear .*thong tin ma don hang chua khop o
  tieu de»). Longest 102 chars. ib_people / ib_title_* unchanged (cap 10): an AMS confirmer is now in `lookup`.

Tests: new `services/tests/test_ams_3179_confirm_scope.py` (W7 via the 2613 scripted run, W6 via the 2757 compiled engine): non-Monitor
AMS «Anh cf nha» ⇒ confirmer + lookup (W7 card / W6 ib_people); title yes ⇒ card / `title`, no ⇒ confirm-missing; Monitor + reporter
ignored; every rendered asks sentence + 4 W1 shapes by a non-Monitor AMS ⇒ `said == []`; system lines ≤ 200 and compile; both blocks
equal on ams_accounts / system_lines / said. Red when reverted (with the old ams_accounts the AMS comment is dropped; without
system_lines the asks sentences reach the classifier).
Edited: `test_ams_2613_w7_review_fixes.py` — `test_an_ams_account_never_confirms` → `test_only_the_ticket_monitor_is_never_heard_not_every_ams_account`
(another AMS account is heard; the same account as Monitor is not — intent kept); kind list + `system-line`.
`test_ams_2757_sr091_pack.py`: identity assertions unchanged, only version pin.

## Versions (check_pack_versions --base origin/ci on W6 + W7 packs: exit 0)
W7 pack 1.9.0 → 1.10.0 · SR-06.1 3.0.0 → 4.0.0 · SR-07.1 / 08.1 2.7.0 → 3.0.0 · mail_result 1.3.0 → 2.0.0 (unchanged behaviour) ·
ams_data_export_words 1.3.0 → 1.4.0 · ams_pii_column_aliases 1.0.0 → 1.1.0 (finished pack, overlay, fragments).
W6 pack 1.3.0 → 1.4.0 · wf_ams_sr_09_1 3.7.0 → 3.8.0 (finished pack, overlay, fragment). `_comment` «#3179 …» added to both packs + overlays.
Pins: test_s1_w7_pack.py:60-63, test_ams_2613_w7_flow.py:291-292, test_ams_2757_sr091_pack.py:120.

## RAI (both NOT signed: «bản này soạn sẵn để A duyệt trong MR, chưa có chữ ký riêng trong chat»)
docs/governance/rai/ams-w7-data-export.json: pack_version 1.10.0, revision 7.0 (#3179 + #3180). signed_by / signed_at unchanged.
docs/governance/rai/ams-w6-access-config-admin.json: pack_version 1.4.0, revision 3.0 (#3179). signed_by / signed_at unchanged.

## EKS exit gate (sleep 13 before each run)
Files: 3179, 3180, 2757_sr091_pack, 2757_sr091_w1, 3076_sr091_app_pick, 3153_sr091_source_priority, 3167_sr091_doc_tag,
3167_sr091_inside_correct, 3167_sr091_w1_03_reminder, 2613_golden, 2613_w7_flow, 2613_w7_review_fixes, 3133_w7_mail,
3149_reply_verdict, 3047_w7_comments, 3045_sr201_mail, gov_rai_records, s1_w7_pack, s1_w6_pack.

| run | tree | result |
|---|---|---|
| tmp/test-eks/20261214-142312-4084860 | branch (final) | 31 failed / 638 passed |
| tmp/test-eks/ci-baseline-w7-20261214-141938 | clean origin/ci 5fbeb4edc (same files minus the 2 new; worktree removed) | 32 failed |

Branch reds ⊆ origin/ci reds (comm: 0 branch-only). 3179 + 3180: 58 cases, 0 red. One origin/ci red is gone on the branch
(`test_ams_2613_w7_review_fixes::test_an_ams_account_never_confirms` — renamed by this change).
Pre-existing reds on both trees include: refusal / refusal-screenshot cases + `test_the_refusal_is_one_negation_list…` (a built
pattern 232 > 200), finish-equality tests (W1 finish error), `test_s1_w7_pack` / `test_s1_w6_pack` seed install (exit 2),
`test_s1_w6_pack::test_the_pack_lints_clean…`, `test_gov_rai_records::test_cli_default_reads_the_store`,
`test_ams_2757_sr091_w1::test_versions_follow_the_changed_tables…` (W1 version pin 1.45.0 vs 1.52.0 — W1 agent's area).
An intermediate run (20261214-141508-4078448) had 3 test reds from my own `== [MONITOR]` (ams_accounts holds monitor and
monitor_name, both the same account) — fixed to a set compare, rerun above.
