# ams-log-trace-2102 — Stage 1 (P2/P3 after the Kiro cross-review of !509) — MR opened

> Issue #2102 · branch `fix/2102-ams-log-trace-p2p3` (from origin/ci) · pack `ams-log-trace` wf 2.2.2 → **2.3.0**,
> `log_trace_limits` 1.6.0 → 1.7.0, new table `order_read_reasons` 1.0.0 · spec `ams-log-trace-worker` (bản 2.30, T-27, Pass 21).

## Design (≤10 lines)
1. One source per fact. "Is there an image" = `s07d.has_image` (a main-action row OR an order that was read); `s07e` and `s08c`
   read it (no second copy of the condition). "Which scopes read the order" = the list in `s01o.scope_ok`. "Hub reason →
   sentence" = table `order_read_reasons` (s01q only looks it up). Order header fields come from the SAME `getOrderCheckSnapshot`
   call (0 extra calls).
2. H-3 is the owner's decision of 15/11 (OQ-2083a = yes): the order is read in `search / use_saved / log_expired / no_source /
   no_log_coverage`, every chain; a stop on bad input / unknown env / chain off (`missing_anchor, bad_window, env_unknown,
   chain_off`) reads nothing. The spec no longer contradicts itself (Autonomous Decision (1) struck, OQ-2083a closed).
3. Not touched: `ams-w1-ticket-coordination.json`, `ams-w2-order-payment-investigation.json` (MR !514), `library-lc.json`, the LC part
   of dc52d96d (only its scope idea was reused).

## Items → where → evidence (red on clean ci: 23 failed + 6 errors; red when reverted: 16 single-revert mutations, 16 red)
| Item | Fix | Test (red when reverted) |
|---|---|---|
| H-2 image / attachment / tail with an empty log | `s07d` no guard + `has_image`; `s07e`, `s08c` guard on it; `attachment` empty without an image | `test_an_order_read_with_an_empty_log…`, `test_live_mode_attaches_the_order_image…`, `test_the_image_steps_share_one_guard` |
| H-3 OQ-2083a | `s01o.scope_ok` | `test_the_order_is_read_whenever…` ×5 scopes, `…stop_on_bad_input…` ×4, golden `log_expired_reads_only_oms` + the two `use_saved` cases pin `s01p count = 1` |
| H-4 status / created / commit time | `s01q` keeps the scalars; `s07d.order_head` → image block «Đơn (đọc lúc chạy)» + comment tail; commitTime is «giờ chốt», never «hoàn tất» | `test_the_order_header_comes_from_the_snapshot…` |
| H-5 overlap with SR-02.1 | every positive example names the log; 3 SR-02.1 snapshot phrasings are the first negatives | `test_the_chat_examples_do_not_overlap_sr_02_1` |
| H-8 | — (test only) | `test_only_log_trace_references_a_soft_read_definition` (all published / draft / fragment packs) |
| H-9 | table `order_read_reasons`; SSO sentences say how to sign in again; `oms_note` = public note + raw text (run only) | `test_every_hub_reason_has_one_sentence_in_one_table`, `…public_and_run_notes_are_the_same_sentence…` |
| H-10 | `data_classes` + `sales_data` | `test_the_data_classes_name…` |
| H-11 | unlabelled OMS step ⇒ its own row, never dropped | `test_an_employee_at_an_unlabelled_step…` |
| H-12 (a)(d) | `image_rows` ≤ `max_image_rows` including the «… và N» line; source line = log services, not server keys | `test_the_image_draws_at_most…`, `test_the_image_source_line_names_services…` |
| H-14 | — (test only) | `test_s07d_reads_a_spilled_main_actions_table_like_an_inline_one` |

## Not done, with the reason
- **H-9 reuse of `ams_tool_error_labels`:** that table (W2 pack, which this MR must not touch) is keyed by HTTP status; ours is keyed by the
  hub's reason code (`CALL_REASONS`) — different code spaces, so a second table in this pack is the one source for ITS keys.
- **H-4 payment time as its own value:** `getOrderCheckSnapshot` has no such field; it needs `getOrderByOrderCode` (+1 read per run) ⇒ OQ-2102a (B).
- **H-12(b) 80-character cells:** the cap is the renderer's page limit (30 rows × 80 chars = 10 A3 pages); full text stays in the chat table
  and the run page. **H-12(c) image preview in the approval card:** a platform change to the approval card, not this worker.
- **H-1** (hand-off path from SR-02.1), **H-6** (`Refs`), **H-13** (reds kept as evidence), **H-15** (process): not in #2102.
- H-5 negative examples on the SR-02.1 side live in the W2 pack (MR !514) — to add there; this MR pins the log-trace side + the overlap test.

## Golden / lane note
`ict-order-read` stays NOT a declared golden mock (user-token server: the lane would skip the whole golden without an SSO persona).
So the golden pins only what holds with or without SSO (`outputs.s01p_order_snapshot.count`); what the order gave (image, tail,
header) is pinned offline in `test_ams_2102_log_trace_followups` (fake engine + mock `ict-order-read` order `…0003`: steps 1, 2 and an unlabelled 9).

## Acceptance still open (as on #2083)
Real ci-agentos run (SSO persona) of a log-expired / empty-log order: the OMS table, the image and the comment tail carry the employee
codes; live attach needs `reviewed_by` in the catalog. Not verified here: OMS / Jira for real.

## Tests
- Offline (`--noconftest`): the 4 main files 141 passed; wider set 854 passed, 5 red + 14 PG errors, all the same on clean ci
  (3 `test_table_in_row_cell` — `collapse_runs … listed_action`, 1 `test_mcp_requirements_doc`, PG-only errors).
- EKS (`scripts/test-eks.sh`, the stage-4 `-k` set + `table_in_row or capability`, `-n 8`): branch 58 failed / 6175 passed; clean ci
  0b80750d 58 failed / 6144 passed; **red lists identical** (`ams-log-trace-2102-eks-reds.txt`), +31 passed = the new tests.

---

# Delta after the real acceptance run (run_45d2c4d5e9354730, ci-agentos, wf 2.2.2, 2026-11-15) — wf 2.3.0 → 2.3.1

The acceptance order (24 digits, ends …3161; created 2026-11-02, looked up 2026-11-15, CI log retention 4 days) concluded
«Không có thao tác … (log còn hạn lưu)». Wrong: the log had expired.

## Reproduced (before any fix) — head d44957cc
Offline, on the fake engine with the real mocks (`ict-order-read` order 0003, createdDate 2026-11-03, as_of 2026-11-20, no window, no order time):
`s01b` `window_mode: estimate` · `win_label 2026-11-16 → 2026-11-20, khoảng tra ước lượng` · `s06` `no_action_in_log` · reply «Không có thao tác người dùng nào của mốc tra trong khoảng tra (log còn hạn lưu)».
Same shape as the CI run: `s01a`/`s01b` ran before `s01p` read the order, so the hour OMS gave never reached the window / the retention check / the conclusion.
16 of the first 24 tests of `test_ams_2102b_log_trace_order_window` are red on d44957cc (the 8 green ones pin behaviour that was already right, e.g. an exact window, an explicit order time); the file ends with 26.

## Design (≤10 lines)
1. Root: the scope was computed BEFORE the only source of the order's creation time was read, and the conclusion said «còn hạn» for any empty
   window. Two causes, one place each: the data flow (s01n_gate → read → scope) and the conclusion rule (s06).
2. One source per fact. `s01n_gate` = «can we look at all»: `anchor_ok`, `log_chain`, `chain_ok`, `env_ok`, `chain_rows`, `stop` (moved out of `s01a`, not copied).
   `s01o` (read), `s01a` (window), `s07d` (image head) read it; `s01b`'s three stop rules match `stop`. The read decides from the gate ALONE.
3. Creation time, in order: `order_created_at` (hand-off) → explicit `window_from` → earliest expected event → OMS `createdDate` (`window_mode = 'oms'`,
   `s01q.created_at`, only when the read answered THIS order) → estimate. The OMS only fills what used to be an estimate: the cases that already had a window / events are unchanged.
4. `s01a` adds `head_expired` (window start before the retention floor) and `window_exact` (not an estimate, not cut). `s06`, no line found:
   exact ⇒ `no_action_in_log` (the only «log còn hạn lưu»); head expired ⇒ `log_expired`; estimate / cut ⇒ `log_incomplete`. Lines found ⇒ unchanged.
5. Titles shown to the user: a short business sentence. The technical text moved to the pack `_comment`. Not touched: W1/W2 (!514), library-lc, LC.

## Items → where → evidence
| Item | Fix | Test (red when reverted) |
|---|---|---|
| LỖI 1 «log còn hạn» on an expired order | `s01n_gate`; `s01a` `oms_created_at` + `head_expired` + `window_exact`; `s01q.created_at`; `s06` 3 rules | `test_ams_2102b_log_trace_order_window` (26 tests), golden `order_older_than_the_log_retention_is_log_expired` (30/30); 17 single-revert mutations, 17 red |
| LỖI 3 internal text / issue code in a title | 5 step titles shortened; text in `_comment` | `test_a_table_title_the_user_sees_*` (no `#\d+` in ANY step title, ≤120 chars, no column names for the visible tables) |
| LỖI 2 «Tóm tắt tự động» says «không thành công» | NOT this pack: it is the chat run-summary layer (`ai/run_summary_narrative`, off by default per tenant); the pack's own conclusion line is correct | own issue |

## Changed vs 2.3.0 (decision for the owner)
`bad_window` no longer stops before the read: whether a window is bad can depend on the order's own hour, so the order is read first
(one OMS call on a reversed-window run). `missing_anchor`, `env_unknown`, `chain_off` still read nothing. Cost: the log profile waits for the OMS read
(on CI the read took 9 s) — the price of one window source.

## Not verified
A real ci-agentos run after the publish of 2.3.1 (expect «Log đã hết hạn lưu», the OMS table and the image of the order).

## Tests (delta)
- Mutations: 17 single reverts of the delta (OMS hour source, wait for the read, `created_at`, `window_exact`, `head_expired`, the 3 `s06` rules ×3 shapes,
  titles ×2, `s01o` waits for the scope, gate derived twice, stop rule, chain read from the scope, OMS outranks the caller, OMS outside `from_req`, scope step placed before the read) — 17/17 red, pack restored (sha256 checked).
- Offline (`--noconftest`, 15 files: log_trace ×9, 2102 ×2, table_in_row_cell, mcp_requirements_doc, mcp_tool_contracts, dwf_pack_lint): 383 passed, 4 red — the 4 are in the clean-ci red list
  (3 `test_table_in_row_cell` `collapse_runs … listed_action`, `test_mcp_requirements_doc::test_no_deferred_tool_is_asked_for`). Golden 30/30.
- EKS (`scripts/test-eks.sh`, the same -k set, -n 8): branch @be980191 58 failed / 6196 passed / 42 skipped; clean ci @f7d9ce1d 58 failed / 6144 passed / 42 skipped; the red lists are identical (`ams-log-trace-2102-eks-reds.txt`), none is log_trace / oms / ict_sales / soft_read.
- `check_pack_versions.py --base origin/ci` exit 0 (2.2.2 → 2.3.1); `--base HEAD` is the pre-commit gate: 2.3.0 → 2.3.1 is why the version moved again (2.3.0 was never published).
- Generated pages: `build_mcp_tool_contracts.py` / `build_mcp_requirements.py` re-run, no change.

---

# Delta after the independent review (review-528.md, head c12f35eb) — wf 2.3.1 → 2.3.2

Review: MERGE ĐƯỢC, 0 P0/P1; F-1 and F-7 are P2. The coordinator decided F-1 = option (b); F-3, F-5, F-7, F-8(iii) done; F-2, F-4, F-6 NOT done (one note on #2105, with file:line).

## Reproduced (before any fix) — head c12f35eb
The review's own case, offline on the fake engine with the real mocks: order 0003 (OMS createdDate 2026-11-03), `as_of` 2026-11-20, window 18→20/11
(and, separately, one expected event on 19/11) ⇒ `window_mode=input|events`, `window_exact=1`, `head_expired=0` ⇒ `no_action_in_log` «… (log còn hạn lưu)».
14 of the new tests are red on c12f35eb (`/tmp/k2102c/red-on-c12f35eb-final.txt`, pack of c12f35eb + the new test file).

## Design (≤10 lines)
1. Root: the window the caller gave outranked the OMS creation hour in the CONCLUSION too, not only in the choice of the window that is read.
2. One source: `s01a_scope` derives `known_created` ONCE (`order_created_at` → `oms_created_at`); `known_vn` = it in Vietnam time. No new step, table or flag.
3. Invariant: known creation hour earlier than the retention floor ⇒ `head_expired = 1`; earlier than the head of the window the caller gave ⇒ the window does not cover the order ⇒
   `window_exact = 0`; `window_exact = 1` also requires `head_expired = 0`. The window that is READ is unchanged. s06 is unchanged: 0 lines ⇒ `log_expired` / `log_incomplete`, never «còn hạn».
4. F-3: `log_incomplete` label «Chưa đủ căn cứ kết luận» (one label, no new check_id); `log_expired` reason «… đầu khoảng tra nằm trước hạn lưu log»; the `log_incomplete` reason also names «bắt đầu sau giờ tạo đơn».
5. F-5: `s01q.created_at` = '' unless the OMS `createdDate` matches ISO-8601 (`regex_match`, one place); the scope no longer dies on a bad value.
6. Changed test (decision for the record): `test_what_the_caller_gave_outranks_the_time_the_oms_read_gave` → `…outranks_the_oms_hour_for_the_window_that_is_read` (window choice unchanged; the conclusion is pinned by new tests).

## Items → where → evidence
| Item | Fix | Test (red on c12f35eb, red when reverted) |
|---|---|---|
| F-1 | `s01a_scope`: `known_created`, `known_vn`, `head_expired`, `window_exact` | `test_a_window_the_caller_gave_cannot_hide_an_order_older_than_the_log` (e2e, window + events), `test_a_known_old_order_is_never_vouched_for_by_a_window_the_caller_gave`, `test_the_known_creation_hour_has_one_source_input_first_then_the_oms`, `test_a_window_that_starts_after_the_known_creation_does_not_cover_the_order`, `test_an_exact_window_never_starts_before_the_retention_floor`; near order + covering window still «còn hạn» (e2e + scope) |
| F-3 | label + 2 reasons | `test_a_zero_line_card_is_not_labelled_…`, `test_the_log_expired_reason_speaks_about_the_window_head_…` |
| F-5 | `s01q.created_at` | `test_a_created_date_that_is_not_iso_8601_reads_as_unknown_and_never_kills_the_scope` ×4, `test_an_iso_created_date_the_oms_gave_is_kept` ×4 |
| F-7 | order code → «…3161» in the spec (T-28) and in the test docstring | — |
| F-8(iii) | spec Pass 21/22 name the independent review; Pass 23 for this delta | — |

## Not verified / residual
- A real ci-agentos run after the publish of 2.3.2.
- The golden lane has no `ict-order-read` mock, so the OMS-hour path is pinned only by `test_ams_2102b_log_trace_order_window` (it runs in the EKS set).
- A `createdDate` that is a date not in the calendar (e.g. 2026-02-30) still matches the ISO-8601 pattern and would still stop `s01a_scope`; the OMS is not known to emit one.
- A date-only `createdDate` («2026-11-03») reads as unknown (same pattern as the `order_created_at` input) ⇒ estimate ⇒ `log_incomplete`.
- In the F-1 case the order is older than the retention but the window the caller gave starts inside it: the `log_expired` reason says «đầu khoảng tra nằm trước hạn lưu log» (the wording the coordinator fixed); strictly it is the order's creation hour that is before the retention.

## Tests (delta)
- Mutations (single reverts of F-1 ×6, F-3 ×2, F-5 ×1): 9/9 red, pack restored (sha256 checked; `/tmp/k2102c/mutation.txt`).
- Offline (`--noconftest`, the 15 files of report-2102-b): 411 passed, 4 red — the same 4 as clean `origin/ci` f7d9ce1d (3 `test_table_in_row_cell` `collapse_runs … listed_action`, `test_mcp_requirements_doc::test_no_deferred_tool_is_asked_for`). Golden 30/30.
- EKS narrow (`-k 'log_trace or oms or 2102'`, -n 8): branch 389 passed / 0 failed / 2 skipped (run 20261115-143125-1994007); clean ci f7d9ce1d 309 passed / 0 failed / 2 skipped (run 20261115-143125-1994009); red lists identical (both empty).
- `check_pack_versions.py --base origin/ci` and `--base HEAD` exit 0; `build_mcp_tool_contracts.py` / `build_mcp_requirements.py` re-run, no change.
