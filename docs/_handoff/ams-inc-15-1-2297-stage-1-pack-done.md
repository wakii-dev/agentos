# ams-inc-15-1-2297 — Stage 1 (pack: D1 + D2 + D3) — DONE (not committed)

> Spec `docs/specs/ams-inc-15-1-aegis.html` (#2297, B approved 2026-11-19). wf_ams_inc_15_1 **1.10.1 -> 1.11.0**
> (one bump for the whole #2297 pack change; `check_pack_versions` exit 0 vs HEAD and origin/ci). Not committed, spec
> HTML untouched, no shared runtime / library skill code touched (stage 1b's `table_row_window@1.1.0` and
> `table_evidence_image@1.2.0` are consumed as shipped).
> B decisions: (a) group_by capability (1b), (b) WORST WINS, (c) keep_status true for every W1-04 comment-only conclusion.

## Files changed

| File | What |
|---|---|
| `services/runtime/workforce_seed/packs/ams-w2-order-payment-investigation.json` | finished pack: 1.11.0, `s00n` + the per-order chain (below), `_comment` entries (#2297 D1/D3 + #2297 D2) |
| `.../packs/authoring/ams-w2-order-payment-investigation.json` | overlay mirror (input, include_blocks.provided, every changed / new step's inputs·params·guard·for_each·degrade, `_comment`) |
| `.../packs/drafts/ams-w2-order-payment-investigation.json` | only the NEW steps (skeletons, params = TODO_AUTHOR filled by the overlay) + step order — the overlay cannot add a step the draft lacks |
| `services/tests/fixtures/workflow_golden/wf_ams_inc_15_1.jsonl` | 34 cases (23 old + o1 o2 o5 o6 + x1..x7), header comment |
| `services/tests/test_ams_2297_inc151_multi_order.py` | NEW, 39 tests incl. 8 red-on-revert golden runs |
| `test_s3_w2_inc151_requester_info.py`, `test_ams_2275_intake_block.py`, `test_ams_2218_inc151_monitor_chosen.py`, `test_ams_2065_inc151_monitor_sso.py`, `test_s3_w2_pack.py` | assertions moved with the new shape (ids, versions, guards, for_each over per-order lists); none loosened |

## What the pack does now (shape)

**D1** (unchanged from the first report) `s00n_order_codes`: typed `order_code` (one or several, comma / `;` / space / newline, wins when non-empty)
else every distinct `\b[0-9]{20,25}\b` of summary + description + comments; cap 5; `scope_note` names dropped codes / a wrong-shape
typed token / a ticket segment over 10000 chars. `s00c` counts `mã đơn hàng` iff `n_codes > 0`. The «mới kiểm đơn X» clause is **gone**.

**D2 per-order chain** (all `for_each` caps = 5 = the s00n cap; a typed `customer_phone` applies to every order):
`s00b` lookup row per code → `s01a` for_each (**on_item_error continue**: a refused read / the upstream 403 = that order *không tìm thấy*, the run
succeeds) → `s01b_order_list` (one row, `orders` list) → `s01b_order_facts` (row-wise, one row per order; + `fact_item`, `ledger_item`,
`no_serial_item`) → `s01c_order_plan` (serial items, notes, ledger orders; projections `rows_derived.*.col`) → `s02a` serials of all orders →
`s02b` vrows (+ `order_code`) and `voucher_by_order` → `s02c` **table_evidence_image 1.2.0, group_by `Mã đơn`, header_key `order_code`, max_groups 5**
(one voucher image per order; `{Mã đơn}` in filename/title) → `s03a` customer per order (only when no typed phone) → `s03b_ledger_items`
(per-order phone/name) → `s03b` ledger per order → `s03c_orders` (per-order dict: items, total, `read_line`, `grid_line`, `row_offset`) →
`s03c_points_ledger` ONE merged ledger (carry order_code, created, cancel_time, row_offset) → `s03d` marks (+ `own_code`, `gap`, `order_newer_key`)
→ `s03e_orders` (+ newer marks per order) → `s03e_points_rows` (row-wise, per order; `point_item`) → `s03f` sort `row_offset` asc, `transactionDate` desc →
`s03g` **table_row_window 1.1.0, group_by `order_code`** (match `own_code` = the order's own lines, `on_no_match nearest`, nearest on `gap`) →
`s03h` per-order STT (`row_no - row_offset`) → `s04a_facts` (ONE fact row per order; ticket not complete ⇒ ONE `missing_requester_info` row) →
`s04a_detect` / `s04b` per order (rules and `ams_w2_conclusions` unchanged) → `s04c` **one points image per order** (group_by, header = `rows_mapped`,
header_key) → `s04d_order_text` (row-wise per order: block, keeps_w1_02, reply lines) → `s04d_ticket_text` (ONE merged note + ticket-level route) → `s04e` / `s04f`.

**Ticket-level routing (B: worst wins)** `route = 'w1_02'` iff any order's conclusion is one of refunded / history_incomplete / not_refunded / no_phone
(PL or evidence image), else `'w1_04'` (every order comment-only). `s04e` guard = `check_id and route == 'w1_02'`, `s04f` guard = `… == 'w1_04'`.
`handoff_pl/assignee/team` = the first order that carries a PL; `evidence_files` = every voucher + points image of the run (`report.deliverables`);
the note lists every order (`Kết luận đơn <code>: …`; one order keeps `Kết luận: …`, byte-identical to before). The W1-04 reply (`reply_result/cause/action`)
lists each order's line; `keep_status` true; raw RSA error text is only in the AMS note, never in the reply.
Note on «worst wins»: I read «needs action» as «has PL or evidence images» (also `refunded`, so one order refunded + one not found goes W1-02 with the images
of the refunded order — as a single refunded order always did). Say if B wants refunded + not-found on W1-04 instead (one line in `route`).

## Gaps hit in the capability (worked around in the pack, NOT patched; a follow-up on `table_row_window` / `table_evidence_image` would remove them)
1. **`nearest_value` is one value for all groups** but the nearest-the-cancel-time window needs each order's own cancel time. Workaround: `s03d` derives
   `gap = abs(seconds between the line and ITS order's cancel time)` per row (row-wise, O(n)) and the window uses `nearest_column = gap`,
   `nearest_value = 0` — same result as before (ties → upper row). Unit test `test_gap_is_the_distance_to_the_orders_own_cancel_time…`. The golden's mock gives every order the
   same cancel time, so only the unit test (not a golden case) proves «own» vs «shared».
2. **`row_number_column` numbers the whole table**, not per group (STT = «position in the full ledger» of one order). Workaround: sort by a per-order `row_offset`
   (cumulative line count of the orders before it), window numbers globally, `s03h` subtracts the offset.
3. `group_by` / `{placeholder}` names are columns of the RENDERED table, so the images carry a first column «Mã đơn» (and `source_note` cannot be per order: the per-order «Đã đọc N / T giao dịch» and «Lưới …» lines moved to the header `info`).
4. The mock cannot tell «window per group» from «one window over the merged ledger» (every ledger has ≤ 3 lines ≤ the window), so there is no red-on-revert golden for
   `group_by` itself — it is a structural assertion + stage 1b's own tests.

## Verification (offline, `pytest --noconftest`; the PG harness / EKS is not reachable here)
- Golden `wf_ams_inc_15_1.jsonl` (34 cases): exit 0, `decision_strict` 1.0, `decision_lenient` 1.0, `evidence_rate` 1.0, `unapproved_writes` 0, `pii_hits` 0, `http_5xx` 0.
  The 23 pre-existing single-order cases keep their conclusions, notes (byte-identical `ticket_note`), hand-offs; only renamed/added outputs changed
  (vrows + `order_code`, image columns + «Mã đơn», `customer_name` None).
- New golden cases: x1 …1501 refunded + …1502 not refunded (W1-02, PL2.2, 2 voucher + 2 points images, ONE note) · x7 comment-only first, PL second (first does not decide) ·
  x2 two comment-only (W1-04, reply lists both, no image) · x3 not found (403) + not cancelled (W1-04, run succeeds) · x4 refunded + not found (W1-02) ·
  x5 no SĐT + refunded + no voucher line (W1-02, per-order SĐT) · x6 seven codes → five read, two named dropped (windows per order incl. an order with no own ledger row).
- Suites run together (2297 + 15.1 tests + test_s3_w2_pack + test_s3_w2_golden + library/pack-version + test_ams_2239): **340 passed, 1 skipped, 3 failed, 2 errors**.
  The 3 failed + 2 errors are the SAME at a clean `git worktree` at HEAD f031d097 (292 passed / 3 failed / 2 errors there; worktree removed):
  `test_the_finished_pack_is_the_draft_plus_the_overlay`, `test_every_aegis_lookup_runs_as_the_monitor_and_only_in_inc_15_1`,
  `test_ams_2239…test_the_versions_and_the_changelog_follow_the_change`; the 2 errors are the PG install tests.
- `check_pack_versions.py --base HEAD` and `--base origin/ci`: exit 0. `ruff check` on the 6 touched/new test files: all passed.
- `finished == draft + overlay`: still red at HEAD (hand edits of earlier commits). The overlay + draft of this change finish without error
  (`_finished()`), and every step of 15.1 regenerates identically except `s01a` / `s01b_order_facts` guards (the pre-existing drift).
- NOT verified: pytest on EKS (`scripts/test-eks.sh`, no ECR), install/publish into PG, the real E2E on CI (images through W1-02, replies through W1-04).

## Autonomous Decisions
1. Version stays 1.11.0 (the D1+D3 bump is unreleased; B confirmed 1.11.0).
2. `order_not_found` = the order's read was refused or empty (`on_item_error: continue` on s01a); the AMS note keeps the RSA text (≤ 200 chars), the W1-04 reply does not.
3. `s03a` / `s03b` stay `on_item_error: fail` (a failing ledger read fails the run loudly as before).
4. `degrade_when_skipped` «Không có SĐT khách…» moved from the for_each step (a for_each over an empty list «succeeds») to `s03c_orders`; its `unless` now also covers requester-not-ok / no Monitor email so the Bước-2.1 stop and the missing-Monitor run keep their old statuses.
5. Reply wording for order_not_found / order_not_cancelled / no_voucher_line is mine (from the step's own facts) — B should read it before a real run.
6. Image columns/«Mã đơn»/header `info` changes (gaps 3) are visible to AMS: per-order «Đã đọc …» / «Lưới …» now sit in the header block.
