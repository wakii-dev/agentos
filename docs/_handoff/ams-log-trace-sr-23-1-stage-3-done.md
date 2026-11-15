# ams-log-trace-sr-23-1 — Stage 3 (review fixes) — waits for the platform MR (option C), NO MR yet

> Final shipped version: `wf_ams_log_trace` **2.2.2** (MR !509); 2.2.0 / 2.2.1 below were never published.

> Issue #2083 · branch `feat/2083-ams-log-trace-oms-employee` · worktree `agentos/tmp/wt-2083` · reads stage-2.

## Owner decision (14/11): option C — platform MR !504 (#2094, `feat/2094-requester-gate-soft-read`, NOT merged)
The OMS read stays in the pack as a SOFT read: `library-ict-sales` 1.5.0 appends
`mcp_ict_order_read_get_order_check_snapshot@1.1.0` = 1.0.0 + op param `on_tool_error: "degrade"` (W2 keeps 1.0.0,
mandatory there); s01p pins 1.1.0. A failed read is a SUCCEEDED item carrying `tool_error`; s01q reads
`${s01p_order_snapshot.items.0.tool_error?}` (and still `report.0.error`), `sso_required` / `sso_relogin` ⇒ «cần đăng
nhập SSO công ty để đọc OMS»; `auth` (hub reason shared by hand-off / scheduled runs without a person token AND gateway 401/403, missing PAT/licence) ⇒ neutral «OMS không nhận tài khoản chạy lượt (… thiếu phiên … hoặc chưa được cấp quyền đọc OMS) — chi tiết ở lượt chạy» — one place `s01q.reason_text`; test `test_a_refused_person_token_reads_no_oms_and_says_why[sso_required|sso_relogin|auth]`. **Acceptance (coordinator):** real ci-agentos run with factory.admin.fpt after !503 → !504 → this MR: run starts, s01p tool_error sso_required (tool_invocations.error_reason, audit tool.call.failed), user sees the SSO sentence. !504 makes the run-start requester gate skip a degrading usage — until it merges, a
password login is still refused at run start (this branch alone does not fix P1-1). Platform code untouched here.
**Order on shared file:** MR !503 (SR-23.2) also bumps `library-ict-sales` to 1.5.0 ⇒ after !503 and !504 merge:
`git fetch && git rebase origin/ci`, re-append the 1.1.0 definition on top of !503's 1.5.0 as **1.6.0** (update the
pins in `test_ict_sales_library_defs.py` / `test_ict_sr021_library_defs.py` and the `_comment` line), then verify
red-when-reverted against !504's gate (drop `on_tool_error` ⇒ the run-door test of !504 refuses a password login).

## Fixed in this stage (pack still wf 2.2.0, unpublished) — each with a test red when reverted
| Finding | Fix | Test (services/tests/test_ams_log_trace_oms_steps.py unless noted) |
|---|---|---|
| P1-2 image over 10 pages / 5 MB | s07d `image_rows` = first `max_image_rows` (20) main actions, cells cut to `max_image_cell_chars` (80), then «… và N thao tác chính khác, xem lượt chạy <run>»; limits are data (`log_trace_limits` 1.6.0). Measured with the real renderer: 30 × 80 = 10 pages, 31 = 11 | `test_the_image_draws_at_most_the_limit…`, `test_the_capped_image_renders_within_the_page_and_byte_limits` (real reportlab/pymupdf) |
| P2-1 approval ≠ what is written | s08a depends on s07d + s07e; notice carries `evidence_ref`, file name, same comment tail | `test_the_attachment_waits_for_the_approval…` |
| P2-3 failed row borrows OMS employee | HTTP ≥ 400 ⇒ «chưa có: thao tác lỗi — OMS chỉ ghi bước thành công…» | `test_a_failed_request_never_borrows_the_oms_employee` |
| P2-4 source line names ICT servers for every chain | built from the chain's own registry servers; "dữ liệu đơn OMS" only when read | `test_the_source_line_names_the_chains_own_servers…` |
| P3 raw tool error to Jira | `oms_note_public` (fixed reason) for image + comment; raw text stays in the run tables | same test + golden 0021 |
| P3 month boundary | `ts_sec` (s04c, s04s) and `created_sec` (s01s) = days since 1970 × 86400 + h/m/s; unreadable log time ⇒ no lag note | `test_seconds_cross_a_month_boundary_as_seconds`, `test_an_unreadable_log_time_is_not_reported_as_a_lag` |
| P3 legend changed without bump | `log_action_catalog` 1.10.0 | `test_ams_log_trace_pack::test_versions_bumped_with_the_definition` |
| P3 spec "session expired ⇒ waits for login" | corrected (user token: item fails, run continues) + option C note | spec §Design SR-23.1 |
| P3 data_purpose | names what the snapshot step stores | — |
| Matrix ICT-23.1-12 | s08c `for_each` ≤ 1, `on_item_error: continue`; new s08d writes «đã đính kèm» / «Chưa đính kèm được … AMS đính kèm từ trang lượt chạy»; s08b always comments after approval | `test_a_failed_attachment_still_comments_and_says_it_is_not_attached` |

## Next command (fresh session)
Wait for the coordinator's "!503 + !504 merged" → rebase + re-bump library (above) → offline:
`PYTHONPATH=$PWD .venv/bin/python <scratch minirun> services.tests.test_ams_log_trace_oms_steps` → EKS:
`DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash scripts/test-eks.sh services/tests -k "log_trace or mcp_tool_contracts or pack" -n 8`
→ independent review of the delta → MR into ci with `Closes #2083` + "depends on platform MR (option C)".
EKS evidence for this stage: appended below after the run.

## Evidence (14/11)
- Related pytest on EKS, `-k "log_trace or ict_sales or ict_sr021 or mcp_tool_contracts or pack or w2 or golden or mcp or library or report_png" -n 8`:
  branch @703c7958 run `20261114-200451-3263183` = 58 failed / 5714 passed; clean baseline c9360f0c run (worktree
  wt-2083-base) = 58 failed / 5688 passed; **red lists identical (0 new, 0 fixed)** — the 58 are pre-existing on ci.
  (The intermediate run @35909f13 had 1 new red, test_ict_sr021_einvoice_promotion_defs version pin, fixed in 703c7958.)
- Independent review: pass 1 (a737438f) not mergeable → fixed; delta 35909f13 → 2 P1 + 2 P2 + P3 fixed in 703c7958;
  delta 703c7958 → "OK to merge" after 3 stale spec values, fixed in 1c201a09 (docs only).
- Not verified: real OMS call / Jira attachment on ci-agentos; red-when-reverted against !504's run-door gate (needs
  !504 merged). Coordinator's acceptance run (factory.admin.fpt ⇒ run starts, s01p tool_error sso_required,
  tool_invocations.error_reason, audit tool.call.failed, SSO sentence shown) after merge order !503 → !504 → this MR.

## Note for the rebase (coordinator, !504 head 3efa4050)
!504 gives a degraded for_each child its own status `degraded` (own count, reason in `report[].tool_error`), still in
`items`, never in `gather`. The pack already reads `${s01p_order_snapshot.items.0.tool_error?}`; tests assert
`failed == 0` + `items[0].tool_error`, not `succeeded`. After rebase, grep the tests for `succeeded` on s01p and rerun.
